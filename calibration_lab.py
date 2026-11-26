from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock

from demo import require_equal
from festival_http import ApiError, json_text
from tests.support import Rig


def calibration_sample():
    path = Path(__file__).resolve().parent / "samples" / "calibration.json"
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass
class RelayPause:
    reached: Event = field(default_factory=Event)
    resume: Event = field(default_factory=Event)
    response: tuple | None = None


class CalibrationRig(Rig):
    def __init__(self, root):
        super().__init__(root)
        self.reply_overrides = {}
        self._pauses = {}
        self._pause_lock = Lock()

    @contextmanager
    def pause_once(self, key, *, when="after"):
        if when not in ("before", "after"):
            raise ValueError("Expected before or after")
        slot = (key, when)
        pause = RelayPause()
        with self._pause_lock:
            if slot in self._pauses:
                raise ValueError("Relay pause already registered")
            self._pauses[slot] = pause
        try:
            yield pause
        finally:
            pause.resume.set()
            with self._pause_lock:
                if self._pauses.get(slot) is pause:
                    del self._pauses[slot]

    def _wait_at(self, key, when, response=None):
        with self._pause_lock:
            pause = self._pauses.pop((key, when), None)
        if pause is not None:
            pause.response = response
            pause.reached.set()
            if not pause.resume.wait(timeout=3):
                raise ApiError(503, "fixture_pause_expired")

    def forward(self, name, method, parts, body):
        key = (name, method, parts)
        self._wait_at(key, "before")
        status, value = super().forward(name, method, parts, body)
        if status == 200:
            value = self.reply_overrides.get(key, value)
        self._wait_at(key, "after", (status, value))
        return status, value


def verify_baseline(rig, sample):
    for frame in sample["frames"]:
        rig.call("console", "POST", ("frames",), frame)
    draft = sample["draft"]
    rig.call("console", "POST", ("drafts",), draft)
    preview = rig.call("console", "GET", ("previews", draft["revision_id"]))
    totals = [row["total"] for row in preview["rows"]]
    require_equal(totals, [10, 9, 9])
    require_equal(preview["first_violation"], 1)
    release_id = sample["release"]["release_id"]
    nominal_request = {"release_id": release_id, "revision_id": draft["revision_id"]}
    refusal = rig.call("console", "POST", ("releases",), nominal_request, status=422)
    require_equal(refusal["first_violation"], 1)
    rig.call("console", "GET", ("releases", release_id), status=404)

    control = dict(draft, revision_id="calibration-control", bounds=[9, 11])
    rig.call("console", "POST", ("drafts",), control)
    rig.call("console", "POST", ("releases",), dict(nominal_request, revision_id=control["revision_id"]))
    show_id = sample["show_id"]
    rig.install(show_id, release_id)
    require_equal(rig.display("left", show_id)["level"], 5)
    right_confirmation = ("right", "GET", ("screens", "right", "packages", show_id))
    with ThreadPoolExecutor(max_workers=1) as worker:
        with rig.pause_once(right_confirmation) as pause:
            opening = worker.submit(rig.open, show_id)
            if not pause.reached.wait(timeout=2):
                raise AssertionError("Open did not reach the right screen confirmation")
            status, confirmation = pause.response
            require_equal(status, 200)
            require_equal(confirmation, {"show_id": show_id, "release_id": release_id, "side": "right"})
            phase = rig.call("console", "GET", ("shows", show_id, "phase"))["phase"]
            require_equal(phase, "ready")
        require_equal(opening.result(timeout=5), {"show_id": show_id, "release_id": release_id})

    first_cut, second_cut = draft["cuts"]
    first_side, first_step = first_cut["side"], first_cut["step_id"]
    step_key = (first_side, "POST", ("screens", first_side, "fixed-steps"))
    rig.held.add(step_key)
    try:
        rig.step(first_side, show_id, first_step, status=503)
    finally:
        rig.held.remove(step_key)
    rig.reopen(first_side)
    first = rig.step(first_side, show_id, first_step)
    require_equal(first, rig.captured[step_key])
    second = rig.step(second_cut["side"], show_id, second_cut["step_id"], first)
    require_equal([first["level"], second["level"]], [4, 5])

    receipt_key = (first_side, "GET", ("screens", first_side, "fixed-steps", show_id, first_step))
    rig.reply_overrides[receipt_key] = dict(first, level=5)
    try:
        require_equal(rig.close(show_id, status=202)["missing"], [first_step])
        rig.report(show_id, status=404)
    finally:
        del rig.reply_overrides[receipt_key]
    report = rig.close(show_id)
    report_totals = [row["total"] for row in report["timeline"]]
    require_equal(report_totals, totals)
    require_equal([row["receipt"] for row in report["timeline"][1:]], [first, second])
    rig.reopen("console")
    require_equal(rig.report(show_id), report)
    return {"preview_totals": totals, "tight_release_status": 422, "phase_during_pause": phase,
            "right_confirmation": confirmation, "control_totals": report_totals}


def main():
    with TemporaryDirectory(prefix="festival-calibration-") as root, CalibrationRig(root) as rig:
        print(json_text(verify_baseline(rig, calibration_sample())))


if __name__ == "__main__":
    main()
