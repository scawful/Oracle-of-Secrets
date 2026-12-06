"""Local review server: static site + a flags API backed by one JSON file. Stdlib only.

Routes (loopback only):
  GET    /api/flags        -> JSON array of flag docs (sorted by id)
  PUT    /api/flags        -> replace every doc with the JSON array in the body
  PUT    /api/flags/<id>   -> upsert one doc (body.id must equal <id>)
  DELETE /api/flags/<id>   -> remove one doc
  GET    /<path>           -> files under the site directory

flags.json holds the same array GET returns, so agents can read it directly.
Every write goes to a temp file in the same directory, then os.replace().

Flag doc schema (unchanged from the claude.ai artifact's `flags` collection):
  id, kit, kind (obj/door/pin), label, verdict (wrong/ok), note, set, ts
  plus room, x, y for pins.
"""
from __future__ import annotations

import errno
import functools
import json
import os
import tempfile
import threading
import urllib.parse
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_BODY = 8 * 1024 * 1024
LOOPBACK_HOSTS = {'127.0.0.1', 'localhost', '[::1]'}


class FlagError(ValueError):
    pass


def normalize(docs) -> list[dict]:
    """Accept a list of docs, {"flags": [...]}, or a claude db_list dump ({"docs": [{"data": {...}}]})."""
    if isinstance(docs, dict):
        if isinstance(docs.get('flags'), list):
            docs = docs['flags']
        elif isinstance(docs.get('docs'), list):
            docs = [d.get('data', d) if isinstance(d, dict) else d for d in docs['docs']]
    if not isinstance(docs, list):
        raise FlagError('expected a JSON array of flag docs')
    out = {}
    for d in docs:
        check_doc(d)
        out[d['id']] = d
    return [out[k] for k in sorted(out)]


def check_doc(d) -> None:
    if not isinstance(d, dict):
        raise FlagError('flag doc must be an object')
    if not isinstance(d.get('id'), str) or not d['id']:
        raise FlagError('flag doc needs a non-empty string id')


