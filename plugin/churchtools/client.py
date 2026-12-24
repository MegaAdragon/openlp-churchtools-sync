"""Reads events and agendas from ChurchTools. Only ever sends GET requests."""
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request

LOCAL_HOSTS = ('localhost', '127.0.0.1')


class ChurchToolsError(Exception):
    """A problem worth showing to the operator. The text never contains the token."""


class NotFound(ChurchToolsError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following a redirect would send the token to whatever address it names."""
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
        raise ChurchToolsError('That is not a valid ChurchTools address.')
    if parts.scheme != 'https' and not (parts.scheme == 'http' and host in LOCAL_HOSTS):
        raise ChurchToolsError('The ChurchTools address has to start with https://.')
    return '{}://{}{}'.format(parts.scheme, host, ':{}'.format(port) if port else '')


class ChurchTools:
    def __init__(self, address, token, timeout=15):
        self.base = base_url(address)
        self._token = token.strip()
        if not self._token or not self._token.isascii() or not self._token.isprintable():
            raise ChurchToolsError('The login token is missing or contains invalid characters.')
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=_ssl_context()))

    def get(self, path, **query):
        url = self.base + '/api' + path
        if query:
            url += '?' + urllib.parse.urlencode(query)
        request = urllib.request.Request(url, headers={'Accept': 'application/json',
                                                       'Authorization': 'Login ' + self._token})
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 401:
                raise ChurchToolsError('ChurchTools did not accept the login token.') from None
            if error.code == 403:
                raise ChurchToolsError('This ChurchTools account is not allowed to see that.') from None
            if error.code == 404:
                raise NotFound('ChurchTools has no such entry.') from None
            if 300 <= error.code < 400:
                raise ChurchToolsError('ChurchTools redirected to another address. Check the address.') from None
            raise ChurchToolsError('ChurchTools answered with error {}.'.format(error.code)) from None
        except OSError as error:
            raise ChurchToolsError('Could not reach ChurchTools: {}'.format(getattr(error, 'reason', error))) from None
        except ValueError:
            raise ChurchToolsError('The answer did not come from ChurchTools. Check the address.') from None
        if not isinstance(body, dict) or 'data' not in body:
            raise ChurchToolsError('ChurchTools sent an unexpected answer.')
        return body['data']

    def events(self, start, limit=20):
        """The next events from the given date on, earliest first."""
        return self.get('/events', **{'from': start.isoformat(), 'direction': 'forward', 'limit': limit})

    def agenda(self, event_id):
        try:
            return self.get('/events/{:d}/agenda'.format(event_id))
        except NotFound:
            raise NotFound('This event has no agenda in ChurchTools yet.') from None

    def agenda_songs(self, event_id):
        return self.get('/events/{:d}/agenda/songs'.format(event_id))
