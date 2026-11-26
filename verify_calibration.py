"""Joint verification entry required by CALIBRATION.md.

Runs the original project regression (``check_project.py``) and the calibrated-show
exercises (``calibration_lab.py`` plus the calibration unittest suite) and propagates
a non-zero exit code when anything fails.
"""
import subprocess
import sys


def run(argv):
    print(f'=== $ {" ".join(argv)} ===', flush=True)
    completed = subprocess.run(argv)
    if completed.returncode != 0:
        print(f'command failed ({completed.returncode}): {" ".join(argv)}', file=sys.stderr)
    return completed.returncode


def main():
    failures = 0
    failures += run([sys.executable, '-B', 'check_project.py'])
    failures += run([sys.executable, '-B', 'calibration_lab.py'])
    failures += run([sys.executable, '-B', '-m', 'unittest', 'tests.test_calibration', '-v'])
    if failures:
        print(f'JOINT VERIFICATION result=FAIL failed_commands={failures}')
        return 1
    print('JOINT VERIFICATION result=PASS')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
