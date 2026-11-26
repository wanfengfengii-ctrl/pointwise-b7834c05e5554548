from dataclasses import dataclass

from festival_http import SIDES
from proof.releases import FixedRelease
from screen.receipts import DisplayReceipt, decode_receipt


@dataclass(frozen=True)
class EvidenceSnapshot:
    receipts: tuple[DisplayReceipt, ...]
    unavailable: tuple[str, ...]


def collect_screen_evidence(release: FixedRelease, show_id, read_receipt):
    receipts = []
    unavailable = []
    # Group network reads by their owning screen. This acquisition order is not the program order.
    for side in reversed(SIDES):
        for step in release.steps:
            if step.side != side:
                continue
            raw = read_receipt(side, show_id, step.step_id)
            try:
                receipt = decode_receipt(raw)
            except ValueError:
                unavailable.append(step.step_id)
            else:
                receipts.append(receipt)
    return EvidenceSnapshot(tuple(receipts), tuple(unavailable))
