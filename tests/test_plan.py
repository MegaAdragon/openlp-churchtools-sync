# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
from churchtools import files  # noqa: E402
from churchtools.agenda import HEADER, SONG, TEXT, AgendaItem, AttachedFile  # noqa: E402
from churchtools.client import ChurchToolsError  # noqa: E402
from churchtools.matching import CHOOSE, MATCHED, MISSING, Song, SongPool  # noqa: E402
from churchtools.plan import PRESENTATION, RECURRING, add_recurring, find_marker, make_plan, place_presentations, \
    song_name  # noqa: E402

SERMON = AttachedFile('900', 'Folien.pptx', 'https://x/900')


class TestMarker(unittest.TestCase):
    def find(self, marker, *items):
        return find_marker([AgendaItem(kind, title) for kind, title in items], marker)

    def test_whole_word_wins(self):
        self.assertEqual(1, self.find('Predigt', (TEXT, 'Predigttext lesen'), (HEADER, 'PREDIGT: Lukas 2')))
        self.assertEqual(0, self.find('Predigt', (TEXT, 'Predigttext lesen')))

    def test_songs_are_never_the_marker(self):
        self.assertIsNone(self.find('Predigt', (SONG, 'Predigt'), (TEXT, 'Segen')))

    def test_several_words_and_none(self):
        self.assertEqual(0, self.find('Predigt, Sermon', (TEXT, 'Sermon')))
        self.assertIsNone(self.find(' , ', (TEXT, 'Sermon')))


class TestPlan(unittest.TestCase):
    def test_presentations_follow_the_marker(self):
        items = [AgendaItem(TEXT, 'Predigt'), AgendaItem(TEXT, 'Segen')]
        others = [AttachedFile('1', 'Noten.pdf', ''), AttachedFile('2', 'Bild.jpg', '')]
        rows, found = make_plan(items, [SERMON] + others, SongPool([]), 'Predigt', {})
        self.assertTrue(found)
        self.assertEqual([(TEXT, 'Predigt', True), (PRESENTATION, 'Folien.pptx', False),
                          (PRESENTATION, 'Noten.pdf', False), (TEXT, 'Segen', True)],
                         [(row.kind, row.title, row.ticked) for row in rows])

    def test_presentations_go_last_without_a_marker(self):
        rows, found = make_plan([AgendaItem(TEXT, 'Segen')], [SERMON], SongPool([]), 'Predigt', {})
        self.assertFalse(found)
        self.assertEqual(PRESENTATION, rows[-1].kind)

    def test_earlier_choice_is_used_only_while_it_fits(self):
        pool = SongPool([Song(1, 'Alpha', 'a'), Song(2, 'Alpha', 'b')])
        item = AgendaItem(SONG, 'Alpha', song_id=5)
        for choices, status in (({5: (2, 'Alpha')}, MATCHED), ({5: (2, '')}, MATCHED), ({5: (9, 'Alpha')}, CHOOSE),
                                ({}, CHOOSE)):
            with self.subTest(choices):
                self.assertEqual(status, make_plan([item], [], pool, '', choices)[0][0].match.status)

    def test_choice_by_hand_wins_while_the_song_has_its_title(self):
        pool = SongPool([Song(1, 'Stille Nacht', 'a'), Song(2, 'Joy to the World', 'b')])
        for title, choice, status, song_id in (
                ('Silent Night', (1, 'Stille Nacht'), MATCHED, 1),
                ('Joy to the World', (1, 'Stille Nacht'), MATCHED, 1),  # corrects a wrong match
                ('Silent Night', (1, 'Deleted song'), MISSING, None),  # another song has its id now
                ('Silent Night', (1, ''), MISSING, None)):
            with self.subTest(title=title, choice=choice):
                match = make_plan([AgendaItem(SONG, title, song_id=5)], [], pool, '', {5: choice})[0][0].match
                self.assertEqual((status, song_id), (match.status, match.song and match.song.id))


