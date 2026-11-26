import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Barrier

from festival_http import database
from tests.support import Rig, sample_data


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(Rig(root))
        self.cuts = sample_data()['draft']['cuts']

    def test_v5_fixed_steps_and_lookup(self):
        self.rig.ready_show()
        receipts = self.rig.play('opening', self.cuts)
        self.assertEqual([(r['step_id'], r['side'], r['position'], r['frame_id'], r['level']) for r in receipts],
                         [('l-up', 'left', 1, 'L6', 6), ('l-down', 'left', 2, 'L0', 5),
                          ('r-up', 'right', 3, 'R6', 6), ('r-down', 'right', 4, 'R0', 5)])
        for receipt in receipts:
            self.assertEqual(receipt['release_id'], 'courtyard-program')
            self.assertEqual(receipt['show_id'], 'opening')
            self.assertEqual(self.rig.receipt(receipt['side'], 'opening', receipt['step_id']), receipt)
        for side, position in (('left', 2), ('right', 4)):
            display = self.rig.display(side, 'opening')
            self.assertEqual((display['position'], display['level']), (position, 5))
            self.assertEqual(self.rig.receipt_count(side, 'opening'), 2)

    def test_v5_before_open(self):
        release = self.rig.prepare()
        self.rig.install('opening', release['release_id'])
        initial = self.rig.display('left', 'opening')
        self.rig.step('left', 'opening', 'l-up', status=409)
        self.rig.receipt('left', 'opening', 'l-up', status=404)
        self.assertEqual(self.rig.display('left', 'opening'), initial)
        self.assertEqual(self.rig.receipt_count('left', 'opening'), 0)

    def test_v5_read_is_pure(self):
        self.rig.ready_show()
        previous = None
        for index, cut in enumerate(self.cuts, 1):
            side, step_id = cut['side'], cut['step_id']
            before = self.rig.display(side, 'opening')
            count = self.rig.receipt_count(side, 'opening')
            for _ in range(2):
                self.rig.receipt(side, 'opening', step_id, status=404)
            self.assertEqual(self.rig.display(side, 'opening'), before)
            self.assertEqual(self.rig.receipt_count(side, 'opening'), count)
            previous = self.rig.step(side, 'opening', step_id, previous)
            after = self.rig.display(side, 'opening')
            self.assertEqual(after['position'], index)
            for _ in range(2):
                self.assertEqual(self.rig.receipt(side, 'opening', step_id), previous)
            self.assertEqual(self.rig.display(side, 'opening'), after)
            self.assertEqual(self.rig.receipt_count(side, 'opening'), count + 1)

    def test_v6_other_show_receipt_cannot_unlock(self):
        opened = self.rig.ready_show()
        self.rig.ready_show('matinee', opened['release_id'])
        wrong = self.rig.play('matinee', self.cuts, count=2)[-1]
        valid = self.rig.play('opening', self.cuts, count=2)[-1]
        initial = self.rig.display('right', 'opening')
        self.rig.step('right', 'opening', 'r-up', wrong, status=409)
        self.rig.receipt('right', 'opening', 'r-up', status=404)
        self.assertEqual(self.rig.display('right', 'opening'), initial)
        self.assertEqual(self.rig.receipt_count('right', 'opening'), 0)
        receipt = self.rig.step('right', 'opening', 'r-up', valid)
        self.assertEqual((receipt['show_id'], receipt['position'], receipt['level']), ('opening', 3, 6))
        self.assertEqual(self.rig.receipt_count('right', 'opening'), 1)

    def test_v6_missing_predecessor(self):
        self.rig.ready_show()
        self.rig.step('left', 'opening', 'l-up')
        key = ('left', 'POST', ('screens', 'left', 'fixed-steps'))
        first = self.rig.receipt('left', 'opening', 'l-up')
        self.rig.held.add(key)
        self.rig.step('left', 'opening', 'l-down', first, status=503)
        self.rig.held.remove(key)
        before = self.rig.display('right', 'opening')
        self.assertEqual(self.rig.step('right', 'opening', 'r-up', status=202)['step_id'], 'l-down')
        self.rig.receipt('right', 'opening', 'r-up', status=404)
        self.assertEqual(self.rig.receipt_count('right', 'opening'), 0)
        self.assertEqual(self.rig.display('right', 'opening'), before)
        previous = self.rig.captured[key]
        self.assertEqual(self.rig.receipt('left', 'opening', 'l-down'), previous)
        self.assertEqual(self.rig.step('right', 'opening', 'r-up', previous)['frame_id'], 'R6')
        self.assertEqual(self.rig.receipt_count('right', 'opening'), 1)

    def test_v6_matching_fields_require_an_original(self):
        self.rig.ready_show()
        shaped = {'show_id': 'opening', 'release_id': 'courtyard-program', 'side': 'left',
                  'step_id': 'l-down', 'position': 2, 'frame_id': 'L0', 'level': 5}
        result = self.rig.step('right', 'opening', 'r-up', shaped, status=202)
        self.assertEqual(result['error'], 'previous_receipt_unavailable')
        self.assertEqual(self.rig.receipt_count('right', 'opening'), 0)

    def test_v7_withheld_reply_and_reopen(self):
        self.rig.ready_show()
        key = ('left', 'POST', ('screens', 'left', 'fixed-steps'))
        self.rig.held.add(key)
        self.rig.step('left', 'opening', 'l-up', status=503)
        self.rig.held.remove(key)
        original = self.rig.captured[key]
        self.assertEqual((original['position'], original['frame_id']), (1, 'L6'))
        self.rig.reopen('left')
        self.assertEqual(self.rig.step('left', 'opening', 'l-up'), original)
        self.assertEqual(self.rig.receipt('left', 'opening', 'l-up'), original)
        self.assertEqual(self.rig.receipt_count('left', 'opening'), 1)

    def test_v7_atomic_rollback(self):
        self.rig.ready_show()
        initial = self.rig.display('left', 'opening')
        with database(self.rig.db_path('left')) as db:
            db.execute('''CREATE TRIGGER refuse_receipt BEFORE INSERT ON display_receipts
                          BEGIN SELECT RAISE(ABORT, 'receipt write refused'); END''')
        failure = self.rig.step('left', 'opening', 'l-up', status=500)
        self.assertEqual(failure, {'error': 'storage_failure'})
        self.rig.reopen('left')
        self.assertEqual(self.rig.display('left', 'opening'), initial)
        self.rig.receipt('left', 'opening', 'l-up', status=404)
        self.assertEqual(self.rig.receipt_count('left', 'opening'), 0)
        with database(self.rig.db_path('left')) as db:
            db.execute('DROP TRIGGER refuse_receipt')
        receipt = self.rig.step('left', 'opening', 'l-up')
        self.assertEqual((receipt['position'], receipt['frame_id']), (1, 'L6'))
        self.assertEqual(self.rig.receipt_count('left', 'opening'), 1)

    def test_v7_replay_after_progress(self):
        self.rig.ready_show()
        key = ('left', 'POST', ('screens', 'left', 'fixed-steps'))
        self.rig.held.add(key)
        self.rig.step('left', 'opening', 'l-up', status=503)
        self.rig.held.remove(key)
        original = self.rig.receipt('left', 'opening', 'l-up')
        self.assertEqual(original, self.rig.captured[key])
        self.rig.step('left', 'opening', 'l-down', original)
        after = self.rig.display('left', 'opening')
        self.rig.reopen('left')
        self.assertEqual(self.rig.step('left', 'opening', 'l-up', {'unrelated': True}), original)
        self.assertEqual((after['frame_id'], after['position']), ('L0', 2))
        self.assertEqual(self.rig.display('left', 'opening'), after)
        self.assertEqual(self.rig.receipt_count('left', 'opening'), 2)

    def test_v7_concurrent_retries_share_first_receipt(self):
        self.rig.ready_show()
        barrier = Barrier(4, timeout=5)

        def submit():
            barrier.wait()
            return self.rig.step('left', 'opening', 'l-up')

        with ThreadPoolExecutor(max_workers=4) as workers:
            futures = [workers.submit(submit) for _ in range(4)]
            receipts = [future.result() for future in futures]
        self.assertTrue(all(receipt == receipts[0] for receipt in receipts))
        self.assertEqual(self.rig.receipt('left', 'opening', 'l-up'), receipts[0])
        self.assertEqual(self.rig.receipt_count('left', 'opening'), 1)
