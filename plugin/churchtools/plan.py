"""Decides what the import window offers for each agenda item, and where presentations go."""
import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import Optional

from .agenda import HEADER, SONG, TEXT, AgendaItem, AttachedFile
from .matching import CHOOSE, MATCHED, Match

PRESENTATION = 'presentation'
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
    shows_title: bool = False  # for text items, which are otherwise an empty slide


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
                if item.kind != SONG and re.search(pattern.format(re.escape(word)), item.title.casefold()):
                    return position
    return None


def make_plan(items, files, pool, marker, choices):
    """
    :param choices: the versions the operator picked in earlier imports, as {ChurchTools song id: OpenLP song id}
    :return: the rows, and whether the marker was found
    """
    rows = []
    for item in items:
        if item.kind == SONG:
            match = pool.find(item.title, item.ccli)
            if match.status == CHOOSE:
                known = [song for song in match.candidates if song.id == choices.get(item.song_id)]
                if known:
                    match = Match(MATCHED, known[0], match.candidates, 'Same choice as last time')
            rows.append(Row(SONG, item.title, match.status in (MATCHED, CHOOSE), item, match))
        else:
            rows.append(Row(HEADER if item.kind == HEADER else TEXT, item.title, bool(item.title), item))
    # An attached PDF is often a song sheet or a rota, so only PowerPoint files are ticked from the start.
    presentations = [Row(PRESENTATION, file.name, file_type(file) in POWERPOINT_TYPES, file=file)
                     for file in files if file_type(file) in PRESENTATION_TYPES]
    position = find_marker(items, marker)
    after = len(rows) if position is None else position + 1
    rows[after:after] = presentations
    return rows, position is not None
