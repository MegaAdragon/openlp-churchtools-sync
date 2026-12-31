# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turns ChurchTools' answers into a plain list of what happens in the service."""
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

HEADER, TEXT, SONG = 'header', 'text', 'song'


@dataclass(frozen=True)
class Event:
    id: int
    name: str
    start: Optional[datetime]


@dataclass(frozen=True)
class AgendaItem:
    kind: str
    title: str
    note: str = ''
    ccli: str = ''
    arrangement: str = ''
    song_id: int = 0


@dataclass(frozen=True)
class AttachedFile:
    id: str
    name: str
    url: str


def read_event(data):
    start = data.get('startDate')
    # The operator thinks in local time, ChurchTools sends UTC.
    start = datetime.fromisoformat(start.replace('Z', '+00:00')).astimezone() if start else None
    return Event(data['id'], data.get('name') or '', start)


def _is_hidden(item, event_id):
    """One agenda can serve several events, and an item can be hidden for some of them."""
    times = item.get('startTimes')
    return isinstance(times, dict) and str(event_id) in times and times[str(event_id)] is None


def read_agenda(event_id, agenda, songs):
    """
    :param agenda: the answer of /events/{id}/agenda
    :param songs: the answer of /events/{id}/agenda/songs, the only one with CCLI numbers
    """
    ccli = {song['id']: str(song.get('ccli') or '') for song in songs}
    items = []
    for item in agenda.get('items') or []:
        if _is_hidden(item, event_id):
            continue
        title, note = (item.get('title') or '').strip(), (item.get('note') or '').strip()
        song = item.get('song')
        if item.get('type') == SONG and not song:  # nobody has picked the song's arrangement in ChurchTools
            items.append(AgendaItem(SONG, title, note))
        elif item.get('type') == SONG:
            items.append(AgendaItem(SONG, (song.get('title') or title).strip(), note, ccli.get(song.get('songId'), ''),
                                    song.get('arrangement') or '', song.get('songId') or 0))
        else:
            items.append(AgendaItem(HEADER if item.get('type') == HEADER else TEXT, title, note))
    return items


def read_files(event):
    """Files only: an event can also have links attached, which lead anywhere."""
    return [AttachedFile(str(file['domainIdentifier']), file.get('title') or '', file['frontendUrl'])
            for file in event.get('eventFiles') or []
            if file.get('domainType') == 'file' and file.get('frontendUrl')]


def load_agenda(client, event_id):
    agenda = client.agenda(event_id)
    has_songs = any(item.get('type') == SONG for item in agenda.get('items') or [])
    return read_agenda(event_id, agenda, client.agenda_songs(event_id) if has_songs else [])
