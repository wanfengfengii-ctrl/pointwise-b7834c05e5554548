from festival_http import ApiError
from proof.sequence import find_step, previous_step
from screen.receipts import DisplayReceipt, decode_receipt


def expected_previous_receipt(release, show_id, previous):
    calibration_version = None
    if release.calibration is not None:
        calibration_version = release.calibration[previous.side].version
    return DisplayReceipt.for_step(show_id, release.release_id, previous, calibration_version)


def verify_previous_receipt(release, show_id, previous, supplied, read_receipt):
    if previous is None:
        if supplied is not None:
            raise ApiError(409, 'unexpected_previous_receipt')
        return
    if supplied is None:
        raise ApiError(202, 'previous_receipt_required', step_id=previous.step_id)
    expected = expected_previous_receipt(release, show_id, previous)
    try:
        presented = decode_receipt(supplied)
    except ValueError as error:
        raise ApiError(409, 'invalid_previous_receipt') from error
    if presented != expected:
        raise ApiError(409, 'previous_receipt_mismatch', step_id=previous.step_id)
    original = read_receipt(previous.side, show_id, previous.step_id)
    if original is None:
        raise ApiError(202, 'previous_receipt_unavailable', step_id=previous.step_id)
    try:
        verified = decode_receipt(original)
    except ValueError as error:
        raise ApiError(409, 'invalid_previous_original') from error
    if verified != presented:
        raise ApiError(409, 'previous_original_mismatch', step_id=previous.step_id)


def authorize_fixed_step(release, show_id, side, step_id, supplied, read_phase, read_receipt):
    step = find_step(release.steps, step_id)
    if step.side != side:
        raise ApiError(409, 'step_on_wrong_screen', step_id=step_id)
    phase = read_phase(show_id)
    if phase is None:
        raise ApiError(202, 'show_phase_unavailable', show_id=show_id)
    if phase != {'show_id': show_id, 'release_id': release.release_id, 'phase': 'open'}:
        raise ApiError(409, 'show_not_open_or_conflicting', show_id=show_id)
    verify_previous_receipt(release, show_id, previous_step(release.steps, step),
                            supplied, read_receipt)
    return step
