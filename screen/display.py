from dataclasses import dataclass

from festival_http import ApiError


@dataclass(frozen=True)
class DisplayState:
    show_id: str
    frame_id: str
    level: int
    position: int
    step_id: str | None
    calibration_version: str | None = None


def initialize_display_store(db):
    db.execute('''CREATE TABLE IF NOT EXISTS displays (
        show_id TEXT PRIMARY KEY REFERENCES installed_packages(show_id), frame_id TEXT NOT NULL,
        level TEXT NOT NULL, position INTEGER NOT NULL, step_id TEXT, calibration_version TEXT
    )''')


def install_initial_display(db, show_id, frame, calibration_version=None):
    db.execute('''INSERT INTO displays (show_id, frame_id, level, position, step_id, calibration_version)
                  VALUES (?, ?, ?, 0, NULL, ?)''',
               (show_id, frame.frame_id, str(frame.level), calibration_version))


def read_display(db, show_id):
    row = db.execute('SELECT * FROM displays WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'display_not_found', show_id=show_id)
    keys = row.keys()
    version = row['calibration_version'] if 'calibration_version' in keys else None
    return DisplayState(row['show_id'], row['frame_id'], int(row['level']),
                        row['position'], row['step_id'], version)


def apply_display(db, show_id, step, calibration_version=None):
    result = db.execute('''UPDATE displays
                           SET frame_id = ?, level = ?, position = ?, step_id = ?,
                               calibration_version = ?
                           WHERE show_id = ? AND position < ?''',
                        (step.frame_id, str(step.level), step.position, step.step_id,
                         calibration_version, show_id, step.position))
    if result.rowcount != 1:
        raise ApiError(409, 'display_position_conflict', show_id=show_id)
