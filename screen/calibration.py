import json

from festival_http import ApiError, SIDES, write_transaction
from proof.calibration import CalibrationDeclaration, declaration_as_dict


def initialize_calibration_store(db):
    db.execute('''CREATE TABLE IF NOT EXISTS calibration_versions (
        version TEXT PRIMARY KEY, declaration TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS calibration_current (
        side TEXT PRIMARY KEY CHECK (side IN ('left', 'right')),
        version TEXT NOT NULL REFERENCES calibration_versions(version)
    )''')
    # Calibration-aware columns added alongside the original V1 schema.
    columns = {row['name'] for row in db.execute('PRAGMA table_info(installed_packages)')}
    if 'calibration_version' not in columns:
        db.execute('ALTER TABLE installed_packages ADD COLUMN calibration_version TEXT')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(displays)')}
    if 'calibration_version' not in columns:
        db.execute('ALTER TABLE displays ADD COLUMN calibration_version TEXT')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(display_receipts)')}
    if 'calibration_version' not in columns:
        db.execute('ALTER TABLE display_receipts ADD COLUMN calibration_version TEXT')


def _decode(row):
    data = json.loads(row['declaration'])
    return CalibrationDeclaration(data['version'],
                                  {key: tuple(values) for key, values in data['levels'].items()})


def read_current_calibration(db):
    row = db.execute('''SELECT v.declaration AS declaration
                        FROM calibration_current c
                        JOIN calibration_versions v ON v.version = c.version
                        LIMIT 1''').fetchone()
    return None if row is None else _decode(row)


def read_calibration(db, version):
    row = db.execute('SELECT * FROM calibration_versions WHERE version = ?', (version,)).fetchone()
    if row is None:
        return None
    return _decode(row)


def _open_show_ids(db):
    rows = db.execute('SELECT DISTINCT show_id FROM installed_packages').fetchall()
    return [row['show_id'] for row in rows]


def enable_calibration(db, side, declaration, read_phase):
    """Enable a declaration, blocking re-calibration while a show is already open."""
    if side not in SIDES:
        raise ApiError(400, 'invalid_side')
    for show_id in _open_show_ids(db):
        phase = read_phase(show_id)
        if phase is None:
            raise ApiError(202, 'show_phase_unavailable', show_id=show_id)
        if phase.get('phase') == 'open':
            raise ApiError(409, 'calibration_locked_by_open_show', show_id=show_id)
    with write_transaction(db):
        stored = read_calibration(db, declaration.version)
        if stored is not None:
            if stored.levels != declaration.levels:
                raise ApiError(409, 'calibration_version_conflict', version=declaration.version)
        else:
            db.execute('INSERT INTO calibration_versions (version, declaration) VALUES (?, ?)',
                       (declaration.version, json.dumps(declaration_as_dict(declaration))))
        # Re-enabling a known version makes it the currently effective declaration again.
        db.execute('''INSERT INTO calibration_current (side, version) VALUES (?, ?)
                      ON CONFLICT(side) DO UPDATE SET version = excluded.version''',
                   (side, declaration.version))
        return declaration
