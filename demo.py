import argparse
from copy import deepcopy
from tempfile import TemporaryDirectory

from calibration_data import calibration_sample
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


def run_calibration_demo(directory):
    sample = calibration_sample()
    draft = sample['draft']
    show_id = sample['show_id']
    release_id = sample['release']['release_id']
    with Rig(directory) as rig:
        # 1) Catalog the frames and save the draft; the nominal program violates bounds 10-11.
        for frame in sample['frames']:
            rig.call('console', 'POST', ('frames',), frame)
        rig.call('console', 'POST', ('drafts',), draft)
        nominal_preview = rig.call('console', 'GET', ('previews', draft['revision_id']))
        require_equal([row['total'] for row in nominal_preview['rows']], [10, 9, 9])
        require_equal(nominal_preview['first_violation'], 1)

        # 2) Enable the calibrated declarations on the owning screens.
        for side in ('left', 'right'):
            declaration = sample['release']['calibration'][side]
            require_equal(rig.enable_calibration(side, declaration), declaration)
            require_equal(rig.get_calibration(side), declaration)

        # 3) The no-common-mapping request is refused without consuming the release id.
        no_common = deepcopy(sample['release'])
        no_common['calibration']['left'] = sample['no_common_left']
        refusal = rig.call('console', 'POST', ('releases',), no_common, status=422)
        require_equal(refusal['error'], 'calibration_no_common_mapping')
        rig.call('console', 'GET', ('releases', release_id), status=404)

        # 4) Issue the calibrated release: left nominal 5 -> 6 for the whole show.
        release = rig.call('console', 'POST', ('releases',), sample['release'])
        require_equal(release['effective_levels'],
                      {'left': {'5': 6}, 'right': {'4': 4, '5': 5}})
        require_equal([(row['left'], row['right'], row['total'])
                       for row in release['preview']['rows']],
                      [(6, 5, 11), (6, 4, 10), (6, 4, 10)])
        print('POINTWISE_SCENARIO ' + json_text({
            'case_id': 'cal.issue', 'input': sample['release'],
            'expected': {'totals': [11, 10, 10], 'effective_levels': release['effective_levels']},
            'actual': {'totals': [row['total'] for row in release['preview']['rows']],
                       'effective_levels': release['effective_levels']},
            'code_paths': ['proof/calibration.py', 'proof/releases.py'],
            'oracle': 'Left nominal 5 maps to 6 on every row; right keeps 5 and 4; bounds 10-11.',
        }))

        # 5) Install, observe the handoff confirmations carrying the calibration versions, open.
        installed = rig.install(show_id, release['release_id'])
        require_equal(installed['readiness'], {'ready': ['left', 'right'], 'missing': []})
        for side, version in (('left', 'left-v1'), ('right', 'right-v1')):
            confirmation = rig.call(side, 'GET', ('screens', side, 'packages', show_id))
            require_equal(confirmation['calibration_version'], version)
        # A newly enabled version voids the old installation before opening.
        rig.enable_calibration('left', sample['changes']['left'])
        mismatch = rig.open(show_id, status=409)
        require_equal(mismatch['error'], 'calibration_version_mismatch')
        rig.enable_calibration('left', sample['release']['calibration']['left'])
        opened = rig.open(show_id)
        require_equal(opened, {'show_id': show_id, 'release_id': release['release_id']})
        # Once open, the calibration is locked until close.
        locked = rig.enable_calibration('left', sample['changes']['left'], status=409)
        require_equal(locked['error'], 'calibration_locked_by_open_show')

        # 6) Play the fixed steps at effective levels; receipts note the calibration version.
        receipts = []
        previous = None
        for cut in draft['cuts']:
            previous = rig.step(cut['side'], show_id, cut['step_id'], previous)
            receipts.append(previous)
        require_equal([(r['level'], r['calibration_version']) for r in receipts],
                      [(4, 'right-v1'), (6, 'left-v1')])
        require_equal(rig.display('left', show_id)['calibration_version'], 'left-v1')

        # 7) Close with version-aware evidence, then read the archive back by show id.
        report = rig.close(show_id)
        require_equal(report['calibration_versions'], {'left': 'left-v1', 'right': 'right-v1'})
        require_equal([row['total'] for row in report['timeline']], [11, 10, 10])
        rig.reopen('console')
        retrieved = rig.report(show_id)
        require_equal(retrieved, report)
        print('POINTWISE_SCENARIO ' + json_text({
            'case_id': 'cal.archive_replay',
            'input': {'show_id': show_id, 'draft': draft},
            'expected': {'totals': [11, 10, 10],
                         'calibration_versions': {'left': 'left-v1', 'right': 'right-v1'}},
            'actual': {'totals': [row['total'] for row in retrieved['timeline']],
                       'calibration_versions': retrieved['calibration_versions']},
            'downstream_expected': report, 'downstream_actual': retrieved,
            'code_paths': ['screen/progression.py', 'report/closing.py', 'report/archive.py'],
            'oracle': 'Effective levels, version-tagged first receipts and exact report readback.',
        }))
        print('校准散场报告 ' + json_text(retrieved))


def main():
    parser = argparse.ArgumentParser(description='Run the courtyard screening sample over local HTTP')
    parser.add_argument('--state', help='Keep the three sample databases in this directory')
    args = parser.parse_args()
    if args.state:
        run_demo(args.state)
    else:
        with TemporaryDirectory(prefix='festival-demo-') as directory:
            run_demo(directory)
    # The calibrated demo drives version switches and a full open/close cycle, so it always
    # uses a fresh state directory to remain replay-safe alongside the persisted V1 state.
    with TemporaryDirectory(prefix='festival-calibration-demo-') as directory:
        run_calibration_demo(directory)


if __name__ == '__main__':
    main()
