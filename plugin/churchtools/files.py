"""Downloads attached presentations and turns PowerPoint files into PDFs, which OpenLP can show on any computer."""
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .client import ChurchToolsError
from .plan import POWERPOINT_TYPES, file_type

CONVERSION_TIMEOUT = 180
FIRST_BYTES = {'.pdf': (b'%PDF',), '.pptx': (b'PK',), '.ppsx': (b'PK',),
               '.ppt': (b'\xd0\xcf\x11\xe0',), '.pps': (b'\xd0\xcf\x11\xe0',)}

# PowerPoint runs in a sandbox. It may write to a file that is handed to it, but not create one in a folder of ours.
# The presentation is found by its unique name, so that nothing else the operator has open is touched.
CONVERT_SCRIPT = '''
on run {sourcePath, sourceName, targetPath}
    tell application "Microsoft PowerPoint"
        launch
        open (POSIX file sourcePath)
        set theDeck to missing value
        repeat 300 times
            try
                set theDeck to first presentation whose name is sourceName
                exit repeat
            end try
            delay 0.2
        end repeat
        if theDeck is missing value then error "The presentation did not open."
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


def safe_name(name):
    """File names come from ChurchTools, so keep them from leaving the folder."""
    stem = re.sub(r'[^\w .,()&+-]', '_', Path(name.replace('\\', '/')).stem).strip(' .')
    return stem[:100] or 'Presentation'


def prepare_presentation(client, file, folder):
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
        client.download(file.url, download)
        with download.open('rb') as start:
            # Without the right to see a file, ChurchTools sends a web page instead of an error.
            if not start.read(8).startswith(FIRST_BYTES[kind]):
                raise ChurchToolsError('ChurchTools did not send a {} file. Check that the account may see '
                                       'the files of this event.'.format(kind))
        if kind in POWERPOINT_TYPES:
            powerpoint_to_pdf(download, converted)
        converted.replace(result)
    finally:
        for leftover in {download, converted}:
            if leftover.exists():
                leftover.unlink()
    return result


def powerpoint_to_pdf(source, target):
    if sys.platform != 'darwin':
        raise ChurchToolsError('PowerPoint files can only be converted on a Mac. Attach a PDF instead.')
    target.touch()
    try:
        done = subprocess.run(['/usr/bin/osascript', '-', str(source), source.name, str(target)],
                              input=CONVERT_SCRIPT, capture_output=True, encoding='utf-8', timeout=CONVERSION_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise ChurchToolsError('PowerPoint took too long. Check whether it is showing a question.') from None
    if done.returncode:
        if '-1743' in done.stderr:
            raise ChurchToolsError('macOS blocks access to PowerPoint. Allow it in System Settings > '
                                   'Privacy & Security > Automation.')
        if '-1712' in done.stderr:
            raise ChurchToolsError('PowerPoint did not answer. Check whether it is showing a question.')
        raise ChurchToolsError('PowerPoint could not convert the file: {}'.format(done.stderr.strip()[-200:]))
    if not _is_complete(target):
        raise ChurchToolsError('PowerPoint did not create a PDF.')


def _is_complete(path, tries=50):
    """PowerPoint can still be writing when it reports that it is done."""
    for _ in range(tries):
        if b'%%EOF' in path.read_bytes()[-1024:]:
            return True
        time.sleep(0.2)
    return False
