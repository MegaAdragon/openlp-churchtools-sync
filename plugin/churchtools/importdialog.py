"""The window behind Tools > Import from ChurchTools: pick an event, check the preview, import."""
import json
import logging
import re
from datetime import date

from PyQt5 import QtCore, QtWidgets

from openlp.core.common.applocation import AppLocation
from openlp.core.common.registry import Registry
from openlp.core.threading import ThreadWorker, run_thread

from . import keychain, service
from .agenda import HEADER, SONG, TEXT, load_agenda, read_event, read_files
from .client import ChurchTools, ChurchToolsError, NotFound
from .files import prepare_presentation
from .matching import CHOOSE, MATCHED, MISSING, SongPool
from .plan import PRESENTATION, make_plan

log = logging.getLogger(__name__)

THREAD_NAME = 'churchtools'
KINDS = {HEADER: 'Heading', TEXT: 'Text', SONG: 'Song', PRESENTATION: 'Presentation'}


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
            self.failed.emit('Something went wrong. The details are in the OpenLP log.')
        self.quit.emit()


class ImportDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.settings = Registry().get('settings')
        self.client = None
        self.rows = []
        self.busy = False
        self._setup_ui()

    def _setup_ui(self):
        self.setWindowTitle('Import from ChurchTools')
        self.resize(820, 560)
        self.address_edit = QtWidgets.QLineEdit()
        self.address_edit.setPlaceholderText('yourchurch.church.tools')
        self.token_edit = QtWidgets.QLineEdit()
        self.token_edit.setEchoMode(QtWidgets.QLineEdit.Password)
        self.connect_button = QtWidgets.QPushButton('Connect')
        self.connect_button.clicked.connect(self.on_connect)
        self.marker_edit = QtWidgets.QLineEdit()
        self.marker_edit.setToolTip('Presentations are placed after the agenda item with this word. '
                                    'Separate several words with commas.')
        self.marker_edit.editingFinished.connect(self.on_marker_changed)
        self.event_box = QtWidgets.QComboBox()
        self.event_box.activated.connect(self.load_event)
        self.past_box = QtWidgets.QCheckBox('Past events')
        self.past_box.setToolTip('List the latest past events instead of the next ones, for example for a test.')
        self.past_box.clicked.connect(self.on_past_clicked)
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Import', 'ChurchTools', 'OpenLP', 'Note'])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.Stretch)
        self.up_button = QtWidgets.QPushButton('Move up')
        self.up_button.clicked.connect(lambda: self.move_row(-1))
        self.down_button = QtWidgets.QPushButton('Move down')
        self.down_button.clicked.connect(lambda: self.move_row(1))
        self.new_service_box = QtWidgets.QCheckBox('Start a new service first')
        self.status_label = QtWidgets.QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(QtCore.Qt.PlainText)
        self.import_button = QtWidgets.QPushButton('Import')
        self.import_button.clicked.connect(self.on_import)
        close_button = QtWidgets.QPushButton('Close')
        close_button.clicked.connect(self.reject)
        # Otherwise Enter in a text field would start the import.
        for button in (self.connect_button, self.up_button, self.down_button, close_button, self.import_button):
            button.setAutoDefault(False)
        for edit in (self.address_edit, self.token_edit):
            edit.returnPressed.connect(self.on_connect)

        form = QtWidgets.QFormLayout()
        address_row = QtWidgets.QHBoxLayout()
        address_row.addWidget(self.address_edit, 3)
        address_row.addWidget(QtWidgets.QLabel('Login token:'))
        address_row.addWidget(self.token_edit, 2)
        address_row.addWidget(self.connect_button)
        form.addRow('Address:', address_row)
        event_row = QtWidgets.QHBoxLayout()
        event_row.addWidget(self.event_box, 1)
        event_row.addWidget(self.past_box)
        form.addRow('Event:', event_row)
        form.addRow('Presentations go to:', self.marker_edit)
        buttons = QtWidgets.QHBoxLayout()
        for widget in (self.up_button, self.down_button, self.new_service_box):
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
        self.address_edit.setText(self.settings.value('churchtools/address'))
        self.marker_edit.setText(self.settings.value('churchtools/marker'))
        self.new_service_box.setChecked(True)
        self.show()
        self.raise_()
        if self.busy:
            return
        self.past_box.setChecked(False)
        self.show_rows([])
        if self.address_edit.text() and (self.client or keychain.AVAILABLE):
            self.on_connect()
        else:
            self.say('Enter the address and login token of your ChurchTools.')

    def on_past_clicked(self):
        if self.client:
            self.on_connect()

    def on_connect(self):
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
                    raise ChurchToolsError('Enter the login token.')
                client = ChurchTools(address, saved)
            events = [read_event(event) for event in client.events(date.today(), past=past)]
            # Only keep a token that worked.
            is_saved = not typed or keychain.save_token(host, typed)
            return client, events, is_saved
        self.run('Connecting to ChurchTools...', connect, self.on_connected)

    def on_connected(self, result):
        self.client, events, is_saved = result
        self.settings.setValue('churchtools/address', self.address_edit.text().strip())
        self.token_edit.clear()
        self.token_edit.setPlaceholderText('saved' if is_saved else 'kept until OpenLP closes')
        for event in events:
            when = event.start.strftime('%d.%m.%Y %H:%M  ') if event.start else ''
            self.event_box.addItem(when + event.name, event.id)
        if events:
            self.load_event()
        else:
            self.say('ChurchTools shows no {} events to this account.'.format(
                'past' if self.past_box.isChecked() else 'upcoming'))

    # Preview

    def on_marker_changed(self):
        marker = self.marker_edit.text().strip()
        if marker != self.settings.value('churchtools/marker'):
            self.settings.setValue('churchtools/marker', marker)
            if self.rows:
                self.load_event()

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
        self.run('Loading the agenda...', load, self.on_agenda)

    def on_agenda(self, result):
        items, files = result
        songs = service.read_songs()
        rows, has_marker = make_plan(items, files, SongPool(songs or []), self.marker_edit.text(), self.choices())
        self.show_rows(rows)
        notes = []
        if songs is None:
            notes.append('The song plugin is switched off in OpenLP.')
        count = {status: sum(row.kind == SONG and row.match.status == status for row in rows)
                 for status in (CHOOSE, MISSING)}
        if count[CHOOSE]:
            notes.append('Songs to choose a version for: {}.'.format(count[CHOOSE]))
        if count[MISSING]:
            notes.append('Songs that are not in OpenLP: {}.'.format(count[MISSING]))
        if not has_marker and any(row.kind == PRESENTATION for row in rows):
            notes.append('No agenda item contains "{}", so presentations are at the end.'.format(
                self.marker_edit.text().strip()))
        self.say(' '.join(notes) or 'Ready to import.')

    def choices(self):
        try:
            saved = self.settings.value('churchtools/choices')
            if isinstance(saved, str):  # OpenLP already decodes what looks like JSON
                saved = json.loads(saved)
            return {int(song): int(choice) for song, choice in saved.items()}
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
        tick = QtWidgets.QTableWidgetItem()
        missing = row.kind == SONG and row.match.status == MISSING
        if missing or not row.title:
            tick.setFlags(QtCore.Qt.ItemIsSelectable)
            row.ticked = False
        else:
            tick.setFlags(QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
            tick.setCheckState(QtCore.Qt.Checked if row.ticked else QtCore.Qt.Unchecked)
        self.table.setItem(number, 0, tick)
        self.table.setItem(number, 1, QtWidgets.QTableWidgetItem('{}: {}'.format(KINDS[row.kind], row.title)))
        target, note = '', row.note
        if row.kind == SONG:
            note = row.match.reason
            if row.match.candidates:
                self.table.setCellWidget(number, 2, self._version_box(row))
            elif row.match.song:
                target = row.match.song.title
        elif row.kind == PRESENTATION:
            target = 'Presentation (PDF)'
        elif row.title:
            self.table.setCellWidget(number, 2, self._slide_box(row))
        self.table.setItem(number, 2, QtWidgets.QTableWidgetItem(target))
        self.table.setItem(number, 3, QtWidgets.QTableWidgetItem(note))

    @staticmethod
    def _version_box(row):
        box = QtWidgets.QComboBox()
        box.addItem('Please choose', None)
        for song in row.match.candidates:
            first_line = ' '.join(song_text(song).split())[:60]
            box.addItem('{}  [{}]'.format(song.title, song.verse_order or 'no verse order'), song.id)
            box.setItemData(box.count() - 1, 'CCLI {}\n{}...'.format(song.ccli or '-', first_line),
                            QtCore.Qt.ToolTipRole)
        if row.match.song:
            box.setCurrentIndex(box.findData(row.match.song.id))
        return box

    @staticmethod
    def _slide_box(row):
        box = QtWidgets.QComboBox()
        box.addItem('Empty slide', False)
        box.addItem('Slide with this text', True)
        box.setCurrentIndex(int(row.shows_title))
        return box

    def read_table(self):
        """Take over what the operator ticked and chose."""
        for number, row in enumerate(self.rows):
            row.ticked = self.table.item(number, 0).checkState() == QtCore.Qt.Checked
            box = self.table.cellWidget(number, 2)
            if box and row.kind != SONG:
                row.shows_title = box.currentData()
            elif box:
                chosen = box.currentData()
                row.match = type(row.match)(
                    MATCHED if chosen else CHOOSE, next((s for s in row.match.candidates if s.id == chosen), None),
                    row.match.candidates, row.match.reason)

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
        self.read_table()
        ticked = [row for row in self.rows if row.ticked]
        if not ticked:
            self.say('Nothing is ticked.')
            return
        undecided = [row.title for row in ticked if row.kind == SONG and not row.match.song]
        if undecided:
            self.say('Choose a version, or remove the tick, for: ' + ', '.join(undecided))
            return
        files = [row.file for row in ticked if row.kind == PRESENTATION]
        if files and not service.can_show_pdf():
            self.say('OpenLP cannot show PDFs. Switch on the Presentations plugin and its PDF option first.')
            return
        client = self.client
        folder = AppLocation.get_section_data_path('churchtools') / str(self.event_box.currentData())

        def prepare():
            """Do everything that can fail before the service changes."""
            ready, problems = {}, []
            for file in files:
                try:
                    ready[file.id] = prepare_presentation(client, file, folder)
                except ChurchToolsError as error:
                    problems.append((file.id, '{}: {}'.format(file.name, error)))
            return ready, problems
        self.run('Preparing the presentations...' if files else 'Importing...', prepare,
                 lambda result: self.on_prepared(ticked, *result))

    def on_prepared(self, ticked, ready, problems):
        if problems:
            failed = {file_id for file_id, _ in problems}
            for row in self.rows:
                if row.file and row.file.id in failed:
                    row.ticked = False
            self.show_rows(self.rows)
            self.say('Nothing was imported yet. {}\nThe tick is removed there. Import again to go on without '
                     'it.'.format('\n'.join(text for _, text in problems)))
            return
        manager = Registry().get('service_manager')
        if self.new_service_box.isChecked() and manager.service_items:
            if manager.on_new_service_clicked() is False:
                self.say('Nothing was imported.')
                return
        choices, left_out = self.choices(), []
        application = Registry().get('application')
        application.set_busy_cursor()
        try:
            for row in ticked:
                if not self._add(row, ready):
                    left_out.append(row.title)
                elif row.kind == SONG and row.match.candidates and row.item.song_id:
                    choices[row.item.song_id] = row.match.song.id
        finally:
            application.set_normal_cursor()
        self.settings.setValue('churchtools/choices', json.dumps(choices))
        # A second click should not add everything twice.
        self.show_rows([])
        done = 'Added to the service: {}.'.format(len(ticked) - len(left_out))
        self.say(done + (' OpenLP could not add: {}.'.format(', '.join(left_out)) if left_out else ''))

    @staticmethod
    def _add(row, ready):
        if row.kind == SONG:
            return service.add_song(row.match.song.id)
        if row.kind == PRESENTATION:
            return service.add_presentation(ready[row.file.id])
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
        for widget in (self.connect_button, self.event_box, self.past_box, self.marker_edit, self.table,
                       self.new_service_box):
            widget.setEnabled(not self.busy)
        for button in (self.up_button, self.down_button, self.import_button):
            button.setEnabled(not self.busy and bool(self.rows))

    def say(self, message):
        self.status_label.setText(message)


def song_text(song):
    """The words of a song without OpenLP's markup, to tell versions apart."""
    return re.sub(r'<[^>]*>', ' ', song.lyrics.replace('<![CDATA[', ' ').replace(']]>', ' '))
