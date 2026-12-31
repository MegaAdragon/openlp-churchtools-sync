# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""
The add-on's own words, one file per language next to this one. en.json is complete; other languages may have gaps.

To add a language, copy en.json to for example fr.json and translate the texts. Keep the {names} in braces.
"""
import json
import re
from pathlib import Path

FOLDER = Path(__file__).parent


def _read(language):
    path = FOLDER / (language + '.json')
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


_english = _read('en')
_texts = _english


def set_language(code):
    """:param code: as in OpenLP's settings, such as 'de' or 'pt_BR'. Without a file for it, the texts stay English."""
    global _texts
    code = code if re.fullmatch(r'\w+', code) else 'en'
    _texts = {**_english, **_read(code.split('_')[0]), **_read(code)}


def tr(key, **values):
    text = _texts[key]
    return text.format(**values) if values else text
