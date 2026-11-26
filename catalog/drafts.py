from catalog.measurements import parse_bounds
from catalog.revisions import DraftCut, DraftRevision
from catalog.selection import parse_initial_references, resolve_cut_targets, resolve_initial_frames
from festival_http import ApiError, identifier, side_name


def validate_cut_ids(cuts):
    if not isinstance(cuts, list) or not cuts:
        raise ApiError(422, 'empty_or_invalid_cuts')
    validated = []
    seen = set()
    for cut in cuts:
        if not isinstance(cut, dict):
            raise ApiError(422, 'invalid_cut')
        step_id = identifier(cut.get('step_id'), 'step_id', 422)
        if step_id in seen:
            raise ApiError(422, 'duplicate_step_id', step_id=step_id)
        seen.add(step_id)
        validated.append({'step_id': step_id, 'side': side_name(cut.get('side'), 422),
                          'frame_id': identifier(cut.get('frame_id'), 'frame_id', 422)})
    return tuple(validated)


def save_draft_revision(frames, revisions, body):
    draft_id = identifier(body.get('draft_id'), 'draft_id', 422)
    revision_id = identifier(body.get('revision_id'), 'revision_id', 422)
    bounds = parse_bounds(body.get('bounds'))
    initial = parse_initial_references(body.get('initial'))
    cuts = validate_cut_ids(body.get('cuts'))
    stored = revisions.find(revision_id)
    if stored is not None:
        if stored.references() != (draft_id, initial, bounds, cuts):
            raise ApiError(409, 'revision_conflict', revision_id=revision_id)
        return stored
    initial_frames = resolve_initial_frames(frames, initial)
    targets = resolve_cut_targets(frames, cuts)
    frozen_cuts = tuple(DraftCut(cut['step_id'], target)
                        for cut, target in zip(cuts, targets, strict=True))
    return revisions.insert(DraftRevision(draft_id, revision_id, initial_frames, bounds, frozen_cuts))
