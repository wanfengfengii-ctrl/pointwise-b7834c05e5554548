import json
from pathlib import Path


def calibration_sample():
    path = Path(__file__).resolve().parent / 'samples' / 'calibration.json'
    return json.loads(path.read_text(encoding='utf-8'))
