from dataclasses import dataclass

from proof.releases import FixedRelease
from report.evidence import EvidenceSnapshot
from screen.receipts import DisplayReceipt


@dataclass(frozen=True)
class CompletionResult:
    receipts: tuple[DisplayReceipt, ...]
    missing: tuple[str, ...]

    @property
    def complete(self):
        return not self.missing


def check_expected_receipts(release: FixedRelease, show_id, snapshot: EvidenceSnapshot):
    expected = {step.step_id: DisplayReceipt.for_step(show_id, release.release_id, step)
                for step in release.steps}
    verified = {}
    for receipt in snapshot.receipts:
        if receipt == expected.get(receipt.step_id):
            verified.setdefault(receipt.step_id, receipt)
    unreadable = set(snapshot.unavailable)
    missing = tuple(step_id for step_id in expected if step_id not in verified or step_id in unreadable)
    return CompletionResult(tuple(verified.values()), missing)
