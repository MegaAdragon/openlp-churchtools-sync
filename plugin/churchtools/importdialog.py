# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window behind Tools > Import from ChurchTools: pick an event, check the preview, import."""
import json
import logging
from datetime import date

from PyQt5 import QtCore, QtGui, QtWidgets

from openlp.core.common.applocation import AppLocation
from openlp.core.common.registry import Registry
from openlp.core.threading import ThreadWorker, run_thread

from . import keychain, recurring, service
from .agenda import HEADER, SONG, TEXT, load_agenda, read_event, read_files
from .client import ChurchTools, ChurchToolsError, NotFound
from .files import prepare_presentation
from .i18n import tr
from .matching import CHOOSE, MATCHED, MISSING, Match, SongPool
from .plan import POWERPOINT_TYPES, PRESENTATION, RECURRING, add_recurring, file_type, make_plan, place_presentations
from .recurringdialog import RecurringDialog
from .songbox import SongBox, song_entries

log = logging.getLogger(__name__)

THREAD_NAME = 'churchtools'
EMPTY_SLIDE, TEXT_SLIDE = 'empty', 'text'
KINDS = {HEADER: 'kind.heading', TEXT: 'kind.text', SONG: 'kind.song', PRESENTATION: 'kind.presentation',
         RECURRING: 'kind.recurring'}
# Each has its own shape too, because not everyone can tell the colors apart. Points are on a grid of 16 x 16.
SIGNS = {MATCHED: ('#2e9e44', [[(4.5, 8.5), (7, 11), (11.5, 5.5)]]),
         CHOOSE: ('#e08a00', [[(5.8, 6.2), (6.4, 4.6), (8, 4), (9.6, 4.6), (10.2, 6.2), (8, 8.4), (8, 9.4)],
                              [(8, 11.9), (8, 12)]]),
         MISSING: ('#d13438', [[(5.2, 5.2), (10.8, 10.8)], [(10.8, 5.2), (5.2, 10.8)]])}


def status_icon(status):
    """A green tick, an orange question mark or a red cross."""
    color, lines = SIGNS[status]
    picture = QtGui.QPixmap(64, 64)
    picture.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(picture)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.scale(4, 4)
    painter.setPen(QtCore.Qt.NoPen)
    painter.setBrush(QtGui.QColor(color))
    painter.drawEllipse(QtCore.QRectF(0.5, 0.5, 15, 15))
    painter.setPen(QtGui.QPen(QtCore.Qt.white, 1.8, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
    for line in lines:
        painter.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in line]))
    painter.end()
    return QtGui.QIcon(picture)


class Job(ThreadWorker):
    """Runs one function in the background, so that OpenLP stays usable meanwhile."""
    finished = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    def start(self):
        try:
            self.finished.emit(self.function())
        except ChurchToolsError as error:
            self.failed.emit(str(error))
        except Exception:
            log.exception('The ChurchTools import failed')
            self.failed.emit(tr('error.unexpected'))
        self.quit.emit()


class ImportDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.settings = Registry().get('settings')
        self.client = None
        self.rows = []
        self.songs = {}
        self.song_entries = []
        self.has_marker = True
        self.songs_off = False
        self.busy = False
        self.cancelled = False
        self._setup_ui()

    def _setup_ui(self):
        self.setWindowTitle(tr('window.title'))
        self.resize(820, 560)
        self.address_edit = QtWidgets.QLineEdit()
        self.address_edit.setPlaceholderText(tr('window.address_example'))
        self.token_edit = QtWidgets.QLineEdit()
        self.token_edit.setEchoMode(QtWidgets.QLineEdit.Password)
        self.connect_button = QtWidgets.QPushButton(tr('window.connect'))
        self.connect_button.clicked.connect(self.on_connect)
        self.marker_edit = QtWidgets.QLineEdit()
        self.marker_edit.setToolTip(tr('window.marker_hint'))
        self.marker_edit.editingFinished.connect(self.on_marker_changed)
        self.event_box = QtWidgets.QComboBox()
        self.event_box.activated.connect(self.load_event)
        self.past_box = QtWidgets.QCheckBox(tr('window.past'))
        self.past_box.setToolTip(tr('window.past_hint'))
        self.past_box.clicked.connect(self.on_past_clicked)
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr('window.import'), 'ChurchTools', 'OpenLP', tr('window.note')])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.Stretch)
        self.up_button = QtWidgets.QPushButton(tr('window.up'))
        self.up_button.clicked.connect(lambda: self.move_row(-1))
        self.down_button = QtWidgets.QPushButton(tr('window.down'))
        self.down_button.clicked.connect(lambda: self.move_row(1))
        self.recurring_button = QtWidgets.QPushButton(tr('window.recurring'))
        self.recurring_button.setToolTip(tr('window.recurring_hint'))
        self.recurring_button.clicked.connect(self.on_recurring)
        self.new_service_box = QtWidgets.QCheckBox(tr('window.new_service'))
        self.status_label = QtWidgets.QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(QtCore.Qt.PlainText)
        self.import_button = QtWidgets.QPushButton(tr('window.import'))
        self.import_button.clicked.connect(self.on_import)
        close_button = QtWidgets.QPushButton(tr('window.close'))
        close_button.clicked.connect(self.reject)
        # Otherwise Enter in a text field would start the import.
        for button in (self.connect_button, self.up_button, self.down_button, self.recurring_button, close_button,
                       self.import_button):
            button.setAutoDefault(False)
        for edit in (self.address_edit, self.token_edit):
            edit.returnPressed.connect(self.on_connect)

        form = QtWidgets.QFormLayout()
        address_row = QtWidgets.QHBoxLayout()
        address_row.addWidget(self.address_edit, 3)
        address_row.addWidget(QtWidgets.QLabel(tr('window.token')))
        address_row.addWidget(self.token_edit, 2)
        address_row.addWidget(self.connect_button)
        form.addRow(tr('window.address'), address_row)
        event_row = QtWidgets.QHBoxLayout()
        event_row.addWidget(self.event_box, 1)
        event_row.addWidget(self.past_box)
        form.addRow(tr('window.event'), event_row)
        form.addRow(tr('window.marker'), self.marker_edit)
        buttons = QtWidgets.QHBoxLayout()
        for widget in (self.up_button, self.down_button, self.recurring_button, self.new_service_box):
            buttons.addWidget(widget)
        buttons.addStretch()
        buttons.addWidget(close_button)
        buttons.addWidget(self.import_button)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.table)
        layout.addWidget(self.status_label)
        layout.addLayout(buttons)

    # Opening and connecting

    def open_fresh(self):
        self.show()
        self.raise_()
        if self.busy:
            return
        self.address_edit.setText(self.settings.value('churchtools/address'))
        self.marker_edit.setText(self.settings.value('churchtools/marker'))
        self.new_service_box.setChecked(True)
        self.past_box.setChecked(False)
        self.show_rows([])
        if self.address_edit.text() and (self.client or keychain.AVAILABLE):
            self.on_connect()
        else:
            self.say(tr('status.enter_login'))

    def reject(self):
        """Closing the window also stops an import that is still preparing its presentations."""
        self.cancelled = True
        super().reject()

    def on_past_clicked(self):
        if self.client:
            self.on_connect()

    def on_connect(self):
        if self.busy:
            return
        address, typed, previous = self.address_edit.text(), self.token_edit.text().strip(), self.client
        past = self.past_box.isChecked()
        self.event_box.clear()
        self.show_rows([])

        def connect():
            host = ChurchTools(address, 'x').base.split('://')[1]
            if typed:
                client = ChurchTools(address, typed)
            elif previous and previous.base.split('://')[1] == host:
                client = previous
            else:
                saved = keychain.load_token(host)
                if not saved:
                    raise ChurchToolsError(tr('error.enter_token'))
                client = ChurchTools(address, saved)
            events = [read_event(event) for event in client.events(date.today(), past=past)]
            # Only keep a token that worked.
            is_saved = not typed or keychain.save_token(host, typed)
            return client, events, is_saved
        self.run(tr('status.connecting'), connect, self.on_connected)

    def on_connected(self, result):
        self.client, events, is_saved = result
        self.settings.setValue('churchtools/address', self.client.base.replace('https://', ''))
        self.token_edit.clear()
        self.token_edit.setPlaceholderText(tr('window.token_saved' if is_saved else 'window.token_kept'))
        for event in events:
            when = QtCore.QLocale().toString(event.start, QtCore.QLocale.ShortFormat) + '  ' if event.start else ''
            self.event_box.addItem(when + event.name, event.id)
        if events:
            self.load_event()
        else:
            self.say(tr('status.no_past' if self.past_box.isChecked() else 'status.no_upcoming'))

    # Preview

    def on_marker_changed(self):
        marker = self.marker_edit.text().strip()
        if marker != self.settings.value('churchtools/marker'):
            self.settings.setValue('churchtools/marker', marker)
            if self.rows:
                self.read_table()
                rows, self.has_marker = place_presentations(self.rows, marker)
                self.show_rows(rows)
                self.say_summary()

    def on_recurring(self):
        if RecurringDialog(self).exec_() and self.rows:
            self.read_table()
            self.show_rows(add_recurring([row for row in self.rows if row.kind != RECURRING], recurring.load()))

    def load_event(self, *_):
        event_id, client = self.event_box.currentData(), self.client
        if event_id is None or self.busy:
            return
        self.show_rows([])

        def load():
            files = read_files(client.event(event_id))
            try:
                return load_agenda(client, event_id), files
            except NotFound:
                if not files:
                    raise
                return [], files
        self.run(tr('status.loading'), load, self.on_agenda)

    def on_agenda(self, result):
        items, files = result
        songs = service.read_songs()
        self.songs = {song.id: song for song in songs or []}
        self.song_entries = song_entries(songs or [])
        rows, self.has_marker = make_plan(items, files, SongPool(songs or []), self.marker_edit.text(), self.choices())
        self.songs_off = songs is None
        self.show_rows(add_recurring(rows, recurring.load()))
        self.say_summary()

    def say_summary(self):
        rows, notes = self.rows, []
        if self.songs_off:
            notes.append(tr('status.songs_off'))
        count = {status: sum(row.song_status == status for row in rows)
                 for status in (CHOOSE, MISSING)}
        if count[CHOOSE]:
            notes.append(tr('status.to_choose', count=count[CHOOSE]))
        if count[MISSING]:
            notes.append(tr('status.missing', count=count[MISSING]))
        if not self.has_marker and any(row.kind == PRESENTATION for row in rows):
            notes.append(tr('status.no_marker', marker=self.marker_edit.text().strip()))
        self.say(' '.join(notes) or tr('status.ready'))

    def choices(self):
        try:
            saved = self.settings.value('churchtools/choices')
            if isinstance(saved, str):  # OpenLP already decodes what looks like JSON
                saved = json.loads(saved)
            # Older versions of this add-on only saved the id.
            pairs = {int(song): choice if isinstance(choice, list) else (choice, '') for song, choice in saved.items()}
            return {song: (int(song_id), str(title)) for song, (song_id, title) in pairs.items()}
        except (TypeError, ValueError, AttributeError):
            return {}

    def show_rows(self, rows):
        self.rows = rows
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        for number, row in enumerate(rows):
            self._show_row(number, row)
        self._update_buttons()

    def _show_row(self, number, row):
        self._show_tick(number, row)
        self.table.setItem(number, 1, QtWidgets.QTableWidgetItem('{}: {}'.format(tr(KINDS[row.kind]), row.title)))
        target, note = '', ''
        if row.match:
            note = row.match.reason
            box = self._song_box(row)
            box.edited.connect(lambda: self.on_song_edited(number, row, box.chosen(), box.currentText()))
            self.table.setCellWidget(number, 2, box)
        elif row.kind == PRESENTATION:
            target = tr('row.pdf')
            if file_type(row.file) in POWERPOINT_TYPES:
                note = tr('row.powerpoint')
        elif row.kind == RECURRING:
            target = recurring.plugin_title(row.element.plugin)
        elif row.title:
            self.table.setCellWidget(number, 2, self._slide_box(row))
        self.table.setItem(number, 2, QtWidgets.QTableWidgetItem(target))
        self._show_note(number, note, row.song_status)

    def _show_tick(self, number, row):
        tick = QtWidgets.QTableWidgetItem()
        missing = row.kind == SONG and row.match.status == MISSING
        if missing or not row.title:
            tick.setFlags(QtCore.Qt.ItemIsSelectable)
            row.ticked = False
        else:
            tick.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
            tick.setCheckState(QtCore.Qt.Checked if row.ticked else QtCore.Qt.Unchecked)
        self.table.setItem(number, 0, tick)

    def _show_note(self, number, note, status):
        cell = QtWidgets.QTableWidgetItem(note)
        cell.setToolTip(note)  # it is often longer than the column
        if status:
            cell.setIcon(status_icon(status))
        self.table.setItem(number, 3, cell)

    def on_song_edited(self, number, row, chosen, text):
        """The operator typed in the field of a song or picked an entry."""
        candidates, song = row.match.candidates, self.songs.get(chosen)
        if song:
            row.match = Match(MATCHED, song, candidates, tr('match.by_hand'))
        elif chosen:  # a slide instead of the song
            row.match = Match(MISSING, None, candidates, tr('match.no_song'))
            row.shows_title = chosen == TEXT_SLIDE
        elif text or candidates or row.kind != SONG:
            row.match = Match(CHOOSE, None, candidates, tr('row.choose'))
        else:
            row.match = Match(MISSING, None, candidates, tr('match.no_song'))
        row.picked = bool(song)
        row.ticked = True
        self._show_tick(number, row)
        self._show_note(number, row.match.reason, row.song_status)
        self.say_summary()

    def _song_box(self, row):
        slides, selected = [], row.match.song.id if row.match.song else None
        if row.kind != SONG:  # the agenda only names a song, so the row can also stay a slide
            slides = [(tr('row.empty_slide'), EMPTY_SLIDE), (tr('row.text_slide'), TEXT_SLIDE)]
            if row.match.status == MISSING:
                selected = TEXT_SLIDE if row.shows_title else EMPTY_SLIDE
        first = [row.match.song] if row.match.song and row.match.song not in row.match.candidates else []
        return SongBox(self.song_entries, [song.id for song in row.match.candidates + first], slides, selected)

    @staticmethod
    def _slide_box(row):
        box = QtWidgets.QComboBox()
        box.addItem(tr('row.empty_slide'), False)
        box.addItem(tr('row.text_slide'), True)
        box.setCurrentIndex(int(row.shows_title))
        return box

    def read_table(self):
        """Take over what the operator ticked and chose."""
        for number, row in enumerate(self.rows):
            row.ticked = self.table.item(number, 0).checkState() == QtCore.Qt.Checked
            box = self.table.cellWidget(number, 2)
            if box and not row.match:
                row.shows_title = box.currentData()

    def move_row(self, step):
        number = self.table.currentRow()
        if not (0 <= number < len(self.rows) and 0 <= number + step < len(self.rows)):
            return
        self.read_table()
        rows = self.rows
        rows[number], rows[number + step] = rows[number + step], rows[number]
        self.show_rows(rows)
        self.table.selectRow(number + step)

    # Import

    def on_import(self):
        self.on_marker_changed()  # on a Mac, clicking a button does not leave the text field
        self.read_table()
        ticked = [row for row in self.rows if row.ticked]
        if not ticked:
            self.say(tr('status.nothing_ticked'))
            return
        undecided = [row.title for row in ticked if row.song_status == CHOOSE]
        if undecided:
            self.say(tr('status.undecided', songs=', '.join(undecided)))
            return
        files = [row.file for row in ticked if row.kind == PRESENTATION]
        if files and not service.can_show_pdf():
            self.say(tr('status.no_pdf'))
            return
        client, new_service = self.client, self.new_service_box.isChecked()
        self.cancelled = False
        folder = AppLocation.get_section_data_path('churchtools') / str(self.event_box.currentData())

        def prepare():
            """Do everything that can fail before the service changes."""
            ready, problems = {}, []
            for file in files:
                try:
                    ready[file.id] = prepare_presentation(client, file, folder)
                except ChurchToolsError as error:
                    problems.append((file.id, '{}: {}'.format(file.name, error)))
                except Exception:
                    log.exception('A presentation cannot be prepared')
                    problems.append((file.id, '{}: {}'.format(file.name, tr('error.unexpected'))))
            return ready, problems
        self.run(tr('status.preparing' if files else 'status.importing'), prepare,
                 lambda result: self.on_prepared(ticked, new_service, *result))

    def on_prepared(self, ticked, new_service, ready, problems):
        if self.cancelled:
            self.say(tr('status.nothing_imported'))
            return
        if problems:
            failed = {file_id for file_id, _ in problems}
            for row in self.rows:
                if row.file and row.file.id in failed:
                    row.ticked = False
            self.show_rows(self.rows)
            self.say(tr('status.problems', problems='\n'.join(text for _, text in problems)))
            return
        manager = Registry().get('service_manager')
        if new_service and manager.service_items:
            if manager.on_new_service_clicked() is False:
                self.say(tr('status.nothing_imported'))
                return
        elif new_service:
            # An emptied service still has its file name, and saving would overwrite that file.
            manager.new_file()
        choices, left_out = self.choices(), []
        application = Registry().get('application')
        application.set_busy_cursor()
        try:
            for row in ticked:
                try:
                    added = self._add(row, ready)
                except Exception:  # the rest of the service should still arrive
                    log.exception('An item cannot be added')
                    added = False
                if not added:
                    left_out.append(row.title)
                elif row.picked and row.item.song_id:
                    choices[row.item.song_id] = row.match.song.id, row.match.song.title
        finally:
            application.set_normal_cursor()
        self.settings.setValue('churchtools/choices', json.dumps(choices))
        # A second click should not add everything twice.
        self.show_rows([])
        done = tr('status.added', count=len(ticked) - len(left_out))
        self.say(done + (' ' + tr('status.left_out', titles=', '.join(left_out)) if left_out else ''))

    @staticmethod
    def _add(row, ready):
        if row.match and row.match.song:
            return service.add_song(row.match.song.id)
        if row.kind == PRESENTATION:
            return service.add_presentation(ready[row.file.id])
        if row.kind == RECURRING:
            return recurring.add_to_service(row.element)
        return service.add_text(row.title) if row.shows_title else service.add_placeholder(row.title)

    # Background work

    def run(self, message, function, when_done):
        if self.busy:
            return
        self.say(message)
        self._set_busy(True)
        self._when_done = when_done
        job = Job(function)
        job.finished.connect(self._on_job_finished)
        job.failed.connect(self._on_job_failed)
        # Each needs its own name, because OpenLP forgets the last one only a moment after it is done.
        self._jobs = getattr(self, '_jobs', 0) + 1
        run_thread(job, '{}_{}'.format(THREAD_NAME, self._jobs))

    @QtCore.pyqtSlot(object)
    def _on_job_finished(self, result):
        self._set_busy(False)
        self._when_done(result)

    @QtCore.pyqtSlot(str)
    def _on_job_failed(self, message):
        self._set_busy(False)
        self.say(message)

    def _set_busy(self, busy):
        self.busy = busy
        self._update_buttons()

    def _update_buttons(self):
        for widget in (self.address_edit, self.token_edit, self.connect_button, self.event_box, self.past_box,
                       self.marker_edit, self.table, self.new_service_box, self.recurring_button):
            widget.setEnabled(not self.busy)
        for button in (self.up_button, self.down_button, self.import_button):
            button.setEnabled(not self.busy and bool(self.rows))

    def say(self, message):
        self.status_label.setText(message)
