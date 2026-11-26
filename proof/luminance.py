from dataclasses import dataclass

from proof.sequence import ProgramStep


@dataclass(frozen=True)
class LuminanceRow:
    position: int
    step_id: str | None
    left: int
    right: int
    total: int


def evaluate_fixed_luminance(initial, bounds, steps: tuple[ProgramStep, ...]):
    levels = {side: frame.level for side, frame in initial.items()}
    rows = [LuminanceRow(0, None, levels['left'], levels['right'], sum(levels.values()))]
    for step in steps:
        levels[step.side] = step.level
        rows.append(LuminanceRow(step.position, step.step_id, levels['left'], levels['right'],
                                 sum(levels.values())))
    lower, upper = bounds
    first_violation = next((row.position for row in rows if not lower <= row.total <= upper), None)
    return tuple(rows), first_violation
