from dataclasses import dataclass

from festival_http import ApiError


@dataclass(frozen=True)
class ShowEnrollment:
    show_id: str
    release_id: str
    phase: str


def initialize_enrollments(db):
    db.execute('''CREATE TABLE IF NOT EXISTS shows (
        show_id TEXT PRIMARY KEY, release_id TEXT NOT NULL REFERENCES releases(release_id),
        phase TEXT NOT NULL CHECK (phase IN ('bound', 'ready', 'open', 'closed'))
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS install_confirmations (
        show_id TEXT NOT NULL REFERENCES shows(show_id),
        side TEXT NOT NULL CHECK (side IN ('left', 'right')),
        release_id TEXT NOT NULL REFERENCES releases(release_id),
        PRIMARY KEY (show_id, side)
    )''')


def get_enrollment(db, show_id):
    row = db.execute('SELECT * FROM shows WHERE show_id = ?', (show_id,)).fetchone()
    return None if row is None else ShowEnrollment(**dict(row))


def require_enrollment(db, show_id):
    enrollment = get_enrollment(db, show_id)
    if enrollment is None:
        raise ApiError(404, 'show_not_found', show_id=show_id)
    return enrollment


def bind_release(db, show_id, release_id):
    enrollment = get_enrollment(db, show_id)
    if enrollment is not None:
        if enrollment.release_id != release_id:
            raise ApiError(409, 'show_release_conflict', show_id=show_id)
        return enrollment
    db.execute('INSERT INTO shows (show_id, release_id, phase) VALUES (?, ?, ?)',
               (show_id, release_id, 'bound'))
    return ShowEnrollment(show_id, release_id, 'bound')


def record_install_confirmation(db, enrollment, side):
    db.execute('''INSERT INTO install_confirmations (show_id, side, release_id) VALUES (?, ?, ?)
                  ON CONFLICT(show_id, side) DO NOTHING''',
               (enrollment.show_id, side, enrollment.release_id))
    confirmations = db.execute('''SELECT count(*) FROM install_confirmations
                                  WHERE show_id = ? AND release_id = ?''',
                               (enrollment.show_id, enrollment.release_id)).fetchone()[0]
    if confirmations == 2:
        db.execute("UPDATE shows SET phase = 'ready' WHERE show_id = ? AND phase = 'bound'",
                   (enrollment.show_id,))
