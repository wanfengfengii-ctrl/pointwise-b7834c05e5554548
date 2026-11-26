from festival_http import ApiError, write_transaction
from screen.authorization import authorize_fixed_step
from screen.display import apply_display
from screen.packages import read_installed_release
from screen.receipts import DisplayReceipt, insert_first_receipt, read_first_receipt


def perform_fixed_step(db, side, show_id, step_id, supplied, read_phase, read_receipt):
    stored = read_first_receipt(db, show_id, step_id)
    if stored is not None:
        return stored
    release = read_installed_release(db, show_id, side)
    try:
        step = authorize_fixed_step(release, show_id, side, step_id, supplied, read_phase, read_receipt)
    except ApiError:
        # Another request may have committed the step while peer evidence was read.
        stored = read_first_receipt(db, show_id, step_id)
        if stored is not None:
            return stored
        raise
    with write_transaction(db):
        stored = read_first_receipt(db, show_id, step_id)
        if stored is not None:
            return stored
        receipt = DisplayReceipt.for_step(show_id, release.release_id, step)
        apply_display(db, show_id, step)
        return insert_first_receipt(db, receipt)
