from dataclasses import dataclass

from catalog.revisions import DraftRevision
from proof.luminance import LuminanceRow, evaluate_fixed_luminance
from proof.sequence import ProgramStep, compile_fixed_sequence


@dataclass(frozen=True)
class Preview:
    revision_id: str
    steps: tuple[ProgramStep, ...]
    rows: tuple[LuminanceRow, ...]
    first_violation: int | None


def preview_revision(revision: DraftRevision):
    steps = compile_fixed_sequence(revision)
    rows, first_violation = evaluate_fixed_luminance(revision.initial, revision.bounds, steps)
    return Preview(revision.revision_id, steps, rows, first_violation)
