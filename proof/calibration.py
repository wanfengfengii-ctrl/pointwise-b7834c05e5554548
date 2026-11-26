from catalog.frames import Frame
from festival_http import ApiError, SIDES, identifier
from proof.luminance import evaluate_fixed_luminance
from proof.sequence import ProgramStep


class CalibrationDeclaration:
    """A screen's fixed candidate table: nominal level text -> distinct integer candidates."""

    def __init__(self, version, levels):
        self.version = version
        self.levels = levels

    def __eq__(self, other):
        return (isinstance(other, CalibrationDeclaration)
                and self.version == other.version and self.levels == other.levels)


def parse_declaration(body):
    if not isinstance(body, dict):
        raise ApiError(400, 'invalid_calibration_declaration')
    version = identifier(body.get('version'), 'version')
    raw_levels = body.get('levels')
    if not isinstance(raw_levels, dict) or not raw_levels:
        raise ApiError(400, 'invalid_calibration_levels')
    levels = {}
    for key, candidates in raw_levels.items():
        if not isinstance(key, str):
            raise ApiError(400, 'invalid_calibration_level_key')
        # The key must be the canonical decimal rendering of an integer nominal level.
        try:
            nominal = int(key)
        except ValueError as error:
            raise ApiError(400, 'invalid_calibration_level_key') from error
        if str(nominal) != key:
            raise ApiError(400, 'invalid_calibration_level_key')
        if not isinstance(candidates, list) or not candidates:
            raise ApiError(400, 'invalid_calibration_candidates')
        values = []
        for candidate in candidates:
            if type(candidate) is not int:
                raise ApiError(400, 'invalid_calibration_candidates')
            values.append(candidate)
        if len(set(values)) != len(values):
            raise ApiError(400, 'duplicate_calibration_candidates')
        levels[key] = tuple(values)
    return CalibrationDeclaration(version, levels)


def parse_calibration(body):
    if not isinstance(body, dict) or set(body) != set(SIDES):
        raise ApiError(400, 'invalid_calibration')
    return {side: parse_declaration(body[side]) for side in SIDES}


def declaration_as_dict(declaration):
    if declaration is None:
        return None
    return {'version': declaration.version,
            'levels': {key: list(values) for key, values in declaration.levels.items()}}


def calibration_as_dict(calibration):
    if calibration is None:
        return None
    return {side: declaration_as_dict(declaration) for side, declaration in calibration.items()}


def used_nominal_levels(revision):
    """Nominal level text actually used by each screen across the initial frame and every cut."""
    used = {side: set() for side in SIDES}
    for side, frame in revision.initial.items():
        used[side].add(str(frame.level))
    for cut in revision.cuts:
        used[cut.frame.side].add(str(cut.frame.level))
    return used


def _backtrack(nominals, calibration, assigned, index, evaluate):
    """Depth-first search over per-(screen, nominal) candidates.

    Returns the first complete mapping whose every program row fits the closed bounds,
    or ``None``. Each recursion level owns an immutable copy of its assignment.
    """
    if index == len(nominals):
        return evaluate(assigned)
    side, nominal = nominals[index]
    for candidate in calibration[side].levels[nominal]:
        next_assigned = {screen: dict(table) for screen, table in assigned.items()}
        next_assigned[side][nominal] = candidate
        result = _backtrack(nominals, calibration, next_assigned, index + 1, evaluate)
        if result is not None:
            return result
    return None


def solve_calibrated_program(revision, calibration):
    """Pick one effective integer per (screen, nominal) so every row stays inside the bounds.

    The same nominal level on one screen shares one effective level for the whole show.
    Returns ``(effective_levels, steps, initial, rows)`` or raises 422 when no common
    mapping exists (or a used nominal has no candidates).
    """
    used = used_nominal_levels(revision)
    nominals = []
    for side in SIDES:
        for nominal in sorted(used[side], key=int):
            table = calibration[side].levels
            if nominal not in table:
                raise ApiError(422, 'calibration_missing_candidates', side=side, nominal=nominal)
            nominals.append((side, nominal))

    nominal_steps = tuple(
        ProgramStep(cut.step_id, position, cut.frame.side, cut.frame.frame_id, cut.frame.level)
        for position, cut in enumerate(revision.cuts, 1))

    def evaluate(chosen):
        effective_steps = tuple(
            ProgramStep(step.step_id, step.position, step.side, step.frame_id,
                        chosen[step.side][str(step.level)]) for step in nominal_steps)
        initial = {side: Frame(frame.frame_id, frame.side, chosen[side][str(frame.level)])
                   for side, frame in revision.initial.items()}
        rows, first_violation = evaluate_fixed_luminance(initial, revision.bounds, effective_steps)
        return None if first_violation is not None else (chosen, effective_steps, initial, rows)

    solution = _backtrack(nominals, calibration, {side: {} for side in SIDES}, 0, evaluate)
    if solution is None:
        raise ApiError(422, 'calibration_no_common_mapping')
    chosen, effective_steps, effective_initial, rows = solution
    effective_levels = {
        side: {nominal: chosen[side][nominal] for nominal in sorted(used[side], key=int)}
        for side in SIDES}
    return effective_levels, effective_steps, effective_initial, rows
