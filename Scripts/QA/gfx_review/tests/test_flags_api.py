#!/usr/bin/env python3
"""Round-trip tests for the gfx review server's /api/flags (stdlib only, no ROM)."""
from __future__ import annotations

import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
if str(TOOL) not in sys.path:
    sys.path.insert(0, str(TOOL))

import flags_server  # noqa: E402

OBJ = {"id": "d3_kalyxo_main:obj:0x104-L0", "kind": "obj", "kit": "d3_kalyxo_main",
       "label": "0x104 Corner (top, convex) ▟", "note": "", "set": "Kalyxo Castle",
       "ts": "2026-12-06T15:20:36.768Z", "verdict": "wrong"}
PIN = {"id": "d1_grotto_v6:pin:01B-325-118", "kind": "pin", "kit": "d1_grotto_v6", "label": "$01B pin 325,118",
       "note": "", "room": "01B", "ts": "2026-12-06T15:35:54.110Z", "verdict": "wrong", "x": 325, "y": 118}


class FlagsApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / 'site').mkdir()
        (root / 'site' / 'index.html').write_text('<!DOCTYPE html><title>t</title>')
        self.flags = root / 'flags.json'
        self.httpd = flags_server.make_server(root / 'site', self.flags, 0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None, host=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        headers = {'Content-Type': 'application/json'}
        if host:
            headers['Host'] = host
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        c.request(method, path, body=data, headers=headers)
        r = c.getresponse()
        raw = r.read()
        c.close()
        ctype = r.getheader('Content-Type') or ''
        return r.status, (json.loads(raw) if 'json' in ctype else raw)

    def test_round_trip(self):
        self.assertEqual(self.req('GET', '/api/flags'), (200, []))
        self.assertEqual(self.req('PUT', '/api/flags/' + OBJ['id'], OBJ)[0], 200)
        self.assertEqual(self.req('PUT', '/api/flags/' + PIN['id'].replace('$', '%24'), PIN)[0], 200)
        status, docs = self.req('GET', '/api/flags')
        self.assertEqual(status, 200)
        self.assertEqual(docs, [PIN, OBJ])  # sorted by id, every field kept as sent
        self.assertEqual(json.loads(self.flags.read_text(encoding='utf-8')), docs)  # the file agents read
        edited = dict(OBJ, note='convex corner reads as vanilla', ts='2026-12-06T16:00:00.000Z')
        self.assertEqual(self.req('PUT', '/api/flags/' + OBJ['id'], edited)[0], 200)
        self.assertEqual(self.req('GET', '/api/flags/' + OBJ['id']), (200, edited))
        self.assertEqual(self.req('DELETE', '/api/flags/' + PIN['id']), (200, {'deleted': True}))
        self.assertEqual(json.loads(self.flags.read_text(encoding='utf-8')), [edited])
        self.assertEqual(self.req('PUT', '/api/flags', [OBJ, PIN]), (200, {'count': 2}))
        self.assertEqual(self.req('GET', '/api/flags')[1], [PIN, OBJ])
        self.assertEqual(list(self.flags.parent.glob('.flags.*')), [])  # no temp files left behind

    def test_rejects_bad_input(self):
        self.assertEqual(self.req('PUT', '/api/flags/x', {'id': 'y'})[0], 400)
        self.assertEqual(self.req('PUT', '/api/flags', {'not': 'a list'})[0], 400)
        self.assertEqual(self.req('PUT', '/api/flags', [{'kit': 'no id'}])[0], 400)
        self.assertEqual(self.req('PUT', '/api/flags/' + OBJ['id'], OBJ, host='evil.example:80')[0], 403)
        self.assertFalse(self.flags.exists())

    def test_static_site_and_merge(self):
        status, body = self.req('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn(b'<title>t</title>', body)
        store = flags_server.FlagStore(self.flags)
        store.replace_all([OBJ])
        older = dict(OBJ, verdict='ok', ts='2026-01-01T00:00:00Z')
        res = store.merge({'docs': [{'id': PIN['id'], 'data': PIN}, {'id': OBJ['id'], 'data': older}]})
        self.assertEqual(res, {'added': 1, 'updated': 0, 'kept': 1, 'total': 2})
        self.assertEqual(self.req('GET', '/api/flags')[1], [PIN, OBJ])


if __name__ == '__main__':
    unittest.main()
