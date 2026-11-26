import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from tempfile import TemporaryDirectory

from calibration_lab import CalibrationRig


class CalibrationReleaseTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(CalibrationRig(root))
        self.sample = self.rig.calibration_sample_setup()
        self.release_body = self.sample['release']

    def issue(self, body=None, status=200):
        return self.rig.issue_calibrated_release(self.sample, body, status)

    def test_calibrated_release_maps_levels_for_the_whole_show(self):
        release = self.issue()
        self.assertEqual(release['effective_levels'], {'left': {'5': 6},
                                                        'right': {'4': 4, '5': 5}})
        self.assertEqual(release['calibration'], self.release_body['calibration'])
        rows = release['preview']['rows']
        self.assertEqual([(row['left'], row['right'], row['total']) for row in rows],
                         [(6, 5, 11), (6, 4, 10), (6, 4, 10)])
        self.assertIsNone(release['preview']['first_violation'])
        steps = {(step['step_id']): step['level'] for step in release['steps']}
        self.assertEqual(steps, {'right-down': 4, 'left-hold': 6})
        self.assertEqual(release['initial'], {
            'left': {'frame_id': 'L5', 'side': 'left', 'level': 6},
            'right': {'frame_id': 'R5', 'side': 'right', 'level': 5}})
        # The fixed package reads back identically.
        self.assertEqual(self.rig.call('console', 'GET', ('releases', release['release_id'])), release)

    def test_release_without_calibration_keeps_v1_path(self):
        body = {'release_id': 'plain-program', 'revision_id': self.sample['draft']['revision_id']}
        # Nominal levels violate the tight bounds, so the V1 path refuses.
        refusal = self.rig.call('console', 'POST', ('releases',), body, status=422)
        self.assertEqual(refusal['first_violation'], 1)
        self.rig.call('console', 'GET', ('releases', 'plain-program'), status=404)

    def test_no_common_mapping_refuses_without_consuming_release_id(self):
        body = deepcopy(self.release_body)
        body['calibration']['left'] = self.sample['no_common_left']
        refusal = self.issue(body, status=422)
        self.assertEqual(refusal['error'], 'calibration_no_common_mapping')
        self.rig.call('console', 'GET', ('releases', self.release_body['release_id']), status=404)
        # The same release id can then carry a legal solution.
        legal = self.issue()
        self.assertEqual(legal['effective_levels']['left'], {'5': 6})

    def test_missing_candidate_refuses(self):
        body = deepcopy(self.release_body)
        body['calibration']['right'] = {'version': 'right-gap', 'levels': {'5': [5]}}
        refusal = self.issue(body, status=422)
        self.assertEqual(refusal['error'], 'calibration_missing_candidates')
        self.assertEqual(refusal['side'], 'right')
        self.assertEqual(refusal['nominal'], '4')

    def test_same_id_same_parameters_replays_first_result(self):
        first = self.issue()
        self.assertEqual(self.issue(), first)
        changed = deepcopy(self.release_body)
        changed['calibration']['left'] = self.sample['changes']['left']
        self.issue(changed, status=409)
        self.assertEqual(self.issue(), first)

    def test_malformed_calibration_returns_400(self):
        base = deepcopy(self.release_body)
        bad_bodies = [
            {'left': self.release_body['calibration']['left']},
            {**base['calibration'], 'middle': {}},
        ]
        for calibration in bad_bodies:
            with self.subTest(calibration=calibration):
                self.rig.call('console', 'POST', ('releases',),
                              {**base, 'calibration': calibration}, status=400)
        bad_declarations = [
            {'version': 'x', 'levels': {}},
            {'version': 'x', 'levels': {'5': []}},
            {'version': 'x', 'levels': {'5': [5, 5]}},
            {'version': 'x', 'levels': {'5': [True]}},
            {'version': 'x', 'levels': {'05': [5]}},
            {'version': '  ', 'levels': {'5': [5]}},
        ]
        for declaration in bad_declarations:
            with self.subTest(declaration=declaration):
                body = deepcopy(self.release_body)
                body['calibration']['left'] = declaration
                self.issue(body, status=400)

    def test_screen_rejects_conflicting_table_for_same_version(self):
        declaration = self.release_body['calibration']['left']
        self.assertEqual(self.rig.enable_calibration('left', declaration), declaration)
        self.assertEqual(self.rig.get_calibration('left'), declaration)
        # Re-posting the same declaration is idempotent.
        self.assertEqual(self.rig.enable_calibration('left', declaration), declaration)
        conflict = {'version': declaration['version'], 'levels': {'5': [5]}}
        result = self.rig.enable_calibration('left', conflict, status=409)
        self.assertEqual(result['error'], 'calibration_version_conflict')
        # The fixed table stays in force.
        self.assertEqual(self.rig.get_calibration('left'), declaration)
        self.rig.get_calibration('right', status=404)


class CalibrationLifecycleTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(CalibrationRig(root))
        self.sample = self.rig.calibration_sample_setup()
        self.show_id = self.sample['show_id']
        self.release_id = self.sample['release']['release_id']

    def prepare(self):
        self.rig.enable_sample_calibration(self.sample)
        release = self.rig.issue_calibrated_release(self.sample)
        self.rig.install(self.show_id, self.release_id)
        return release

    def test_install_without_matching_enabled_declaration_is_rejected(self):
        self.rig.enable_calibration('left', self.sample['release']['calibration']['left'])
        self.rig.issue_calibrated_release(self.sample)
        # Right screen has no enabled declaration.
        result = self.rig.install(self.show_id, self.release_id, status=409)
        self.assertEqual(result['error'], 'calibration_not_enabled')
        self.rig.enable_calibration('right', self.sample['release']['calibration']['right'])
        installed = self.rig.install(self.show_id, self.release_id)
        self.assertEqual(installed['readiness'], {'ready': ['left', 'right'], 'missing': []})
        confirmations = {
            side: self.rig.call(side, 'GET', ('screens', side, 'packages', self.show_id))
            for side in ('left', 'right')}
        self.assertEqual(confirmations['left']['calibration_version'], 'left-v1')
        self.assertEqual(confirmations['right']['calibration_version'], 'right-v1')

    def test_new_version_before_open_voids_the_old_installation(self):
        self.prepare()
        # A new left declaration is enabled while the old package is still installed.
        self.rig.enable_calibration('left', self.sample['changes']['left'])
        result = self.rig.open(self.show_id, status=409)
        self.assertEqual(result['error'], 'calibration_version_mismatch')
        self.assertEqual(result['expected'], 'left-v1')
        self.assertEqual(result['enabled'], 'left-v2')
        phase = self.rig.call('console', 'GET', ('shows', self.show_id, 'phase'))
        self.assertEqual(phase['phase'], 'ready')

    def test_install_rejects_when_enabled_version_differs_from_release(self):
        self.rig.enable_sample_calibration(self.sample)
        self.rig.issue_calibrated_release(self.sample)
        # Right screen switches versions before the package is loaded.
        self.rig.enable_calibration('right', self.sample['changes']['right'])
        result = self.rig.install(self.show_id, self.release_id, status=409)
        self.assertEqual(result['error'], 'calibration_version_mismatch')
        self.assertEqual(result['side'], 'right')
        # The unaffected screen still recorded its partial installation.
        confirmation = self.rig.call('left', 'GET',
                                     ('screens', 'left', 'packages', self.show_id))
        self.assertEqual(confirmation['calibration_version'], 'left-v1')

    def test_open_show_locks_the_calibration_until_close(self):
        self.prepare()
        self.rig.open(self.show_id)
        result = self.rig.enable_calibration('left', self.sample['changes']['left'], status=409)
        self.assertEqual(result['error'], 'calibration_locked_by_open_show')
        # The committed declaration is untouched.
        self.assertEqual(self.rig.get_calibration('left')['version'], 'left-v1')

    def test_second_screen_failure_keeps_first_screen_adjustable(self):
        self.prepare()
        # Right screen switches to right-v2, whose table is identical but version differs.
        self.rig.enable_calibration('right', self.sample['changes']['right'])
        failure = self.rig.open(self.show_id, status=409)
        self.assertEqual(failure['error'], 'calibration_version_mismatch')
        self.assertEqual(failure['side'], 'right')
        # The left screen must remain fully adjustable after the failed opening.
        self.rig.enable_calibration('left', self.sample['changes']['left'])
        self.assertEqual(self.rig.get_calibration('left')['version'], 'left-v2')
        # Restore the original declarations so the original installation can open.
        self.rig.enable_calibration('left', self.sample['release']['calibration']['left'])
        self.rig.enable_calibration('right', self.sample['release']['calibration']['right'])
        opened = self.rig.open(self.show_id)
        self.assertEqual(opened, {'show_id': self.show_id, 'release_id': self.release_id})

    def test_replayed_open_returns_the_first_opening(self):
        self.prepare()
        opened = self.rig.open(self.show_id)
        self.assertEqual(self.rig.open(self.show_id), opened)


class CalibratedShowTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(CalibrationRig(root))
        self.sample = self.rig.calibration_sample_setup()
        self.show_id = self.sample['show_id']
        self.release_id = self.sample['release']['release_id']
        self.release = None

    def start_show(self):
        self.rig.enable_sample_calibration(self.sample)
        self.release = self.rig.issue_calibrated_release(self.sample)
        self.rig.install(self.show_id, self.release_id)
        self.rig.open(self.show_id)

    def test_effective_levels_flow_into_receipts_display_and_report(self):
        self.start_show()
        cuts = self.sample['draft']['cuts']
        first = self.rig.step('right', self.show_id, cuts[0]['step_id'])
        self.assertEqual(first['level'], 4)
        self.assertEqual(first['calibration_version'], 'right-v1')
        right_display = self.rig.display('right', self.show_id)
        self.assertEqual((right_display['level'], right_display['calibration_version']), (4, 'right-v1'))
        second = self.rig.step('left', self.show_id, cuts[1]['step_id'], first)
        self.assertEqual((second['level'], second['calibration_version']), (6, 'left-v1'))
        left_display = self.rig.display('left', self.show_id)
        self.assertEqual((left_display['level'], left_display['calibration_version']), (6, 'left-v1'))
        # Receipt lookup replays the stored first execution.
        self.assertEqual(self.rig.receipt('right', self.show_id, cuts[0]['step_id']), first)

        report = self.rig.close(self.show_id)
        self.assertEqual(report['calibration_versions'], {'left': 'left-v1', 'right': 'right-v1'})
        self.assertEqual([(row['left'], row['right'], row['total']) for row in report['timeline']],
                         [(6, 5, 11), (6, 4, 10), (6, 4, 10)])
        self.assertEqual([row['receipt'] for row in report['timeline'][1:]], [first, second])
        self.rig.reopen('console')
        self.assertEqual(self.rig.report(self.show_id), report)

    def test_close_waits_when_receipt_carries_the_wrong_version(self):
        self.start_show()
        cuts = self.sample['draft']['cuts']
        first = self.rig.step('right', self.show_id, cuts[0]['step_id'])
        self.rig.step('left', self.show_id, cuts[1]['step_id'], first)
        receipt_key = ('right', 'GET', ('screens', 'right', 'fixed-steps',
                                        self.show_id, cuts[0]['step_id']))
        forged = dict(first, calibration_version='right-v2')
        self.rig.reply_overrides[receipt_key] = forged
        try:
            pending = self.rig.close(self.show_id, status=202)
            self.assertEqual(pending['missing'], [cuts[0]['step_id']])
            self.rig.report(self.show_id, status=404)
        finally:
            del self.rig.reply_overrides[receipt_key]
        report = self.rig.close(self.show_id)
        self.assertEqual(report['calibration_versions'], {'left': 'left-v1', 'right': 'right-v1'})

    def test_recalibration_and_reopen_after_close_reads_back_history(self):
        self.start_show()
        cuts = self.sample['draft']['cuts']
        first = self.rig.step('right', self.show_id, cuts[0]['step_id'])
        self.rig.step('left', self.show_id, cuts[1]['step_id'], first)
        report = self.rig.close(self.show_id)
        # Once closed, the screens may be re-calibrated for a future show.
        self.rig.enable_calibration('left', self.sample['changes']['left'])
        self.rig.enable_calibration('right', self.sample['changes']['right'])
        self.rig.reopen('console')
        self.assertEqual(self.rig.report(self.show_id), report)
        phase = self.rig.call('console', 'GET', ('shows', self.show_id, 'phase'))
        self.assertEqual(phase['phase'], 'closed')

    def test_open_pending_during_interleaved_adjustment_can_retry(self):
        self.rig.enable_sample_calibration(self.sample)
        self.rig.issue_calibrated_release(self.sample)
        self.rig.install(self.show_id, self.release_id)
        confirmation = ('right', 'GET', ('screens', 'right', 'packages', self.show_id))
        with ThreadPoolExecutor(max_workers=1) as worker:
            with self.rig.pause_once(confirmation, when='before') as pause:
                opening = worker.submit(self.rig.open, self.show_id, 409)
                self.assertTrue(pause.reached.wait(timeout=2))
                # While the opening is pending, the right screen is re-calibrated.
                self.rig.enable_calibration('right', self.sample['changes']['right'])
            mismatch = opening.result(timeout=5)
        self.assertEqual(mismatch['error'], 'calibration_version_mismatch')
        # Communication recovers and the matching declaration makes the retry succeed.
        self.rig.enable_calibration('right', self.sample['release']['calibration']['right'])
        opened = self.rig.open(self.show_id)
        self.assertEqual(opened, {'show_id': self.show_id, 'release_id': self.release_id})


