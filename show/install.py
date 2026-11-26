from dataclasses import asdict

from festival_http import ApiError, SIDES, write_transaction
from proof.releases import ReleaseRepository, encode_fixed_release
from show.enrollment import bind_release, get_enrollment, record_install_confirmation
from show.readiness import assess_readiness


def install_show(db, show_id, release_id, send_package):
    with write_transaction(db):
        current = get_enrollment(db, show_id)
        if current is not None and current.release_id != release_id:
            raise ApiError(409, 'show_release_conflict', show_id=show_id)
        release = ReleaseRepository(db).get(release_id)
        enrollment = bind_release(db, show_id, release_id)
    package = encode_fixed_release(release)
    confirmations = {}
    for side in SIDES:
        confirmation = send_package(side, show_id, package)
        if confirmation is None:
            continue
        assess_readiness(enrollment, {side: confirmation}, release)
        with write_transaction(db):
            record_install_confirmation(db, enrollment, side)
        confirmations[side] = confirmation
    readiness = assess_readiness(enrollment, confirmations, release)
    return (200 if readiness.complete else 202), {
        'show_id': show_id, 'release_id': release_id, 'readiness': asdict(readiness),
    }
