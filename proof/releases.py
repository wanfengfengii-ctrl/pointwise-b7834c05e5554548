import json
from dataclasses import asdict, dataclass

from catalog.frames import Frame
from festival_http import ApiError, identifier, json_text
from proof.calibration import (calibration_as_dict, parse_calibration,
                               solve_calibrated_program)
from proof.luminance import LuminanceRow
from proof.previews import Preview, preview_revision
from proof.sequence import ProgramStep


@dataclass(frozen=True)
class FixedRelease:
    release_id: str
    revision_id: str
    initial: dict[str, Frame]
    bounds: tuple[int, int]
    preview: Preview
    calibration: dict | None = None
    effective_levels: dict | None = None

    @property
    def steps(self):
        return self.preview.steps


def encode_fixed_release(release):
    payload = {
        'release_id': release.release_id,
        'revision_id': release.revision_id,
        'initial': {side: asdict(frame) for side, frame in release.initial.items()},
        'bounds': list(release.bounds),
        'steps': [asdict(step) for step in release.steps],
        'preview': {'rows': [asdict(row) for row in release.preview.rows],
                    'first_violation': release.preview.first_violation},
    }
    if release.calibration is not None:
        payload['calibration'] = calibration_as_dict(release.calibration)
        payload['effective_levels'] = {
            side: {nominal: level for nominal, level in table.items()}
            for side, table in release.effective_levels.items()}
    return payload


def decode_fixed_release(data):
    result = data['preview']
    preview = Preview(data['revision_id'], tuple(ProgramStep(**step) for step in data['steps']),
                      tuple(LuminanceRow(**row) for row in result['rows']), result['first_violation'])
    calibration = None
    effective_levels = None
    if 'calibration' in data:
        calibration = parse_calibration(data['calibration'])
        effective_levels = {side: dict(table) for side, table in data['effective_levels'].items()}
    return FixedRelease(data['release_id'], data['revision_id'],
                        {side: Frame(**frame) for side, frame in data['initial'].items()},
                        tuple(data['bounds']), preview, calibration, effective_levels)


def initialize_releases(db):
    db.execute('''CREATE TABLE IF NOT EXISTS releases (
        release_id TEXT PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES revisions(revision_id),
        package TEXT NOT NULL
    )''')


class ReleaseRepository:
    def __init__(self, db):
        self.db = db

    def find(self, release_id):
        row = self.db.execute('SELECT package FROM releases WHERE release_id = ?',
                              (release_id,)).fetchone()
        return None if row is None else decode_fixed_release(json.loads(row['package']))

    def get(self, release_id):
        release = self.find(release_id)
        if release is None:
            raise ApiError(404, 'release_not_found', release_id=release_id)
        return release

    def insert(self, release):
        self.db.execute('''INSERT INTO releases (release_id, revision_id, package) VALUES (?, ?, ?)
                           ON CONFLICT(release_id) DO NOTHING''',
                        (release.release_id, release.revision_id,
                         json_text(encode_fixed_release(release))))
        stored = self.get(release.release_id)
        if stored != release:
            raise ApiError(409, 'release_conflict', release_id=release.release_id)
        return stored


def issue_fixed_release(revisions, releases, body):
    release_id = identifier(body.get('release_id'), 'release_id')
    revision_id = identifier(body.get('revision_id'), 'revision_id')
    has_calibration = 'calibration' in body
    if has_calibration:
        calibration = parse_calibration(body['calibration'])
    stored = releases.find(release_id)
    if stored is not None:
        if stored.revision_id != revision_id:
            raise ApiError(409, 'release_conflict', release_id=release_id)
        if has_calibration != (stored.calibration is not None):
            raise ApiError(409, 'release_conflict', release_id=release_id)
        if has_calibration and json_text(calibration_as_dict(calibration)) != \
                json_text(calibration_as_dict(stored.calibration)):
            raise ApiError(409, 'release_conflict', release_id=release_id)
        return stored
    revision = revisions.get(revision_id)
    if not has_calibration:
        preview = preview_revision(revision)
        if preview.first_violation is not None:
            raise ApiError(422, 'brightness_out_of_bounds', first_violation=preview.first_violation)
        return releases.insert(FixedRelease(release_id, revision_id, revision.initial,
                                            revision.bounds, preview))
    effective_levels, effective_steps, effective_initial, rows = \
        solve_calibrated_program(revision, calibration)
    preview = Preview(revision_id, effective_steps, rows, None)
    return releases.insert(FixedRelease(release_id, revision_id, effective_initial,
                                        revision.bounds, preview, calibration, effective_levels))
