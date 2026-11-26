from festival_http import ApiError, SIDES, identifier


def parse_initial_references(initial):
    if not isinstance(initial, dict) or set(initial) != set(SIDES):
        raise ApiError(422, 'invalid_initial_frames')
    return {side: identifier(initial[side], 'initial_frame', 422) for side in SIDES}


def frame_on_side(frames, frame_id, side):
    frame = frames.get(frame_id)
    if frame.side != side:
        raise ApiError(422, 'frame_on_wrong_screen', frame_id=frame_id, side=side)
    return frame


def resolve_initial_frames(frames, initial):
    return {side: frame_on_side(frames, initial[side], side) for side in SIDES}


def resolve_cut_targets(frames, cuts):
    return tuple(frame_on_side(frames, cut['frame_id'], cut['side']) for cut in cuts)
