# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""
OpenLP add-on: imports the agenda of a ChurchTools event into the current service.

OpenLP loads this from <data folder>/contrib/plugins/churchtools/ and shows it as Tools > Import from ChurchTools.
"""
from openlp.core.common.enum import PluginStatus
from openlp.core.common.i18n import LanguageManager
from openlp.core.common.registry import Registry
from openlp.core.common.settings import Settings
from openlp.core.lib.plugin import Plugin, StringContent
from openlp.core.lib.ui import create_action
from openlp.core.state import State
from openlp.core.ui.icons import UiIcons

from .i18n import set_language, tr
from .importdialog import ImportDialog

Settings.extend_default_settings({
    'churchtools/status': PluginStatus.Active,
    'churchtools/address': '',
    'churchtools/marker': 'Predigt, Sermon',
    'churchtools/choices': '{}'})


class ChurchToolsPlugin(Plugin):
    def __init__(self):
        super().__init__('churchtools', version='0.1')
        # Only here, because OpenLP itself also needs a restart to change its language.
        set_language(LanguageManager.get_language())
        self.weight = -11
        self.icon = UiIcons().download
        self.icon_path = self.icon
        self.dialog = None
        # OpenLP derives this name from the class name.
        State().add_service('church_tools', self.weight, is_plugin=True)
        State().update_pre_conditions('church_tools', self.check_pre_conditions())

    def add_tools_menu_item(self, tools_menu):
        self.import_action = create_action(tools_menu, 'churchToolsImport', text=tr('menu.import'),
                                           visible=self.is_active(), triggers=self.on_import_triggered,
                                           statustip=tr('menu.hint'))
        tools_menu.addAction(self.import_action)

    def initialise(self):
        super().initialise()
        self.import_action.setVisible(True)

    def finalise(self):
        self.import_action.setVisible(False)
        super().finalise()

    def on_import_triggered(self):
        if self.dialog is None:
            self.dialog = ImportDialog(Registry().get('main_window'))
        self.dialog.open_fresh()

    def set_plugin_text_strings(self):
        self.text_strings[StringContent.Name] = {'singular': 'ChurchTools', 'plural': 'ChurchTools'}
        self.text_strings[StringContent.VisibleName] = {'title': 'ChurchTools'}

    @staticmethod
    def about():
        return tr('about')
