import json
import sqlite3
from contextlib import closing, contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen

SIDES = ('left', 'right')


class ApiError(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.payload = {'error': code, **details}


class PeerUnavailable(Exception):
    pass


def identifier(value, field, status=400):
    if not isinstance(value, str) or not value.strip():
        raise ApiError(status, 'invalid_identifier', field=field)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise ApiError(status, 'invalid_identifier', field=field) from error
    return value


def side_name(value, status=400):
    if value not in SIDES:
        raise ApiError(status, 'invalid_side')
    return value


def json_text(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def route(*parts):
    return '/' + '/'.join(quote(part, safe='') for part in parts)


@contextmanager
def database(path):
    with closing(sqlite3.connect(path, isolation_level=None, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        yield db


@contextmanager
def write_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    with db:
        yield


def request_json(base_url, path, method='GET', body=None):
    data = None if body is None else json_text(body).encode('ascii')
    request = Request(base_url + path, data=data, method=method,
                      headers={'Content-Type': 'application/json'})
    try:
        try:
            response = urlopen(request, timeout=4)
        except HTTPError as error:
            response = error
        with response:
            payload = json.loads(response.read())
            if not isinstance(payload, dict):
                raise ValueError('Expected a JSON object from peer')
            return response.code, payload
    except (OSError, ValueError, HTTPException) as error:
        raise PeerUnavailable(base_url) from error


def read_peer(base_url, path):
    try:
        status, value = request_json(base_url, path)
    except PeerUnavailable:
        return None
    return value if status == 200 else None


class JSONHandler(BaseHTTPRequestHandler):
    def read_object(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0:
                raise ValueError('Missing request body')
            if size > 1_048_576:
                raise ApiError(413, 'request_too_large')
            data = self.rfile.read(size)
            if len(data) != size:
                raise ValueError('Incomplete request body')
            payload = json.loads(data, parse_constant=self.reject_constant)
            if not isinstance(payload, dict):
                raise ValueError('Expected a JSON object')
            return payload
        except ValueError as error:
            raise ApiError(400, 'invalid_json_object') from error

    @staticmethod
    def reject_constant(value):
        raise ValueError(value)

    def handle_json(self, method):
        try:
            parts = tuple(unquote(part) for part in urlsplit(self.path).path.split('/')[1:])
            body = self.read_object() if method == 'POST' else {}
            status, payload = self.dispatch(method, parts, body)
        except ApiError as error:
            status, payload = error.status, error.payload
        except sqlite3.Error:
            status, payload = 500, {'error': 'storage_failure'}
        data = json_text(payload).encode('ascii')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format, *args):
        return


class FestivalServer(ThreadingHTTPServer):
    def __init__(self, address, handler, db_path, peers, side=None):
        self.db_path = db_path
        self.peers = peers
        self.side = side
        super().__init__(address, handler)


def serve(port, handler, db_path, peers, side=None):
    with FestivalServer(('127.0.0.1', port), handler, db_path, peers, side) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