class TestMovingPresentations(unittest.TestCase):
    def test_only_presentations_move(self):
        parts = {'beginning': [mock.Mock(title='Predigt-Countdown')], 'end': [mock.Mock(title='Tschüss')]}
        items = [AgendaItem(TEXT, 'Predigt'), AgendaItem(TEXT, 'Segen'), AgendaItem(TEXT, 'Infos')]
        rows = add_recurring(make_plan(items, [SERMON], SongPool([]), 'Predigt', {})[0], parts)
        rows[3], rows[4] = rows[4], rows[3]  # the operator swapped Segen and Infos
        rows[4].ticked = False
        for marker, found, titles in (
                ('Infos', True, ['Predigt-Countdown', 'Predigt', 'Infos', 'Folien.pptx', 'Segen', 'Tschüss']),
                ('Nowhere', False, ['Predigt-Countdown', 'Predigt', 'Infos', 'Segen', 'Folien.pptx', 'Tschüss']),
                ('Predigt', True, ['Predigt-Countdown', 'Predigt', 'Folien.pptx', 'Infos', 'Segen', 'Tschüss'])):
            with self.subTest(marker):
                rows, has_marker = place_presentations(rows, marker)
                self.assertEqual((found, titles), (has_marker, [row.title for row in rows]))
        self.assertEqual(['Folien.pptx', 'Segen'], sorted(row.title for row in rows if not row.ticked))


class TestSongsWithoutALink(unittest.TestCase):
    def test_song_name(self):
        for title, name in (('Lied - Alpha (Live)', 'Alpha (Live)'), ('LIED 2: Alpha', 'Alpha'), ('Song – Alpha', 'Alpha'),
                            ('Liedvortrag - Chor', ''), ('Lied', ''), ('Lied-Block', ''), ('Segen', '')):
            with self.subTest(title):
                self.assertEqual(name, song_name(title))

    def test_title_decides(self):
        pool = SongPool([Song(1, 'Alpha', 'a', ccli='1111'), Song(2, 'Silent Night Holy Night', 'b')])
        items = [AgendaItem(TEXT, 'Lied - Alpha'), AgendaItem(SONG, 'Alpha'), AgendaItem(TEXT, 'Lied - Silent Night'),
                 AgendaItem(TEXT, 'Lied - Unknown'), AgendaItem(TEXT, 'Alpha')]
        rows = make_plan(items, [], pool, '', {})[0]
        self.assertEqual([(SONG, MATCHED), (SONG, MATCHED), (SONG, CHOOSE), (TEXT, MISSING), (TEXT, '')],
                         [(row.kind, row.song_status) for row in rows])
        self.assertIn('No song is linked', rows[0].match.reason)
        self.assertTrue(rows[3].ticked and 'No song is linked' in rows[3].match.reason and not rows[4].match)


class TestRecurring(unittest.TestCase):
    def test_parts_surround_the_agenda(self):
        parts = {'beginning': [mock.Mock(title='Countdown.mp4')], 'end': [mock.Mock(title='Tschüss')]}
        rows = add_recurring(make_plan([AgendaItem(TEXT, 'Segen')], [SERMON], SongPool([]), '', {})[0], parts)
        self.assertEqual([(RECURRING, 'Countdown.mp4', True), (TEXT, 'Segen', True), (PRESENTATION, 'Folien.pptx', False),
                          (RECURRING, 'Tschüss', True)], [(row.kind, row.title, row.ticked) for row in rows])


class TestFiles(unittest.TestCase):
    def prepare(self, file, content):
        client = mock.Mock(download=lambda url, target: target.write_bytes(content))
        with tempfile.TemporaryDirectory() as folder:
            try:
                path = files.prepare_presentation(client, file, folder)
                return path.name, path.read_bytes(), path.parent.parent == Path(folder)
            finally:
                self.assertFalse([p for p in Path(folder).rglob('ct-*')], 'leftovers')

    def test_pdf_stays_in_its_folder(self):
        self.assertEqual(('passwd.pdf', b'%PDF-1', True),
                         self.prepare(AttachedFile('../1', '../../etc/passwd.pdf', ''), b'%PDF-1'))

    def test_powerpoint_is_converted(self):
        with mock.patch.object(files, 'powerpoint_to_pdf', lambda source, target: target.write_bytes(b'%PDF-2')):
            self.assertEqual(('Folien.pdf', b'%PDF-2', True), self.prepare(SERMON, b'PK..'))

    def test_web_page_instead_of_a_file(self):
        with self.assertRaisesRegex(ChurchToolsError, 'may see'):
            self.prepare(SERMON, b'<html>')


if __name__ == '__main__':
    unittest.main()
