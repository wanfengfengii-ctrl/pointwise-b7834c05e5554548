import json
from dataclasses import asdict, dataclass

from catalog.frames import Frame
from festival_http import json_text
from report.timeline import TimelineEntry
from screen.receipts import decode_receipt


@dataclass(frozen=True)
class ShowReport:
    report_id: str
    show_id: str
    release_id: str
    initial: dict[str, Frame]
    timeline: tuple[TimelineEntry, ...]
    calibration_versions: dict | None = None


def initialize_archive(db):
    db.execute('''CREATE TABLE IF NOT EXISTS reports (
        show_id TEXT PRIMARY KEY REFERENCES shows(show_id), snapshot TEXT NOT NULL
    )''')


def store_report(db, report):
    db.execute('INSERT INTO reports (show_id, snapshot) VALUES (?, ?)',
               (report.show_id, json_text(asdict(report))))
    return report


def read_report(db, show_id):
    row = db.execute('SELECT snapshot FROM reports WHERE show_id = ?', (show_id,)).fetchone()
    if row is None:
        return None
    data = json.loads(row['snapshot'])
    timeline = []
    for entry in data['timeline']:
        if entry['receipt'] is not None:
            entry['receipt'] = decode_receipt(entry['receipt'])
        timeline.append(TimelineEntry(**entry))
    return ShowReport(data['report_id'], data['show_id'], data['release_id'],
                      {side: Frame(**frame) for side, frame in data['initial'].items()},
                      tuple(timeline), data.get('calibration_versions'))
