# SPDX-FileCopyrightText: 2026 Dominik Zipperle
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import sys
import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
from churchtools.agenda import HEADER, SONG, TEXT, AttachedFile, load_agenda, read_event, read_files  # noqa: E402
from churchtools.client import ChurchTools, ChurchToolsError, NotFound, base_url  # noqa: E402

# Made up, in the shape that ChurchTools' API description gives.
AGENDA = {'items': [
    {'type': 'header', 'title': 'Start'},
    {'type': 'text', 'title': 'Welcome', 'note': ' Hello ', 'startTimes': {'42': '2026-12-27T09:00:00Z'}},
    {'type': 'song', 'title': 'x', 'song': {'songId': 5, 'title': 'Alpha', 'arrangement': 'Band'}},
    {'type': 'text', 'title': 'Only in the other event', 'startTimes': {'42': None, '43': '2026-12-27T11:00:00Z'}},
    {'type': 'song', 'title': 'Deleted song', 'song': None}]}
ANSWERS = {'/api/events?from=2026-12-24&direction=forward&limit=20':
           [{'id': 42, 'name': 'Service', 'startDate': '2026-12-27T09:00:00Z'}],
           '/api/events?from=2026-12-24&direction=backward&limit=20':
           [{'id': 41, 'name': 'Last service', 'startDate': '2026-12-20T09:00:00Z'}],
           '/api/events/42/agenda': AGENDA,
           '/api/events/42/agenda/songs': [{'id': 5, 'ccli': '1111'}]}


class FakeChurchTools(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        self.seen.append(self.path)
        code, body = 404, b'{}'
        if self.path == '/open':  # another server, which must not see the token
            code, body = 200, str(self.headers['Authorization']).encode()
        elif self.headers['Authorization'] != 'Login secret':
            code = 401
        elif self.path == '/api/moved':
            self.send_response(302)
            self.send_header('Location', '/api/stolen')
            self.end_headers()
            return
        elif self.path in ('/file', '/file-elsewhere'):
            other = self.headers['Host'].replace('127.0.0.1', 'localhost')
            self.send_response(302)
            self.send_header('Location', '/api/page' if self.path == '/file' else 'http://' + other + '/open')
            self.end_headers()
            return
        elif self.path == '/file-cut-off':
            self.send_response(200)
            self.send_header('Content-Length', '1000')
            self.end_headers()
            self.wfile.write(b'%PDF')
            return
        elif self.path == '/api/page':
            code, body = 200, b'<html>'
        elif self.path in ANSWERS:
            code, body = 200, json.dumps({'data': ANSWERS[self.path]}).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TestChurchTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(('127.0.0.1', 0), FakeChurchTools)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.address = 'http://127.0.0.1:{}'.format(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.client = ChurchTools(self.address, 'secret')

    def test_events(self):
        event = read_event(self.client.events(date(2026, 12, 24))[0])
        self.assertEqual((42, 'Service', 1798362000), (event.id, event.name, event.start.timestamp()))

    def test_past_events(self):
        self.assertEqual([41], [event['id'] for event in self.client.events(date(2026, 12, 24), past=True)])

    def test_agenda(self):
        items = load_agenda(self.client, 42)
        self.assertEqual([(HEADER, 'Start', ''), (TEXT, 'Welcome', ''), (SONG, 'Alpha', '1111'),
                          (SONG, 'Deleted song', '')], [(item.kind, item.title, item.ccli) for item in items])
        self.assertEqual(('Hello', 'Band'), (items[1].note, items[2].arrangement))

    def test_problems_are_explained_without_the_token(self):
        with self.assertRaisesRegex(NotFound, 'no agenda'):
            self.client.agenda(7)
        with self.assertRaisesRegex(ChurchToolsError, 'did not come from'):
            self.client.get('/page')
        with self.assertRaises(ChurchToolsError) as caught:
            ChurchTools(self.address, 'wrong-one').agenda(42)
        self.assertNotIn('wrong-one', str(caught.exception))

    def test_redirects_are_not_followed(self):
        with self.assertRaisesRegex(ChurchToolsError, 'redirected'):
            self.client.get('/moved')
        self.assertNotIn('/api/stolen', FakeChurchTools.seen)

    def test_download_gives_the_token_only_to_churchtools(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'file'
            self.client.download(self.address + '/file', target)
            self.assertEqual(b'<html>', target.read_bytes())
            self.client.download(self.address + '/file-elsewhere', target)
            self.assertEqual(b'None', target.read_bytes())
            with self.assertRaisesRegex(ChurchToolsError, 'secure'):
                self.client.download('http://example.org/file', target)

    def test_incomplete_download_is_noticed(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(ChurchToolsError, 'completely'):
            self.client.download(self.address + '/file-cut-off', Path(folder) / 'file')

    def test_odd_file_address_is_explained(self):
        for url in (self.address + '/a file', 'https://example.org:port/file'):
            with self.subTest(url), tempfile.TemporaryDirectory() as folder, self.assertRaises(ChurchToolsError):
                self.client.download(url, Path(folder) / 'file')

    def test_files(self):
        file = {'domainType': 'file', 'domainIdentifier': '9', 'title': 'a.pptx', 'frontendUrl': 'https://x/9'}
        found = read_files({'eventFiles': [file, dict(file, domainType='link')]})
        self.assertEqual([AttachedFile('9', 'a.pptx', 'https://x/9')], found)

    def test_address(self):
        self.assertEqual('https://a.church.tools', base_url(' a.church.tools/?q=home '))
        for bad in ('http://a.church.tools', '', 'https://', 'https://u:p@a.church.tools', 'a b', 'a:x'):
            with self.subTest(bad), self.assertRaises(ChurchToolsError):
                base_url(bad)


if __name__ == '__main__':
    unittest.main()
