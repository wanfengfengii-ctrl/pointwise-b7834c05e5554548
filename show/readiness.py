from dataclasses import dataclass

from festival_http import ApiError, SIDES
from show.enrollment import ShowEnrollment


@dataclass(frozen=True)
class ScreenReadiness:
    ready: tuple[str, ...]
    missing: tuple[str, ...]

    @property
    def complete(self):
        return not self.missing


def assess_readiness(enrollment: ShowEnrollment, confirmations):
    ready = []
    missing = []
    for side in SIDES:
        confirmation = confirmations.get(side)
        if confirmation is None:
            missing.append(side)
            continue
        expected = {'show_id': enrollment.show_id, 'release_id': enrollment.release_id, 'side': side}
        if confirmation != expected:
            raise ApiError(409, 'install_confirmation_mismatch', side=side)
        ready.append(side)
    return ScreenReadiness(tuple(ready), tuple(missing))
