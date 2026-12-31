# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Finds the OpenLP song for a ChurchTools song.

A wrong song on the screen is worse than a question, so anything that is not clear is left to the operator.
"""
import difflib
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Optional

from .i18n import tr

MATCHED, CHOOSE, MISSING = 'matched', 'choose', 'missing'
PLACEHOLDERS = {'123', '1234', '12345', '123456', '1234567', '12345678'}


@dataclass(frozen=True)
class Song:
    id: int
    title: str
    lyrics: str
    alternate_title: str = ''
    ccli: str = ''
    verse_order: str = ''
    modified: str = ''


@dataclass(frozen=True)
class Match:
    status: str
    song: Optional[Song] = None
    candidates: List[Song] = field(default_factory=list)
    reason: str = ''


def clean_ccli(text):
    """'#7654321' and 'CCLI-Liednummer7654321' are valid numbers with extra text. Returns '' if there is no number."""
    numbers = re.findall(r'[0-9]+', text or '')
    if len(numbers) != 1:
        return ''
    number = numbers[0].lstrip('0')
    return number if 3 <= len(number) <= 8 and number not in PLACEHOLDERS else ''


def clean_title(text):
    text = unicodedata.normalize('NFKC', text or '').casefold()
    text = re.sub(r"['’‘`´]", '', text)
    return ' '.join(re.sub(r'[\W_]+', ' ', text).split())


def lyrics_text(lyrics):
    """The words of a song without OpenLP's markup. They are inside <![CDATA[...]]>, which looks like one long tag."""
    return re.sub(r'<[^>]*>', ' ', lyrics.replace('<![CDATA[', ' ').replace(']]>', ' '))


def _versions(songs):
    """
    Reduce copies of the same song to one each. A different text or verse order makes it a version of its own.
    The most recently edited version comes first.
    """
    texts = defaultdict(list)
    for song in songs:
        texts[clean_title(lyrics_text(song.lyrics))].append(song)
    result = []
    for copies in texts.values():
        orders = defaultdict(list)
        for song in copies:
            orders[' '.join(song.verse_order.lower().split())].append(song)
        if len(orders) > 1:
            orders.pop('', None)  # the copy with a verse order is the more complete one
        result.extend(max(same, key=lambda song: (song.modified, song.id)) for same in orders.values())
    return sorted(sorted(result, key=lambda song: song.id), key=lambda song: song.modified, reverse=True)


class SongPool:
    def __init__(self, songs):
        self.songs = songs
        self._by_ccli = defaultdict(list)
        self._by_title = defaultdict(list)
        for song in songs:
            number = clean_ccli(song.ccli)
            if number:
                self._by_ccli[number].append(song)
            for title in self._titles(song):
                self._by_title[title].append(song)

    @staticmethod
    def _titles(song):
        return {clean_title(song.title), clean_title(song.alternate_title)} - {''}

    def find(self, title, ccli=''):
        number, title = clean_ccli(ccli), clean_title(title)
        same_number = self._by_ccli.get(number, []) if number else []
        if same_number:
            return self._from_number(_versions(same_number), title)
        return self._from_title(title, number)

    def _from_number(self, versions, title):
        same_title = [song for song in versions if title in self._titles(song)]
        if len(same_title) == 1:
            return Match(MATCHED, same_title[0], reason=tr('match.ccli'))
        if len(versions) == 1:
            return Match(MATCHED, versions[0], reason=tr('match.ccli_other_title'))
        return Match(CHOOSE, candidates=same_title or versions, reason=tr('match.ccli_versions'))

    def _from_title(self, title, number):
        songs = self._by_title.get(title, []) if title else []
        if not songs:
            close = difflib.get_close_matches(title, self._by_title, n=3, cutoff=0.85) if title else []
            if not close and len(title) >= 8:  # 'Silent Night' for 'Silent Night Holy Night'
                close = [key for key in self._by_title if key.startswith(title + ' ')][:5]
            similar = {song.id: song for key in close for song in self._by_title[key]}
            if similar:
                return Match(CHOOSE, candidates=_versions(similar.values()), reason=tr('match.similar'))
            return Match(MISSING, reason=tr('match.missing'))
        versions = _versions(songs)
        if len(versions) > 1:
            return Match(CHOOSE, candidates=versions, reason=tr('match.title_versions'))
        # Every copy counts here, not just the one that was kept, because only one of them may carry the number.
        if number and any(clean_ccli(song.ccli) for song in songs):
            return Match(CHOOSE, candidates=versions, reason=tr('match.title_other_ccli'))
        return Match(MATCHED, versions[0], reason=tr('match.title'))
