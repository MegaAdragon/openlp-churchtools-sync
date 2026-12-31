# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""Decides what the import window offers for each agenda item, and where presentations go."""
import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Optional

from .agenda import HEADER, SONG, TEXT, AgendaItem, AttachedFile
from .i18n import tr
from .matching import CHOOSE, MATCHED, MISSING, Match

PRESENTATION, RECURRING = 'presentation', 'recurring'
PARTS = BEGINNING, END = 'beginning', 'end'
POWERPOINT_TYPES = ('.pptx', '.ppt', '.ppsx', '.pps')
PRESENTATION_TYPES = POWERPOINT_TYPES + ('.pdf',)


@dataclass
class Row:
    kind: str
    title: str
    ticked: bool = False
    item: Optional[AgendaItem] = None
    match: Optional[Match] = None
    file: Optional[AttachedFile] = None
    element: Any = None  # of a recurring part
    note: str = ''
    shows_title: bool = False  # for text items, which are otherwise an empty slide

    @property
    def song_status(self):
        """MATCHED, CHOOSE or MISSING, or '' if the agenda does not name a song here."""
        return self.match.status if self.match else ''


def song_name(title):
    """The song that a title such as 'Lied - Alpha' or 'Song 2: Alpha' names, or ''."""
    found = re.match(r'(?:lied|song)\s*\d*\s*(?:[-–—]\s|:)\s*(.+)', title.strip(), re.IGNORECASE)
    return found.group(1).strip() if found else ''


def file_type(file):
    return PurePath(file.name).suffix.lower()


def find_marker(items, marker):
    """
    The position of the agenda item where presentations belong, or None.

    :param marker: a word such as 'Predigt', or several separated by commas
    """
    words = [word.strip().casefold() for word in marker.split(',') if word.strip()]
    # 'Predigt' should win over 'Predigttext', and a song such as 'Predigtlied' is never meant.
    for pattern in (r'\b{}\b', r'{}'):
        for word in words:
            for position, item in enumerate(items):
                if item.kind in (HEADER, TEXT) and re.search(pattern.format(re.escape(word)), item.title.casefold()):
                    return position
    return None


def make_plan(items, files, pool, marker, choices):
    """
    :param choices: the versions the operator picked in earlier imports, as {ChurchTools song id: OpenLP song id}
    :return: the rows, and whether the marker was found
    """
    rows = []
    for item in items:
        name = song_name(item.title)
        if not item.song_id and (name or item.kind == SONG):
            # Without a linked song there is no CCLI number, so only the title can tell.
            match = pool.find(name or item.title)
            if match.status == MISSING:
                rows.append(Row(HEADER if item.kind == HEADER else TEXT, item.title, bool(item.title), item, match,
                                note=tr('match.not_linked_missing')))
            else:
                reason = '{}. {}'.format(match.reason, tr('match.not_linked'))
                match = Match(match.status, match.song, match.candidates, reason)
                rows.append(Row(SONG, item.title, True, item, match))
        elif item.kind == SONG:
            match = pool.find(item.title, item.ccli)
            if match.status == CHOOSE:
                known = [song for song in match.candidates if song.id == choices.get(item.song_id)]
                if known:
                    match = Match(MATCHED, known[0], match.candidates, tr('match.last_time'))
            rows.append(Row(SONG, item.title, match.status in (MATCHED, CHOOSE), item, match))
        else:
            rows.append(Row(HEADER if item.kind == HEADER else TEXT, item.title, bool(item.title), item))
    # An attached PDF is often a song sheet or a rota, so only PowerPoint files are ticked from the start.
    presentations = [Row(PRESENTATION, file.name, file_type(file) in POWERPOINT_TYPES, file=file)
                     for file in files if file_type(file) in PRESENTATION_TYPES]
    return place_presentations(rows + presentations, marker)


def place_presentations(rows, marker):
    """
    Move the presentations behind the marker, or behind the agenda if there is none. Everything else stays in order.

    :return: the rows, and whether the marker was found
    """
    presentations = [row for row in rows if row.kind == PRESENTATION]
    rows = [row for row in rows if row.kind != PRESENTATION]
    position = find_marker(rows, marker)
    if position is not None:
        after = position + 1
    else:
        after = len(rows)
        while after and rows[after - 1].kind == RECURRING:
            after -= 1
    return rows[:after] + presentations + rows[after:], position is not None


def add_recurring(rows, parts):
    """
    Put the recurring parts around the agenda.

    :param parts: the elements the operator picked, as {part: elements}
    """
    around = {part: [Row(RECURRING, element.title, True, element=element) for element in parts[part]] for part in PARTS}
    return around[BEGINNING] + rows + around[END]
