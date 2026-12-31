# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window where the operator picks what every service begins and ends with."""
from PyQt5 import QtCore, QtWidgets

from openlp.core.common.registry import Registry

from . import recurring
from .client import ChurchToolsError
from .i18n import tr
from .plan import BEGINNING, END


class RecurringDialog(QtWidgets.QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr('recurring.title'))
        self.resize(760, 480)
        hint = QtWidgets.QLabel(tr('recurring.hint'))
        hint.setWordWrap(True)
        self.service_items = recurring.current_service()
        self.service_list = QtWidgets.QListWidget()
        self.service_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        for item in self.service_items:
            self.service_list.addItem(self._label(item.get_display_title(), item.name))
        left = QtWidgets.QVBoxLayout()
        left.addWidget(QtWidgets.QLabel(tr('recurring.current')))
        left.addWidget(self.service_list)
        add_row = QtWidgets.QHBoxLayout()
        self.add_buttons = {}
        for part in (BEGINNING, END):
            button = self._button(tr('recurring.add_' + part), lambda _, part=part: self.add(part))
            button.setEnabled(bool(self.service_items))
            self.add_buttons[part] = button
            add_row.addWidget(button)
        left.addLayout(add_row)

        right = QtWidgets.QVBoxLayout()
        self.lists = {}
        for part, elements in recurring.load().items():
            right.addWidget(QtWidgets.QLabel(tr('recurring.' + part)))
            self.lists[part] = QtWidgets.QListWidget()
            right.addWidget(self.lists[part])
            for element in elements:
                self._append(part, element)
            row = QtWidgets.QHBoxLayout()
            row.addWidget(self._button(tr('window.up'), lambda _, part=part: self.move_element(part, -1)))
            row.addWidget(self._button(tr('window.down'), lambda _, part=part: self.move_element(part, 1)))
            row.addWidget(self._button(tr('recurring.remove'), lambda _, part=part: self.remove(part)))
            row.addStretch()
            right.addLayout(row)

        columns = QtWidgets.QHBoxLayout()
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self.status_label = QtWidgets.QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(QtCore.Qt.PlainText)
        self.save_button = self._button(tr('recurring.save'), lambda _: self.save())
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self._button(tr('recurring.cancel'), lambda _: self.reject()))
        buttons.addWidget(self.save_button)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(hint)
        layout.addLayout(columns)
        layout.addWidget(self.status_label)
        layout.addLayout(buttons)

    @staticmethod
    def _button(text, action):
        button = QtWidgets.QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        return button

    @staticmethod
    def _label(title, plugin):
        return '{}  ({})'.format(title, recurring.plugin_title(plugin))

    def _append(self, part, element):
        entry = QtWidgets.QListWidgetItem(self._label(element.title, element.plugin))
        entry.setData(QtCore.Qt.UserRole, element)
        self.lists[part].addItem(entry)

    def add(self, part):
        rows = sorted(index.row() for index in self.service_list.selectedIndexes())
        problems = [] if rows else [tr('recurring.nothing_selected')]
        application = Registry().get('application')
        application.set_busy_cursor()  # copying a video can take a moment
        try:
            for row in rows:
                try:
                    self._append(part, recurring.capture(self.service_items[row]))
                except (ChurchToolsError, OSError) as error:
                    problems.append(str(error))
        finally:
            application.set_normal_cursor()
        self.status_label.setText('\n'.join(problems))

    def move_element(self, part, step):
        box = self.lists[part]
        row = box.currentRow()
        if row >= 0 and 0 <= row + step < box.count():
            box.insertItem(row + step, box.takeItem(row))
            box.setCurrentRow(row + step)

    def remove(self, part):
        box = self.lists[part]
        if box.currentRow() >= 0:
            box.takeItem(box.currentRow())

    def save(self):
        try:
            recurring.save({part: [box.item(row).data(QtCore.Qt.UserRole) for row in range(box.count())]
                            for part, box in self.lists.items()})
        except OSError as error:
            self.status_label.setText(str(error))
            return
        self.accept()
