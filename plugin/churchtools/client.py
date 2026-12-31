# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads events, agendas and attached files from ChurchTools. Only ever sends GET requests."""
import http.client
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request

from .i18n import tr

LOCAL_HOSTS = ('localhost', '127.0.0.1')
MAX_REDIRECTS = 5
MAX_FILE_SIZE = 500 * 1024 * 1024


class ChurchToolsError(Exception):
    """A problem worth showing to the operator. The text never contains the token."""


class NotFound(ChurchToolsError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following a redirect by itself would send the token to whatever address it names."""
    def redirect_request(self, *args, **kwargs):
        return None


def _ssl_context():
    try:
        import certifi  # comes with OpenLP, whose own Python may not find the system's certificates
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def base_url(address):
    """Turn what someone types, such as 'example.church.tools', into 'https://example.church.tools'."""
    address = address.strip()
    if '://' not in address:
        address = 'https://' + address
    try:
        parts = urllib.parse.urlsplit(address)
        host, port = parts.hostname, parts.port
    except ValueError:
        host = None
    if not host or parts.username or any(c.isspace() for c in host):
        raise ChurchToolsError(tr('error.address'))
    if parts.scheme != 'https' and not (parts.scheme == 'http' and host in LOCAL_HOSTS):
        raise ChurchToolsError(tr('error.https'))
    return '{}://{}{}'.format(parts.scheme, host, ':{}'.format(port) if port else '')


def _origin(url):
    parts = urllib.parse.urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or {'https': 443, 'http': 80}.get(parts.scheme)


class ChurchTools:
    def __init__(self, address, token, timeout=15):
        self.base = base_url(address)
        self._token = token.strip()
        if not self._token or not self._token.isascii() or not self._token.isprintable():
            raise ChurchToolsError(tr('error.token_format'))
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=_ssl_context()))

    def _open(self, url, accept):
        headers = {'Accept': accept}
        if _origin(url) == _origin(self.base):
            headers['Authorization'] = 'Login ' + self._token
        return self._opener.open(urllib.request.Request(url, headers=headers), timeout=self.timeout)

    @staticmethod
    def _explain(error):
        if not isinstance(error, urllib.error.HTTPError):
            return ChurchToolsError(tr('error.unreachable', reason=getattr(error, 'reason', error)))
        error.close()
        if error.code == 401:
            return ChurchToolsError(tr('error.401'))
        if error.code == 403:
            return ChurchToolsError(tr('error.403'))
        if error.code == 404:
            return NotFound(tr('error.404'))
        if 300 <= error.code < 400:
            return ChurchToolsError(tr('error.redirect'))
        return ChurchToolsError(tr('error.code', code=error.code))

    def get(self, path, **query):
        url = self.base + '/api' + path
        if query:
            url += '?' + urllib.parse.urlencode(query)
        try:
            with self._open(url, 'application/json') as response:
                body = json.loads(response.read().decode('utf-8'))
        except (OSError, http.client.HTTPException) as error:
            raise self._explain(error) from None
        except ValueError:
            raise ChurchToolsError(tr('error.not_churchtools')) from None
        if not isinstance(body, dict) or 'data' not in body:
            raise ChurchToolsError(tr('error.answer'))
        return body['data']

    def events(self, start, limit=20, past=False):
        """The next events from the given date on, earliest first, or those before it, latest first."""
        direction = 'backward' if past else 'forward'
        return self.get('/events', **{'from': start.isoformat(), 'direction': direction, 'limit': limit})

    def agenda(self, event_id):
        try:
            return self.get('/events/{:d}/agenda'.format(event_id))
        except NotFound:
            raise NotFound(tr('error.no_agenda')) from None

    def agenda_songs(self, event_id):
        return self.get('/events/{:d}/agenda/songs'.format(event_id))

    def event(self, event_id):
        """One event with its attached files."""
        return self.get('/events/{:d}'.format(event_id))

    def download(self, url, target):
        """
        Save an attached file. ChurchTools may keep files on another server and redirect there, so this follows
        redirects, but only ChurchTools itself gets the token.
        """
        for _ in range(MAX_REDIRECTS):
            try:
                scheme, host, _port = _origin(url)
            except ValueError:
                raise ChurchToolsError(tr('error.file_address')) from None
            if scheme != 'https' and not (scheme == 'http' and host in LOCAL_HOSTS):
                raise ChurchToolsError(tr('error.file_address'))
            try:
                with self._open(url, '*/*') as response, open(target, 'wb') as file:
                    size = 0
                    for block in iter(lambda: response.read(1 << 16), b''):
                        size += len(block)
                        if size > MAX_FILE_SIZE:
                            raise ChurchToolsError(tr('error.file_size'))
                        file.write(block)
                    # Python does not mind when the connection ends early.
                    if response.length:
                        raise ChurchToolsError(tr('error.file_cut_off'))
                    return
            except urllib.error.HTTPError as error:
                location = error.headers.get('Location')
                if not (300 <= error.code < 400 and location):
                    raise self._explain(error) from None
                error.close()
                url = urllib.parse.urljoin(url, location)
            except (OSError, http.client.HTTPException) as error:
                raise self._explain(error) from None
        raise ChurchToolsError(tr('error.file_nowhere'))
