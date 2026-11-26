import json
from dataclasses import asdict, dataclass

from catalog.frames import Frame
from festival_http import ApiError, json_text


@dataclass(frozen=True)
class DraftCut:
    step_id: str
    frame: Frame


@dataclass(frozen=True)
class DraftRevision:
    draft_id: str
    revision_id: str
    initial: dict[str, Frame]
    bounds: tuple[int, int]
    cuts: tuple[DraftCut, ...]

    def references(self):
        return (
            self.draft_id,
            {side: frame.frame_id for side, frame in self.initial.items()},
            self.bounds,
            tuple({'step_id': cut.step_id, 'side': cut.frame.side,
                   'frame_id': cut.frame.frame_id} for cut in self.cuts),
        )


def initialize_revisions(db):
    db.execute('''CREATE TABLE IF NOT EXISTS revisions (
        revision_id TEXT PRIMARY KEY, snapshot TEXT NOT NULL
    )''')


class RevisionRepository:
    def __init__(self, db):
        self.db = db

    def insert(self, revision):
        self.db.execute('''INSERT INTO revisions (revision_id, snapshot) VALUES (?, ?)
                           ON CONFLICT(revision_id) DO NOTHING''',
                        (revision.revision_id, json_text(asdict(revision))))
        stored = self.get(revision.revision_id)
        if stored != revision:
            raise ApiError(409, 'revision_conflict', revision_id=revision.revision_id)
        return stored

    def find(self, revision_id):
        row = self.db.execute('SELECT snapshot FROM revisions WHERE revision_id = ?',
                              (revision_id,)).fetchone()
        if row is None:
            return None
        data = json.loads(row['snapshot'])
        return DraftRevision(
            data['draft_id'], data['revision_id'],
            {side: Frame(**frame) for side, frame in data['initial'].items()},
            tuple(data['bounds']),
            tuple(DraftCut(cut['step_id'], Frame(**cut['frame'])) for cut in data['cuts']),
        )

    def get(self, revision_id):
        revision = self.find(revision_id)
        if revision is None:
            raise ApiError(404, 'revision_not_found', revision_id=revision_id)
        return revision
