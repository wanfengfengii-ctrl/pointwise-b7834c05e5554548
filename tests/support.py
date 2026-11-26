import json
from pathlib import Path
from threading import Thread

from festival_http import FestivalServer, JSONHandler, PeerUnavailable, SIDES, database, request_json, route
from screen.service import ScreenHandler, initialize_screen
from show.service import ConsoleHandler, initialize_console


def sample_data():
    path = Path(__file__).resolve().parents[1] / 'samples' / 'courtyard.json'
    return json.loads(path.read_text(encoding='utf-8'))


class LiveServer:
    def __init__(self, handler, path, peers, side=None):
        self.server = FestivalServer(('127.0.0.1', 0), handler, path, peers, side)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        if self.thread.is_alive():
            self.server.shutdown()
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                raise AssertionError('HTTP listener did not stop')
        self.server.server_close()


class RelayHandler(JSONHandler):
    def do_GET(self):
        self.handle_json('GET')

    def do_POST(self):
        self.handle_json('POST')

    def dispatch(self, method, parts, body):
        return self.server.rig.forward(self.server.peer_name, method, parts, body)


class Rig:
    names = ('console', *SIDES)

    def __init__(self, root):
        self.root = Path(root)
        self.nodes = {}
        self.relays = {}
        self.urls = {}
        self.blocked = set()
        self.held = set()
        self.captured = {}
        self.redirects = {}
        self.responses = []

    def __enter__(self):
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            for name in self.names:
                relay = LiveServer(RelayHandler, None, {})
                relay.server.rig = self
                relay.server.peer_name = name
                self.relays[name] = relay.start()
                self.urls[name] = relay.url
            for name in self.names:
                self.start(name)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        for name in reversed(tuple(self.nodes)):
            self.stop(name)
        for relay in self.relays.values():
            relay.stop()
        self.relays.clear()

    def db_path(self, name):
        return self.root / f'{name}.sqlite3'

    def start(self, name):
        if name in self.nodes:
            raise ValueError(f'{name} is already running')
        path = self.db_path(name)
        if name == 'console':
            initialize_console(path)
            node = LiveServer(ConsoleHandler, path, {side: self.urls[side] for side in SIDES})
        else:
            initialize_screen(path)
            peers = {peer: self.urls[peer] for peer in self.names if peer != name}
            node = LiveServer(ScreenHandler, path, peers, name)
        self.nodes[name] = node.start()

    def stop(self, name):
        self.nodes.pop(name).stop()

    def reopen(self, name):
        self.stop(name)
        self.start(name)

    def forward(self, name, method, parts, body):
        key = (name, method, parts)
        node = self.nodes.get(name)
        if key in self.blocked or node is None:
            return 503, {'error': 'screen_or_console_unavailable'}
        target = self.redirects.get(key, parts)
        try:
            status, value = request_json(node.url, route(*target), method,
                                         body if method == 'POST' else None)
        except PeerUnavailable:
            return 503, {'error': 'upstream_unavailable'}
        self.responses.append((key, status))
        if key in self.held and status == 200:
            self.captured[key] = value
            return 503, {'error': 'reply_withheld'}
        return status, value

    def call(self, name, method, parts, body=None, status=200):
        received, value = request_json(self.urls[name], route(*parts), method, body)
        if received != status:
            raise AssertionError(f'{method} {route(*parts)} returned {received}, expected {status}: {value}')
        return value

    def register_sample(self):
        data = sample_data()
        for frame in data['frames']:
            self.call('console', 'POST', ('frames',), frame)
        return data

    def prepare(self):
        data = self.register_sample()
        self.call('console', 'POST', ('drafts',), data['draft'])
        return self.call('console', 'POST', ('releases',), data['release'])

    def install(self, show_id, release_id, status=200):
        return self.call('console', 'POST', ('shows', show_id, 'install'), {'release_id': release_id}, status)

    def open(self, show_id, status=200):
        return self.call('console', 'POST', ('shows', show_id, 'open'), {}, status)

    def ready_show(self, show_id='opening', release_id=None):
        if release_id is None:
            release_id = self.prepare()['release_id']
        self.install(show_id, release_id)
        return self.open(show_id)

    def step(self, side, show_id, step_id, previous=None, status=200):
        body = {'show_id': show_id, 'step_id': step_id}
        if previous is not None:
            body['previous_receipt'] = previous
        return self.call(side, 'POST', ('screens', side, 'fixed-steps'), body, status)

    def receipt(self, side, show_id, step_id, status=200):
        return self.call(side, 'GET', ('screens', side, 'fixed-steps', show_id, step_id), status=status)

    def display(self, side, show_id):
        return self.call(side, 'GET', ('screens', side, 'display', show_id))

    def play(self, show_id, cuts, count=None):
        receipts = []
        previous = None
        for cut in cuts[:count]:
            previous = self.step(cut['side'], show_id, cut['step_id'], previous)
            receipts.append(previous)
        return receipts

    def close(self, show_id, status=200):
        return self.call('console', 'POST', ('shows', show_id, 'close'), {}, status)

    def report(self, show_id, status=200):
        return self.call('console', 'GET', ('shows', show_id, 'report'), status=status)

    def receipt_count(self, side, show_id):
        with database(self.db_path(side)) as db:
            return db.execute('SELECT count(*) FROM display_receipts WHERE show_id = ?', (show_id,)).fetchone()[0]

    def enable_calibration(self, side, declaration, status=200):
        return self.call(side, 'POST', ('screens', side, 'calibration'), declaration, status)

    def get_calibration(self, side, status=200):
        return self.call(side, 'GET', ('screens', side, 'calibration'), status=status)

    def calibration_sample_setup(self, sample=None):
        """Register the calibration sample's frames and draft, returning the parsed sample."""
        if sample is None:
            from calibration_data import calibration_sample
            sample = calibration_sample()
        for frame in sample['frames']:
            self.call('console', 'POST', ('frames',), frame)
        self.call('console', 'POST', ('drafts',), sample['draft'])
        return sample

    def enable_sample_calibration(self, sample):
        for side in ('left', 'right'):
            self.enable_calibration(side, sample['release']['calibration'][side])

    def issue_calibrated_release(self, sample, release_body=None, status=200):
        body = sample['release'] if release_body is None else release_body
        return self.call('console', 'POST', ('releases',), body, status)
