from festival_http import ApiError, write_transaction
from proof.releases import ReleaseRepository
from report.archive import ShowReport, read_report, store_report
from report.completeness import check_expected_receipts
from report.evidence import collect_screen_evidence
from report.timeline import reconstruct_timeline
from show.enrollment import require_enrollment
from show.lifecycle import finish_show


def close_show(db, show_id, read_receipt):
    stored = read_report(db, show_id)
    if stored is not None:
        return stored
    enrollment = require_enrollment(db, show_id)
    if enrollment.phase != 'open':
        # A concurrent closer can commit between the first report read and the phase read.
        stored = read_report(db, show_id)
        if stored is not None:
            return stored
        raise ApiError(409, 'show_not_open', show_id=show_id)
    release = ReleaseRepository(db).get(enrollment.release_id)
    snapshot = collect_screen_evidence(release, show_id, read_receipt)
    completion = check_expected_receipts(release, show_id, snapshot)
    if not completion.complete:
        stored = read_report(db, show_id)
        if stored is not None:
            return stored
        raise ApiError(202, 'receipts_pending', missing=completion.missing)
    timeline = reconstruct_timeline(release, completion.receipts)
    calibration_versions = None
    if release.calibration is not None:
        calibration_versions = {side: declaration.version
                                for side, declaration in release.calibration.items()}
    report = ShowReport(show_id, show_id, release.release_id, release.initial, timeline,
                        calibration_versions)
    with write_transaction(db):
        stored = read_report(db, show_id)
        if stored is not None:
            return stored
        store_report(db, report)
        finish_show(db, show_id, release.release_id)
    return report
