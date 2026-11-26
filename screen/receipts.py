from dataclasses import asdict, dataclass

from festival_http import SIDES


@dataclass(frozen=True)
class DisplayReceipt:
    show_id: str
    release_id: str
    side: str
    step_id: str
    position: int
    frame_id: str
    level: int
    calibration_version: str | None = None

    @classmethod
    def for_step(cls, show_id, release_id, step, calibration_version=None):
        return cls(show_id, release_id, step.side, step.step_id, step.position, step.frame_id,
                   step.level, calibration_version)


def encode_receipt(receipt):
    return asdict(receipt)


def decode_receipt(value):
    if not isinstance(value, dict):
        raise ValueError('Invalid receipt object')
    if 'calibration_version' not in value:
        value = {**value, 'calibration_version': None}
    try:
        receipt = DisplayReceipt(**value)
    except TypeError as error:
        raise ValueError('Invalid receipt fields') from error
    identities = (receipt.show_id, receipt.release_id, receipt.step_id, receipt.frame_id)
    if any(not isinstance(item, str) or not item for item in identities):
        raise ValueError('Invalid receipt identity')
    if receipt.side not in SIDES or type(receipt.position) is not int or receipt.position < 1:
        raise ValueError('Invalid receipt position')
    if type(receipt.level) is not int:
        raise ValueError('Invalid receipt level')
    if receipt.calibration_version is not None and not isinstance(receipt.calibration_version, str):
        raise ValueError('Invalid receipt calibration version')
    return receipt


def initialize_receipts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS display_receipts (
        show_id TEXT NOT NULL REFERENCES installed_packages(show_id), release_id TEXT NOT NULL,
        side TEXT NOT NULL, step_id TEXT NOT NULL, position INTEGER NOT NULL,
        frame_id TEXT NOT NULL, level TEXT NOT NULL, calibration_version TEXT,
        PRIMARY KEY (show_id, step_id), UNIQUE (show_id, position)
    )''')


def read_first_receipt(db, show_id, step_id):
    row = db.execute('SELECT * FROM display_receipts WHERE show_id = ? AND step_id = ?',
                     (show_id, step_id)).fetchone()
    if row is None:
        return None
    values = dict(row)
    values['level'] = int(values['level'])
    return decode_receipt(values)


def insert_first_receipt(db, receipt):
    db.execute('''INSERT INTO display_receipts
                  (show_id, release_id, side, step_id, position, frame_id, level,
                   calibration_version)
                  VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
               (receipt.show_id, receipt.release_id, receipt.side, receipt.step_id,
                receipt.position, receipt.frame_id, str(receipt.level),
                receipt.calibration_version))
    return receipt
