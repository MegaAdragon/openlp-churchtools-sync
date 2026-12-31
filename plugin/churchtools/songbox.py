# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""The field in which the operator finds the OpenLP song for an agenda item."""
from collections import Counter

from PyQt5 import QtCore, QtWidgets

from .i18n import tr
from .matching import lyrics_text


def song_entries(songs):
    """What the field shows for each song, as (text, tooltip, song id) in alphabetical order."""
    def name(song):
        return ' / '.join(filter(None, (song.title, song.alternate_title)))

    count, entries = Counter(name(song) for song in songs), []
    for song in songs:
        text = name(song)
        if count[text] > 1:
            text = '{}  [{}]'.format(text, song.verse_order or tr('row.no_order'))
        first_line = ' '.join(lyrics_text(song.lyrics).split())[:60]
        entries.append((text, 'CCLI {}\n{}...'.format(song.ccli or '-', first_line), song.id))
    return sorted(entries, key=lambda entry: entry[0].casefold())


class SongBox(QtWidgets.QComboBox):
    """A list to pick from that is also a search field. Its text only counts while it is one of the entries."""
    edited = QtCore.pyqtSignal()

    def __init__(self, entries, first_ids, others, selected):
        """
        :param entries: from song_entries()
        :param first_ids: the songs that fit best, which are on top of the list
        :param others: further choices above the songs, as (text, data)
        :param selected: the data of the entry to start with, or None
        """
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        # A long title should not make the column wider than the window.
        self.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for text, data in others:
            self.addItem(text, data)
        position = {song_id: number for number, song_id in enumerate(first_ids)}
        best = sorted((entry for entry in entries if entry[2] in position), key=lambda entry: position[entry[2]])
        self._add_songs(best)
        if self.count():
            self.insertSeparator(self.count())
        self._add_songs(entry for entry in entries if entry[2] not in position)
        completer = self.completer()
        completer.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        completer.setFilterMode(QtCore.Qt.MatchContains)
        self.setCurrentIndex(-1 if selected is None else self.findData(selected))
        self.lineEdit().setPlaceholderText(tr('row.search'))
        self.lineEdit().setClearButtonEnabled(True)
        self.lineEdit().setCursorPosition(0)
        # Two songs can have the same text, and the same song can be picked again after typing.
        self.currentIndexChanged.connect(lambda: self.edited.emit())
        self.lineEdit().textChanged.connect(lambda: self.edited.emit())

    def _add_songs(self, entries):
        for text, tooltip, song_id in entries:
            self.addItem(text, song_id)
            self.setItemData(self.count() - 1, tooltip, QtCore.Qt.ToolTipRole)

    def chosen(self):
        """The data of the chosen entry, or None while the text is empty or unfinished."""
        number = self.currentIndex()
        return self.itemData(number) if number >= 0 and self.currentText() == self.itemText(number) else None

    def wheelEvent(self, event):
        """Scrolling through the table must not change a song on the way."""
        event.ignore()

    def keyPressEvent(self, event):
        """The arrow keys would otherwise switch to the next song in the alphabet."""
        if event.key() in (QtCore.Qt.Key_Up, QtCore.Qt.Key_Down):
            self.showPopup()
        else:
            super().keyPressEvent(event)
