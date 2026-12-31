# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""
The parts that every service has, such as a countdown and welcome slides: which ones, their files, and adding them.

They are kept in a folder of their own in OpenLP's data folder, in the form OpenLP uses for its service files. So they
survive when the original slide or file is gone, and they move along with the data folder.
"""
import json
import logging
import shutil
from copy import deepcopy
from dataclasses import dataclass
from types import SimpleNamespace
from typing import List

from openlp.core.common.applocation import AppLocation
from openlp.core.common.json import OpenLPJSONDecoder, OpenLPJSONEncoder
from openlp.core.common.registry import Registry
from openlp.core.lib.serviceitem import ItemCapabilities, ServiceItem

from .client import ChurchToolsError
from .i18n import tr
from .plan import PARTS

log = logging.getLogger(__name__)

SERVICE_FILE_VERSION = 3


@dataclass
class Element:
    title: str
    plugin: str
    data: dict  # as OpenLP saves a service item
    files: List[str]  # relative to the folder


def _folder():
    folder = AppLocation.get_section_data_path('churchtools') / 'recurring'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _copy(source, target):
    """The names contain a hash of the content, so a file that is already there is the same one."""
    if target.exists() and target.stat().st_size == source.stat().st_size:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + '.part')
    shutil.copyfile(source, partial)
    partial.replace(target)


def load():
    """:return: the chosen elements, as {part: [Element]}"""
    path = _folder() / 'elements.json'
    saved = {}
    if path.is_file():
        try:
            saved = json.loads(path.read_text(encoding='utf-8'), cls=OpenLPJSONDecoder)
        except (OSError, ValueError):
            log.exception('The recurring parts cannot be read')
    return {part: [Element(**element) for element in saved.get(part, [])] for part in PARTS}


def save(parts):
    folder = _folder()
    text = json.dumps({part: [vars(element) for element in parts[part]] for part in PARTS}, cls=OpenLPJSONEncoder)
    partial = folder / 'elements.json.part'
    partial.write_text(text, encoding='utf-8')
    partial.replace(folder / 'elements.json')
    needed = {folder / name for part in PARTS for element in parts[part] for name in element.files}
    for path in list(folder.rglob('*')):
        if path.is_file() and path not in needed and path.name != 'elements.json':
            path.unlink()


def current_service():
    return [entry['service_item'] for entry in Registry().get('service_manager').service_items]


def capture(item):
    """Copy an item of the current service, with its files."""
    manager = Registry().get('service_manager')
    # OpenLP only offers this for the whole service. The method uses nothing but the list of items.
    files, missing = type(manager).get_write_file_list(SimpleNamespace(service_items=[{'service_item': item}]))
    if missing:
        raise ChurchToolsError(tr('error.file_missing', files=', '.join(missing)))
    folder = _folder()
    for source, name in files:
        _copy(source, folder / name)
    # Through JSON, so that a new element is exactly what a saved one will be.
    data = json.loads(json.dumps(item.get_service_repr(False), cls=OpenLPJSONEncoder), cls=OpenLPJSONDecoder)
    return Element(item.get_display_title() or plugin_title(item.name), item.name, data,
                   [str(name) for _, name in files])


def plugin_title(name):
    from openlp.core.lib.plugin import StringContent
    plugin = Registry().get('plugin_manager').get_plugin_by_name(name)
    return plugin.get_string(StringContent.VisibleName)['title'] if plugin else name


def add_to_service(element):
    """Do what OpenLP does with each item when it opens a service file."""
    manager = Registry().get('service_manager')
    try:
        for name in element.files:
            _copy(_folder() / name, manager.service_path / name)
        item = ServiceItem()
        item.set_from_service({'serviceitem': deepcopy(element.data)}, manager.service_path, SERVICE_FILE_VERSION)
    except OSError:
        log.exception('A recurring part cannot be added')
        return False
    item.validate_item(manager.suffixes)
    if not item.is_valid:
        return False
    if item.is_capable(ItemCapabilities.OnLoadUpdate):
        item = Registry().get(item.name).service_load(item) or item
    manager.add_service_item(item)
    return True