class CalibrationPersistenceTests(unittest.TestCase):
    def test_calibration_and_receipts_survive_screen_restart(self):
        root = self.enterContext(TemporaryDirectory())
        with CalibrationRig(root) as rig:
            sample = rig.calibration_sample_setup()
            rig.enable_sample_calibration(sample)
            release = rig.issue_calibrated_release(sample)
            show_id = sample['show_id']
            rig.install(show_id, release['release_id'])
            rig.open(show_id)
            first_cut = sample['draft']['cuts'][0]
            first = rig.step(first_cut['side'], show_id, first_cut['step_id'])
            rig.reopen('right')
            self.assertEqual(rig.get_calibration('right')['version'], 'right-v1')
            self.assertEqual(rig.receipt(first_cut['side'], show_id, first_cut['step_id']), first)
            self.assertEqual(rig.display('right', show_id)['calibration_version'], 'right-v1')

    def test_enable_waits_with_202_when_phase_cannot_be_verified(self):
        root = self.enterContext(TemporaryDirectory())
        with CalibrationRig(root) as rig:
            sample = rig.calibration_sample_setup()
            rig.enable_sample_calibration(sample)
            rig.issue_calibrated_release(sample)
            rig.install(sample['show_id'], sample['release']['release_id'])
            rig.stop('console')
            try:
                rig.enable_calibration('left', sample['changes']['left'], status=202)
                # The pending change must not have taken effect.
                rig.start('console')
                self.assertEqual(rig.get_calibration('left')['version'], 'left-v1')
            finally:
                if 'console' not in rig.nodes:
                    rig.start('console')
            # Once communication recovers, the adjustment succeeds.
            self.assertEqual(
                rig.enable_calibration('left', sample['changes']['left'])['version'], 'left-v2')

    def test_open_returns_202_when_a_screen_confirmation_is_unreachable(self):
        root = self.enterContext(TemporaryDirectory())
        with CalibrationRig(root) as rig:
            sample = rig.calibration_sample_setup()
            rig.enable_sample_calibration(sample)
            release = rig.issue_calibrated_release(sample)
            rig.install(sample['show_id'], release['release_id'])
            key = ('right', 'GET', ('screens', 'right', 'packages', sample['show_id']))
            rig.blocked.add(key)
            pending = rig.open(sample['show_id'], status=202)
            self.assertEqual(pending['error'], 'screens_not_ready')
            self.assertEqual(pending['readiness']['missing'], ['right'])
            rig.blocked.remove(key)
            opened = rig.open(sample['show_id'])
            self.assertEqual(opened['release_id'], release['release_id'])


class PlainShowUnchangedTests(unittest.TestCase):
    def test_v1_show_has_no_calibration_fields(self):
        root = self.enterContext(TemporaryDirectory())
        with CalibrationRig(root) as rig:
            rig.ready_show()
            cuts = rig.register_sample()['draft']['cuts']
            receipts = rig.play('opening', cuts)
            self.assertTrue(all(receipt['calibration_version'] is None for receipt in receipts))
            report = rig.close('opening')
            self.assertIsNone(report['calibration_versions'])
            confirmation = rig.call('left', 'GET', ('screens', 'left', 'packages', 'opening'))
            self.assertNotIn('calibration_version', confirmation)
            self.assertIsNone(rig.display('left', 'opening')['calibration_version'])


if __name__ == '__main__':
    unittest.main()
