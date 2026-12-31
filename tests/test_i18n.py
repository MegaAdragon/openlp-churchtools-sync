# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
import re
import sys
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / 'plugin'
sys.path.insert(0, str(PLUGIN))
from churchtools import i18n  # noqa: E402


class TestTexts(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_language, 'en')

    def test_language_and_fallback(self):
        for code, text in (('de', 'Gleicher Titel'), ('de_AT', 'Gleicher Titel'), ('en', 'Same title'),
                           ('xx', 'Same title'), ('../de', 'Same title'), ('', 'Same title')):
            with self.subTest(code):
                i18n.set_language(code)
                self.assertEqual(text, i18n.tr('match.title'))

    def test_translations_fit_the_english_texts(self):
        english = i18n._read('en')
        for path in i18n.FOLDER.glob('*.json'):
            for key, text in i18n._read(path.stem).items():
                with self.subTest(language=path.stem, key=key):
                    self.assertEqual(sorted(re.findall(r'{\w*}', english[key])), sorted(re.findall(r'{\w*}', text)))

    def test_german_is_complete(self):
        self.assertEqual(i18n._read('en').keys(), i18n._read('de').keys())

    def test_every_text_exists_and_is_used(self):
        code = ''.join(path.read_text(encoding='utf-8') for path in (PLUGIN / 'churchtools').glob('*.py'))
        keys = i18n._read('en').keys()
        self.assertEqual(set(), set(re.findall(r"tr\('([\w.]+)'[,)]", code)) - keys)
        built = {'recurring.' + part for part in ('beginning', 'end', 'add_beginning', 'add_end')}
        self.assertEqual([], [key for key in keys - built if "'{}'".format(key) not in code])


if __name__ == '__main__':
    unittest.main()
