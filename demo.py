import argparse
from tempfile import TemporaryDirectory

from festival_http import json_text
from tests.support import Rig, sample_data


def require_equal(actual, expected):
    if actual != expected:
        raise AssertionError(f'Expected {expected!r}, received {actual!r}')


def run_demo(directory):
    data = sample_data()
    draft = data['draft']
    show_id = data['show_id']
    expected_pairs = [[5, 5], [6, 5], [5, 5], [5, 6], [5, 5]]
    expected_totals = [10, 11, 10, 11, 10]
    with Rig(directory) as rig:
        release = rig.prepare()
        preview = rig.call('console', 'GET', ('previews', draft['revision_id']))
        pairs = [[row['left'], row['right']] for row in preview['rows']]
        preview_totals = [row['total'] for row in preview['rows']]
        require_equal(pairs, expected_pairs)
        require_equal(preview_totals, expected_totals)
        require_equal(preview['first_violation'], None)
        require_equal(release['preview']['rows'], preview['rows'])
        installed = rig.install(show_id, release['release_id'])
        require_equal(installed['readiness']['ready'], ['left', 'right'])
        opened = rig.open(show_id)
        expected_open = {'show_id': 'opening', 'release_id': 'courtyard-program'}
        require_equal(opened, expected_open)
        print('POINTWISE_SCENARIO ' + json_text({
            'case_id': 'v3', 'input': data,
            'expected': {'pairs': expected_pairs, 'totals': expected_totals, 'first_violation': None},
            'actual': {'pairs': pairs, 'totals': preview_totals, 'first_violation': preview['first_violation']},
            'downstream_expected': expected_open, 'downstream_actual': opened,
            'code_paths': ['proof/luminance.py', 'proof/releases.py', 'show/lifecycle.py'],
            'oracle': 'Hand-calculated pairs, closed bounds 9 to 11 and the release in the sample request.',
        }))
        receipts = rig.play(show_id, draft['cuts'])
        actual_frames = [receipt['frame_id'] for receipt in receipts]
        expected_frames = ['L6', 'L0', 'R6', 'R0']
        require_equal(actual_frames, expected_frames)
        report = rig.close(show_id)
        totals = [entry['total'] for entry in report['timeline']]
        require_equal(totals, expected_totals)
        require_equal([entry['receipt'] for entry in report['timeline'][1:]], receipts)
        rig.reopen('console')
        retrieved = rig.report(show_id)
        require_equal(retrieved, report)
        print('POINTWISE_SCENARIO ' + json_text({
            'case_id': 'v8.archive_replay', 'input': {'show_id': show_id, 'draft': draft},
            'expected': {'frames': expected_frames, 'totals': expected_totals},
            'actual': {'frames': actual_frames, 'totals': totals},
            'downstream_expected': report, 'downstream_actual': retrieved,
            'code_paths': ['screen/progression.py', 'report/timeline.py', 'report/archive.py'],
            'oracle': 'Hand-calculated fixed totals, formal step responses and exact readback of the first report.',
        }))
        print('固定散场报告 ' + json_text(retrieved))


def main():
    parser = argparse.ArgumentParser(description='Run the courtyard screening sample over local HTTP')
    parser.add_argument('--state', help='Keep the three sample databases in this directory')
    args = parser.parse_args()
    if args.state:
        run_demo(args.state)
    else:
        with TemporaryDirectory(prefix='festival-demo-') as directory:
            run_demo(directory)


if __name__ == '__main__':
    main()
