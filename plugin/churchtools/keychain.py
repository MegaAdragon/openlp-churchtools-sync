# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Keeps the login token in the macOS keychain. OpenLP's own settings are a plain text file that ends up in backups.
"""
import re
import subprocess
import sys

SERVICE = 'OpenLP ChurchTools'
AVAILABLE = sys.platform == 'darwin'


def _security(*arguments, commands=None):
    command = ['/usr/bin/security', *arguments]
    try:
        return subprocess.run(command, input=commands, capture_output=True, encoding='utf-8', timeout=60)
    except subprocess.TimeoutExpired:  # nobody answered the question of macOS
        return subprocess.CompletedProcess(command, 1, '', '')


def save_token(host, token, keychain=''):
    """:return: whether it was saved"""
    is_plain = re.fullmatch(r'[\w.~+/=-]+', token, re.ASCII) and re.fullmatch(r'[\w.:-]+', host, re.ASCII)
    if not AVAILABLE or not is_plain:
        return False
    # Through standard input, because other programs can see the arguments of a running one.
    command = 'add-generic-password -U -a "{}" -s "{}" -w "{}" {}\n'.format(
        host, SERVICE, token, '"{}"'.format(keychain) if keychain else '')
    _security('-i', commands=command)
    return load_token(host, keychain) == token


def load_token(host, keychain=''):
    if not AVAILABLE or not host:
        return ''
    found = _security('find-generic-password', '-a', host, '-s', SERVICE, '-w', *([keychain] if keychain else []))
    return found.stdout.strip() if found.returncode == 0 else ''
