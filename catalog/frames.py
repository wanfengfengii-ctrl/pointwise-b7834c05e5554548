from dataclasses import dataclass

from catalog.measurements import parse_level
from festival_http import ApiError, identifier, side_name


@dataclass(frozen=True)
class Frame:
    frame_id: str
    side: str
    level: int


def initialize_frames(db):
    db.execute('''CREATE TABLE IF NOT EXISTS frames (
        frame_id TEXT PRIMARY KEY, side TEXT NOT NULL CHECK (side IN ('left', 'right')),
        level TEXT NOT NULL
    )''')


class FrameRepository:
    def __init__(self, db):
        self.db = db

    def register(self, body):
        frame = Frame(identifier(body.get('frame_id'), 'frame_id'),
                      side_name(body.get('side')), parse_level(body.get('level')))
        # Decimal text preserves integer levels outside SQLite's signed 64-bit range.
        self.db.execute('''INSERT INTO frames (frame_id, side, level) VALUES (?, ?, ?)
                           ON CONFLICT(frame_id) DO NOTHING''',
                        (frame.frame_id, frame.side, str(frame.level)))
        stored = self.get(frame.frame_id)
        if stored != frame:
            raise ApiError(409, 'frame_conflict', frame_id=frame.frame_id)
        return stored

    def get(self, frame_id):
        row = self.db.execute('SELECT * FROM frames WHERE frame_id = ?', (frame_id,)).fetchone()
        if row is None:
            raise ApiError(404, 'frame_not_found', frame_id=frame_id)
        return Frame(row['frame_id'], row['side'], int(row['level']))
