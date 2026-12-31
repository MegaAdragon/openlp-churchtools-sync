# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs work in the background, so that OpenLP stays usable meanwhile."""
import itertools
import logging

from PyQt5 import QtCore

from openlp.core.threading import ThreadWorker, run_thread

from .client import ChurchToolsError
from .i18n import tr

log = logging.getLogger(__name__)
_numbers = itertools.count(1)


class Job(ThreadWorker):
    """Runs one function."""
    finished = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, function):
        super().__init__()
        self.function = function

    def start(self):
        try:
            self.finished.emit(self.function())
        except ChurchToolsError as error:
            self.failed.emit(str(error))
        except Exception:
            log.exception('The ChurchTools import failed')
            self.failed.emit(tr('error.unexpected'))
        self.quit.emit()


def run_job(job):
    # Each needs its own name, because OpenLP forgets the last one only a moment after it is done.
    run_thread(job, 'churchtools_{}'.format(next(_numbers)))