class FlagStore:
    """One JSON file holding an array of flag docs. Thread-safe within one process."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()

    def read(self) -> list[dict]:
        try:
            raw = self.path.read_text(encoding='utf-8')
        except FileNotFoundError:
            return []
        if not raw.strip():
            return []
        return normalize(json.loads(raw))

    def _write(self, docs: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix='.flags.', suffix='.json.tmp', dir=str(self.path.parent))
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(normalize(docs), f, ensure_ascii=False, indent=1)
                f.write('\n')
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def replace_all(self, docs) -> list[dict]:
        docs = normalize(docs)
        with self.lock:
            self._write(docs)
        return docs

    def upsert(self, doc: dict) -> dict:
        check_doc(doc)
        with self.lock:
            cur = {d['id']: d for d in self.read()}
            cur[doc['id']] = doc
            self._write(list(cur.values()))
        return doc

    def delete(self, fid: str) -> bool:
        with self.lock:
            cur = {d['id']: d for d in self.read()}
            hit = cur.pop(fid, None) is not None
            if hit:
                self._write(list(cur.values()))
        return hit

    def merge(self, docs) -> dict:
        """Merge docs in, keeping the newer `ts` per id. Returns counts."""
        docs = normalize(docs)
        added = updated = kept = 0
        with self.lock:
            cur = {d['id']: d for d in self.read()}
            for d in docs:
                old = cur.get(d['id'])
                if old is None:
                    cur[d['id']] = d
                    added += 1
                elif str(d.get('ts') or '') > str(old.get('ts') or ''):
                    cur[d['id']] = d
                    updated += 1
                else:
                    kept += 1
            self._write(list(cur.values()))
        return {'added': added, 'updated': updated, 'kept': kept, 'total': len(cur)}


class Handler(SimpleHTTPRequestHandler):
    store: FlagStore = None  # set by make_server

    def log_message(self, fmt, *args):  # quieter default log
        if os.environ.get('GFX_REVIEW_QUIET'):
            return
        super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    # --- helpers
    def _host_ok(self) -> bool:
        """Reject API calls whose Host is not loopback (blocks DNS-rebinding pages)."""
        host = (self.headers.get('Host') or '').strip().lower()
        host = host.split(']')[0] + ']' if host.startswith('[') else host.split(':')[0]
        return host in LOOPBACK_HOSTS

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > MAX_BODY:
            raise FlagError('body too large')
        raw = self.rfile.read(n) if n else b''
        try:
            return json.loads(raw.decode('utf-8') or 'null')
        except ValueError as e:
            raise FlagError(f'invalid JSON: {e}') from None

    def _api_id(self):
        path = urllib.parse.urlsplit(self.path).path
        if path in ('/api/flags', '/api/flags/'):
            return ''
        if path.startswith('/api/flags/'):
            return urllib.parse.unquote(path[len('/api/flags/'):])
        return None

    # --- verbs
    def do_GET(self):
        fid = self._api_id()
        if fid is None:
            return super().do_GET()
        if not self._host_ok():
            return self._json(HTTPStatus.FORBIDDEN, {'error': 'loopback Host required'})
        try:
            docs = self.store.read()
        except (ValueError, FlagError) as e:
            return self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': f'flags file unreadable: {e}'})
        if fid:
            hit = next((d for d in docs if d['id'] == fid), None)
            return self._json(HTTPStatus.OK if hit else HTTPStatus.NOT_FOUND, hit or {'error': 'not found'})
        return self._json(HTTPStatus.OK, docs)

    def do_HEAD(self):
        if self._api_id() is None:
            return super().do_HEAD()
        self.send_response(HTTPStatus.OK)
        self.end_headers()

    def do_PUT(self):
        fid = self._api_id()
        if fid is None:
            return self._json(HTTPStatus.METHOD_NOT_ALLOWED, {'error': 'PUT only on /api/flags'})
        if not self._host_ok():
            return self._json(HTTPStatus.FORBIDDEN, {'error': 'loopback Host required'})
        try:
            body = self._body()
            if fid:
                check_doc(body)
                if body['id'] != fid:
                    raise FlagError('body id does not match URL id')
                return self._json(HTTPStatus.OK, self.store.upsert(body))
            docs = self.store.replace_all(body)
            return self._json(HTTPStatus.OK, {'count': len(docs)})
        except FlagError as e:
            return self._json(HTTPStatus.BAD_REQUEST, {'error': str(e)})
        except ValueError as e:
            return self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': f'flags file unreadable: {e}'})

    def do_DELETE(self):
        fid = self._api_id()
        if not fid:
            return self._json(HTTPStatus.METHOD_NOT_ALLOWED, {'error': 'DELETE only on /api/flags/<id>'})
        if not self._host_ok():
            return self._json(HTTPStatus.FORBIDDEN, {'error': 'loopback Host required'})
        try:
            hit = self.store.delete(fid)
        except ValueError as e:
            return self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {'error': f'flags file unreadable: {e}'})
        return self._json(HTTPStatus.OK if hit else HTTPStatus.NOT_FOUND, {'deleted': hit})

    def do_POST(self):
        return self._json(HTTPStatus.METHOD_NOT_ALLOWED, {'error': 'use PUT/DELETE'})


def make_server(site_dir: Path, flags_path: Path, port: int = 0) -> ThreadingHTTPServer:
    store = FlagStore(flags_path)
    handler = type('BoundHandler', (Handler,), {'store': store})
    httpd = ThreadingHTTPServer(('127.0.0.1', port), functools.partial(handler, directory=str(site_dir)))
    httpd.daemon_threads = True
    return httpd


def serve(site_dir: Path, flags_path: Path, port: int, fallback: bool = False) -> None:
    try:
        httpd = make_server(site_dir, flags_path, port)
    except OSError as e:
        if not fallback or e.errno not in (errno.EADDRINUSE, errno.EACCES):
            raise SystemExit(f'cannot listen on 127.0.0.1:{port}: {e.strerror}')
        print(f'port {port} is busy; using a free port instead', flush=True)
        httpd = make_server(site_dir, flags_path, 0)
    url = f'http://127.0.0.1:{httpd.server_address[1]}/'
    print(f'Serving {site_dir}\n  flags file: {flags_path}\n  open {url}  (Ctrl-C to stop)', flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
