from dataclasses import dataclass

from catalog.revisions import DraftRevision
from festival_http import ApiError


@dataclass(frozen=True)
class ProgramStep:
    step_id: str
    position: int
    side: str
    frame_id: str
    level: int


def compile_fixed_sequence(revision: DraftRevision):
    return tuple(ProgramStep(cut.step_id, position, cut.frame.side,
                             cut.frame.frame_id, cut.frame.level)
                 for position, cut in enumerate(revision.cuts, 1))


def find_step(steps, step_id):
    for step in steps:
        if step.step_id == step_id:
            return step
    raise ApiError(404, 'step_not_found', step_id=step_id)


def previous_step(steps, step):
    if step.position == 1:
        return None
    return steps[step.position - 2]
