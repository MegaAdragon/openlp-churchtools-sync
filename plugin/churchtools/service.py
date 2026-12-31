# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""Adds songs, text slides and presentations to OpenLP's current service."""
from types import SimpleNamespace

from PyQt5 import QtCore, QtWidgets

from openlp.core.common.enum import PluginStatus
from openlp.core.common.registry import Registry
from openlp.core.lib import ServiceItemContext
from openlp.core.lib.serviceitem import ItemCapabilities, ServiceItem

from .matching import Song


def _plugin(name):
    plugin = Registry().get('plugin_manager').get_plugin_by_name(name)
    return plugin if plugin and plugin.status == PluginStatus.Active and plugin.media_item else None


def read_songs():
    """All songs in OpenLP's library, or None if its song plugin is off."""
    from openlp.plugins.songs.lib.db import Song as OpenLPSong
    plugin = _plugin('songs')
    if not plugin:
        return None
    # Temporary songs only belong to a service file that was opened once.
    return [Song(song.id, song.title or '', song.lyrics or '', song.alternate_title or '', song.ccli_number or '',
                 song.verse_order or '', str(song.last_modified or ''))
            for song in plugin.manager.get_all_objects(OpenLPSong) if not song.temporary]


def _add(media_item, item):
    """OpenLP's own 'add to service' does not say whether it worked, so do its two steps here."""
    service_item = media_item.build_service_item(item, remote=True, context=ServiceItemContext.Service)
    if not service_item:
        return False
    service_item.from_plugin = False
    Registry().get('service_manager').add_service_item(service_item)
    return True


def add_song(song_id):
    from openlp.plugins.songs.lib.db import Song as OpenLPSong
    plugin = _plugin('songs')
    if not plugin or not plugin.manager.get_object(OpenLPSong, song_id):
        return False
    return _add(plugin.media_item, plugin.media_item.create_item_from_id(song_id))


def add_placeholder(title):
    """An empty slide that only shows its title to the operator. It leaves no trace in the library of custom slides."""
    plugin = _plugin('custom')
    if not plugin:
        return False
    service_item = ServiceItem(plugin)
    service_item.add_icon()
    service_item.title = title
    for capability in (ItemCapabilities.CanPreview, ItemCapabilities.CanLoop, ItemCapabilities.CanEditTitle):
        service_item.add_capability(capability)
    service_item.add_from_text(' ')
    # OpenLP would show the title of a custom slide in its footer.
    service_item.raw_footer = ['']
    service_item.from_plugin = False
    Registry().get('service_manager').add_service_item(service_item)
    return True


def add_text(title):
    """Text needs a custom slide in OpenLP's library. Use the same one again every week."""
    from openlp.plugins.custom.lib.customxmlhandler import CustomXML
    from openlp.plugins.custom.lib.db import CustomSlide
    plugin = _plugin('custom')
    if not plugin:
        return False
    xml = CustomXML()
    xml.add_verse_to_lyrics('custom', '1', title)
    text = str(xml.extract_xml(), 'utf-8')
    # Another slide can have the same title and say something else.
    slide = next((slide for slide in plugin.db_manager.get_all_objects(CustomSlide, CustomSlide.title == title)
                  if slide.text == text), None)
    if slide is None:
        slide = CustomSlide(title=title, text=text, credits='', theme_name='')
        if not plugin.db_manager.save_object(slide):
            return False
        Registry().execute('custom_changed', slide.id)
    return _add(plugin.media_item, plugin.media_item.create_item_from_id(slide.id))


def can_show_pdf():
    plugin = _plugin('presentations')
    return bool(plugin and 'Pdf' in plugin.controllers and plugin.controllers['Pdf'].enabled())


def add_presentation(path):
    if not can_show_pdf():
        return False
    media_item = _plugin('presentations').media_item
    item = QtWidgets.QTreeWidgetItem([path.name])
    item.setData(0, QtCore.Qt.UserRole, SimpleNamespace(file_path=str(path)))
    # The operator may have picked a program such as PowerPoint for all presentations. That one cannot show a PDF.
    chooser = media_item.display_type_combo_box
    before = chooser.currentIndex()
    chooser.setCurrentIndex(max(0, chooser.findText('Pdf')))
    try:
        return _add(media_item, item)
    finally:
        chooser.setCurrentIndex(before)
