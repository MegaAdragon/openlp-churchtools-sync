# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""Downloads attached presentations and turns PowerPoint files into PDFs, which OpenLP can show on any computer."""
import logging
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .client import ChurchToolsError
from .i18n import tr
from .plan import POWERPOINT_TYPES, file_type

log = logging.getLogger(__name__)

CONVERSION_TIMEOUT = 120
WORKING, DONE, FAILED = 'working', 'done', 'failed'
FIRST_BYTES = {'.pdf': (b'%PDF',), '.pptx': (b'PK',), '.ppsx': (b'PK',),
               '.ppt': (b'\xd0\xcf\x11\xe0',), '.pps': (b'\xd0\xcf\x11\xe0',)}

# PowerPoint runs in a sandbox. It may write to a file that is handed to it, but not create one in a folder of ours.
# The presentation is found by its unique name, so that nothing else the operator has open is touched.
CONVERT_SCRIPT = '''
on run {sourcePath, sourceName, targetPath}
    tell application "Microsoft PowerPoint"
        launch
        -- Opening a file needs no permission, but everything after it does. So ask for something harmless first.
        count presentations
        open (POSIX file sourcePath)
        set theDeck to missing value
        repeat 300 times
            try
                set theDeck to first presentation whose name is sourceName
                exit repeat
            on error message number code
                -- No permission, no answer, or PowerPoint was closed: trying again would not help.
                if code is in {-1743, -1712, -600, -609} then error message number code
            end try
            delay 0.2
        end repeat
        if theDeck is missing value then error number 9001
        try
            save theDeck in (POSIX file targetPath) as save as PDF
        on error message
            close theDeck saving no
            error message
        end try
        close theDeck saving no
    end tell
end run
'''


class NoAnswer(ChurchToolsError):
    """PowerPoint cannot be used at all right now, so other files would fail the same way."""


def safe_name(name):
    """File names come from ChurchTools, so keep them from leaving the folder."""
    stem = re.sub(r'[^\w .,()&+-]', '_', Path(name.replace('\\', '/')).stem).strip(' .')
    return stem[:100] or tr('kind.presentation')


def prepare_all(client, files, folder, report, is_cancelled):
    """
    Prepare the files one after the other. A problem with one does not keep the others from being prepared.

    :param report: is called with a file, WORKING, DONE or FAILED, and a text for the operator
    :param is_cancelled: tells whether the operator has given up waiting
    :return: the paths of the PDFs, as {file id: path}
    """
    ready, no_answer = {}, None
    for file in files:
        if is_cancelled():
            break
        try:
            if no_answer and file_type(file) in POWERPOINT_TYPES:
                raise no_answer
            ready[file.id] = prepare_presentation(client, file, folder, lambda text: report(file, WORKING, text),
                                                  is_cancelled)
            report(file, DONE, tr('presentations.done'))
        except ChurchToolsError as error:
            log.warning('A presentation cannot be prepared: %s', error)
            no_answer = error if isinstance(error, NoAnswer) else no_answer
            report(file, FAILED, str(error))
        except Exception:
            log.exception('A presentation cannot be prepared')
            report(file, FAILED, tr('error.unexpected'))
    return ready


def prepare_presentation(client, file, folder, say=lambda text: None, is_cancelled=lambda: False):
    """
    Download a file, and convert it if it is not a PDF yet.

    :return: the path of the PDF
    """
    folder = Path(folder) / re.sub(r'\W', '_', file.id)
    folder.mkdir(parents=True, exist_ok=True)
    kind = file_type(file)
    download = folder / 'ct-{}{}'.format(uuid.uuid4().hex, kind)
    converted = download.with_suffix('.pdf')
    result = folder / (safe_name(file.name) + '.pdf')
    try:
        say(tr('presentations.downloading'))
        client.download(file.url, download)
        with download.open('rb') as start:
            # Without the right to see a file, ChurchTools sends a web page instead of an error.
            if not start.read(8).startswith(FIRST_BYTES[kind]):
                raise ChurchToolsError(tr('error.wrong_file', kind=kind))
        if kind in POWERPOINT_TYPES:
            say(tr('presentations.converting', seconds=CONVERSION_TIMEOUT))
            powerpoint_to_pdf(download, converted, is_cancelled)
        converted.replace(result)
    finally:
        for leftover in {download, converted}:
            if leftover.exists():
                leftover.unlink()
    return result


def powerpoint_to_pdf(source, target, is_cancelled=lambda: False):
    if sys.platform != 'darwin':
        raise ChurchToolsError(tr('error.only_mac'))
    target.touch()
    code, errors = _run_script([str(source), source.name, str(target)], is_cancelled)
    if code:
        if '-1743' in errors:
            raise NoAnswer(tr('error.blocked'))
        if '-1712' in errors:
            raise NoAnswer(tr('error.no_answer'))
        if '-600' in errors or '-609' in errors:
            raise NoAnswer(tr('error.closed'))
        if '(9001)' in errors:
            raise ChurchToolsError(tr('error.not_opened'))
        raise ChurchToolsError(tr('error.convert', reason=errors.strip()[-200:]))
    if not _is_complete(target):
        raise ChurchToolsError(tr('error.no_pdf'))


def _run_script(arguments, is_cancelled):
    """Run the script until it ends, takes too long or is cancelled. Returns its exit code and its error output."""
    end = time.monotonic() + CONVERSION_TIMEOUT
    with subprocess.Popen(['/usr/bin/osascript', '-'] + arguments, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, encoding='utf-8') as process:
        script = CONVERT_SCRIPT
        while True:
            try:
                errors = process.communicate(script, timeout=0.2)[1]
                return process.returncode, errors
            except subprocess.TimeoutExpired:
                script = None  # it was handed over already
            if is_cancelled() or time.monotonic() > end:
                process.kill()
                raise NoAnswer(tr('error.slow'))


def _is_complete(path, tries=50):
    """PowerPoint can still be writing when it reports that it is done."""
    for _ in range(tries):
        if b'%%EOF' in path.read_bytes()[-1024:]:
            return True
        time.sleep(0.2)
    return False
