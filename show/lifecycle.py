from dataclasses import asdict, dataclass

from festival_http import ApiError, SIDES, write_transaction
from proof.releases import ReleaseRepository
from show.enrollment import record_install_confirmation, require_enrollment
from show.readiness import assess_readiness


@dataclass(frozen=True)
class OpenRecord:
    show_id: str
    release_id: str


def open_show(db, show_id, read_confirmation):
    enrollment = require_enrollment(db, show_id)
    opened = OpenRecord(show_id, enrollment.release_id)
    if enrollment.phase in ('open', 'closed'):
        return opened
    release = ReleaseRepository(db).get(enrollment.release_id)
    confirmations = {side: read_confirmation(side, show_id) for side in SIDES}
    readiness = assess_readiness(enrollment, confirmations, release)
    if not readiness.complete:
        raise ApiError(202, 'screens_not_ready', readiness=asdict(readiness))
    with write_transaction(db):
        for side in readiness.ready:
            record_install_confirmation(db, enrollment, side)
        db.execute("UPDATE shows SET phase = 'open' WHERE show_id = ? AND phase = 'ready'",
                   (show_id,))
    return opened


def read_show_phase(db, show_id):
    return require_enrollment(db, show_id)


def finish_show(db, show_id, release_id):
    result = db.execute('''UPDATE shows SET phase = 'closed'
                           WHERE show_id = ? AND release_id = ? AND phase = 'open' ''',
                        (show_id, release_id))
    if result.rowcount != 1:
        raise ApiError(409, 'show_cannot_finish', show_id=show_id)
