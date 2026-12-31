# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
from churchtools.matching import CHOOSE, MATCHED, MISSING, Song, SongPool, clean_ccli, clean_title  # noqa: E402


class TestCleaning(unittest.TestCase):
    def test_ccli(self):
        for text, number in {'#7654321': '7654321', 'CCLI-Liednummer7654322': '7654322', ' 07654323 ': '7654323',
                             '123456': '', '': '', None: '', 'n/a': '', '12 / 34567': '', '0': ''}.items():
            with self.subTest(text):
                self.assertEqual(number, clean_ccli(text))

    def test_title(self):
        self.assertEqual(clean_title('Groß ist der Herr!'), clean_title('GROSS  ist der Herr'))
        self.assertEqual(clean_title("Lord's Song"), clean_title('Lord’s song'))
        self.assertEqual(clean_title('Gu\u0308te'), clean_title('G\u00fcte'))
        self.assertNotEqual(clean_title('Grace (Chains)'), clean_title('Grace'))


class TestSongPool(unittest.TestCase):
    def find(self, songs, *wanted):
        return SongPool(songs).find(*wanted)

    def test_number_wins_over_title(self):
        songs = [Song(1, 'Alpha', 'a', ccli='#1111'), Song(2, 'Beta', 'b', ccli='2222')]
        match = self.find(songs, 'Beta', '1111')
        self.assertEqual((MATCHED, 1), (match.status, match.song.id))
        self.assertIn('title is different', match.reason)

    def test_identical_copies_are_one_song(self):
        songs = [Song(1, 'Alpha', 'a', ccli='1111', verse_order='v1 c1', modified='2024'),
                 Song(2, 'Alpha', '<b>A!</b>', ccli='1111', modified='2025')]
        self.assertEqual(1, self.find(songs, 'Alpha', '1111').song.id)

    def test_lyrics_in_openlps_format_are_compared(self):
        text = '<song version="1.0"><lyrics><verse type="v" label="1"><![CDATA[{}]]></verse></lyrics></song>'
        for second, status in (('Und er ist gut', CHOOSE), ('And He is good!', MATCHED)):
            with self.subTest(second):
                songs = [Song(1, 'Alpha', text.format('And he is good'), ccli='1111', verse_order='v1'),
                         Song(2, 'Alpha', text.format(second), ccli='1111', verse_order='v1')]
                self.assertEqual(status, self.find(songs, 'Alpha', '1111').status)

    def test_other_verse_order_is_a_question(self):
        songs = [Song(1, 'Alpha', 'a', ccli='1111', verse_order='v1'),
                 Song(2, 'Alpha', 'a', ccli='1111', verse_order='v2')]
        self.assertEqual(CHOOSE, self.find(songs, 'Alpha', '1111').status)

    def test_newest_version_comes_first(self):
        songs = [Song(1, 'Alpha', 'a', modified='2024'), Song(2, 'Alpha', 'b', modified='2025')]
        self.assertEqual([2, 1], [song.id for song in self.find(songs, 'Alpha').candidates])

    def test_title_decides_between_songs_with_one_number(self):
        songs = [Song(1, 'Alpha', 'a', ccli='1111'), Song(2, 'Beta', 'b', ccli='1111')]
        self.assertEqual(2, self.find(songs, 'Beta', '1111').song.id)
        self.assertEqual([1, 2], [song.id for song in self.find(songs, 'Gamma', '1111').candidates])

    def test_title_without_number(self):
        songs = [Song(1, 'Alpha', 'a'), Song(2, 'Beta', 'b', alternate_title='Zwei')]
        self.assertEqual(1, self.find(songs, 'alpha', '9999').song.id)
        self.assertEqual(2, self.find(songs, 'Zwei').song.id)

    def test_same_title_with_other_number_is_a_question(self):
        self.assertEqual(CHOOSE, self.find([Song(1, 'Alpha', 'a', ccli='1111')], 'Alpha', '2222').status)
        copies = [Song(1, 'Alpha', 'a', ccli='1111'), Song(2, 'Alpha', 'a', modified='2025')]
        self.assertEqual(CHOOSE, self.find(copies, 'Alpha', '2222').status)

    def test_several_versions_and_similar_titles_are_questions(self):
        songs = [Song(1, 'Alpha', 'a'), Song(2, 'Alpha', 'b'), Song(3, 'A song about the light', 'c')]
        self.assertEqual(CHOOSE, self.find(songs, 'Alpha').status)
        self.assertEqual(CHOOSE, self.find(songs, 'A song about the lights').status)

    def test_missing(self):
        self.assertEqual(MISSING, self.find([Song(1, 'Alpha', 'a')], 'Something else').status)
        self.assertEqual(MISSING, self.find([Song(1, '???', 'a')], '').status)


if __name__ == '__main__':
    unittest.main()
