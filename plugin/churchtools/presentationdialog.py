# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window that shows how the presentations of an import are downloaded and converted, and what went wrong."""
import threading

from PyQt5 import QtCore, QtWidgets

from .files import DONE, FAILED, prepare_all
from .i18n import tr
from .jobs import Job, run_job


class PresentationDialog(QtWidgets.QDialog):
    """Closes by itself when all went well. Accepted means that the import goes on with the files in 'ready'."""
    progress = QtCore.pyqtSignal(str, str, str)

    def __init__(self, parent, client, files, folder):
        super().__init__(parent)
        self.client, self.files, self.folder = client, files, folder
        self.ready = {}
        self.cancelled = threading.Event()
        self.setWindowTitle(tr('presentations.title'))
        self.resize(640, 300)
        self.table = QtWidgets.QTableWidget(len(files), 2)
        self.table.setHorizontalHeaderLabels([tr('presentations.file'), tr('presentations.status')])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 220)
        # Errors are longer than a line, and have to be readable in full.
        self.table.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        for number, file in enumerate(files):
            self.table.setItem(number, 0, QtWidgets.QTableWidgetItem(file.name))
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 0)
        self.retry_button = QtWidgets.QPushButton(tr('presentations.retry'))
        self.retry_button.clicked.connect(self.start)
        self.skip_button = QtWidgets.QPushButton(tr('presentations.skip'))
        self.skip_button.clicked.connect(self.accept)
        self.cancel_button = QtWidgets.QPushButton(tr('presentations.cancel'))
        self.cancel_button.clicked.connect(self.reject)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch()
        for button in (self.cancel_button, self.skip_button, self.retry_button):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(self.bar)
        layout.addLayout(buttons)
        self.progress.connect(self.on_progress)
        self.start()

    def start(self):
        """Prepare the files that are not ready yet."""
        files = [file for file in self.files if file.id not in self.ready]
        client, folder, cancelled = self.client, self.folder, self.cancelled
        for file in files:
            self.on_progress(file.id, '', tr('presentations.waiting'))
        self._set_running(True)

        def report(file, state, text):
            self.progress.emit(file.id, state, text)
        job = Job(lambda: prepare_all(client, files, folder, report, cancelled.is_set))
        job.finished.connect(self.on_finished)
        job.failed.connect(self.on_failed)
        run_job(job)

    @QtCore.pyqtSlot(str, str, str)
    def on_progress(self, file_id, state, text):
        number = [file.id for file in self.files].index(file_id)
        sign = {DONE: '\N{CHECK MARK} ', FAILED: '\N{BALLOT X} '}.get(state, '')
        self.table.setItem(number, 1, QtWidgets.QTableWidgetItem(sign + text))

    @QtCore.pyqtSlot(object)
    def on_finished(self, ready):
        if self.cancelled.is_set():
            return
        self.ready.update(ready)
        self._set_running(False)
        if len(self.ready) == len(self.files):
            self.accept()

    @QtCore.pyqtSlot(str)
    def on_failed(self, _message):
        self._set_running(False)

    def _set_running(self, running):
        self.bar.setVisible(running)
        self.retry_button.setVisible(not running)
        self.skip_button.setVisible(not running)

    def reject(self):
        """This does not wait for the background work, which may hang. That work stops the script by itself."""
        self.cancelled.set()
        super().reject()
