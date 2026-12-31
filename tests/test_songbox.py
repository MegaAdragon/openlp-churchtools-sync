# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""Needs PyQt5, which OpenLP brings along but a plain Python does not have. Without it, these tests are skipped."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PyQt5 import QtCore, QtTest, QtWidgets
except ImportError:
    raise unittest.SkipTest('PyQt5 is not installed')
from churchtools.matching import Song  # noqa: E402
from churchtools.songbox import SongBox, song_entries  # noqa: E402

SONGS = [Song(1, 'Stille Nacht', 'a', alternate_title='Silent Night'), Song(2, 'Amazing Grace', 'b', verse_order='v1'),
         Song(3, 'Amazing Grace', 'c', verse_order='v1'), Song(4, 'Joy to the World', 'd')]
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestSongBox(unittest.TestCase):
    def box(self, first=(), others=(), selected=None):
        box = SongBox(song_entries(SONGS), first, others, selected)
        self.addCleanup(box.deleteLater)
        box.show()
        box.activateWindow()
        box.lineEdit().setFocus()
        app.processEvents()
        return box

    def pick(self, box, text):
        box.lineEdit().selectAll()
        QtTest.QTest.keyClicks(box.lineEdit(), text)
        popup = box.completer().popup()
        QtTest.QTest.keyClick(popup, QtCore.Qt.Key_Down)
        QtTest.QTest.keyClick(popup, QtCore.Qt.Key_Return)
        app.processEvents()

    def test_only_equal_titles_show_the_verse_order(self):
        texts = [entry[0] for entry in song_entries(SONGS)]
        self.assertEqual(['Amazing Grace  [v1]'] * 2 + ['Joy to the World', 'Stille Nacht / Silent Night'], texts)

    def test_best_songs_are_on_top_and_only_once(self):
        box = self.box(first=[4, 3])
        self.assertEqual([4, 3, None, 2, 1], [box.itemData(number) for number in range(box.count())])
        self.assertIsNone(box.chosen())

    def test_search_finds_any_part_of_the_title(self):
        box = self.box()
        self.pick(box, 'night')
        self.assertEqual(1, box.chosen())

    def test_unfinished_text_is_no_choice(self):
        box = self.box(selected=4)
        self.assertEqual(4, box.chosen())
        QtTest.QTest.keyClicks(box.lineEdit(), 'x')
        self.assertIsNone(box.chosen())
        self.pick(box, 'joy')
        self.assertEqual(4, box.chosen())

    def test_enter_keeps_the_picked_one_of_two_equal_texts(self):
        box = self.box(selected=3)
        QtTest.QTest.keyClick(box.lineEdit(), QtCore.Qt.Key_Return)
        self.assertEqual(3, box.chosen())

    def test_arrow_keys_do_not_switch_songs(self):
        box = self.box(selected=3)
        QtTest.QTest.keyClick(box, QtCore.Qt.Key_Down)
        self.assertEqual(3, box.chosen())

    def test_other_choices(self):
        box = self.box(others=[('Empty slide', 'empty')], selected='empty')
        self.assertEqual('empty', box.chosen())


if __name__ == '__main__':
    unittest.main()
