import json

from festival_http import ApiError, json_text, write_transaction
from proof.releases import decode_fixed_release, encode_fixed_release
from screen.display import install_initial_display


def initialize_package_store(db):
    db.execute('''CREATE TABLE IF NOT EXISTS installed_packages (
        show_id TEXT PRIMARY KEY, release_id TEXT NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('left', 'right')), package TEXT NOT NULL
    )''')


def load_fixed_package(db, show_id, side, release):
    package = json_text(encode_fixed_release(release))
    with write_transaction(db):
        stored = db.execute('SELECT side, package FROM installed_packages WHERE show_id = ?',
                            (show_id,)).fetchone()
        if stored is None:
            db.execute('''INSERT INTO installed_packages (show_id, release_id, side, package)
                          VALUES (?, ?, ?, ?)''', (show_id, release.release_id, side, package))
            install_initial_display(db, show_id, release.initial[side])
        elif stored['side'] != side or stored['package'] != package:
            raise ApiError(409, 'installed_package_conflict', show_id=show_id)
        return read_install_confirmation(db, show_id, side)


def read_installed_release(db, show_id, side):
    row = db.execute('SELECT side, package FROM installed_packages WHERE show_id = ?',
                     (show_id,)).fetchone()
    if row is None or row['side'] != side:
        raise ApiError(409, 'package_not_installed', show_id=show_id)
    return decode_fixed_release(json.loads(row['package']))


def read_install_confirmation(db, show_id, side):
    row = db.execute('''SELECT show_id, release_id, side FROM installed_packages
                        WHERE show_id = ? AND side = ?''', (show_id, side)).fetchone()
    if row is None:
        raise ApiError(404, 'installation_not_found', show_id=show_id)
    return dict(row)
