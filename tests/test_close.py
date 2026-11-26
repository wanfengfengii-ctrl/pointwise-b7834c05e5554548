import unittest
from tempfile import TemporaryDirectory

from festival_http import database
from tests.support import Rig, sample_data


class CloseTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(Rig(root))
        self.cuts = sample_data()['draft']['cuts']

    def test_v8_early_close_then_archive(self):
        self.rig.ready_show()
        receipts = self.rig.play('opening', self.cuts, count=3)
        self.assertEqual(self.rig.close('opening', status=202)['missing'], ['r-down'])
        self.rig.report('opening', status=404)
        phase = self.rig.call('console', 'GET', ('shows', 'opening', 'phase'))
        self.assertEqual(phase['phase'], 'open')
        receipts.append(self.rig.step('right', 'opening', 'r-down', receipts[-1]))
        report = self.rig.close('opening')
        self.assertEqual([row['total'] for row in report['timeline']], [10, 11, 10, 11, 10])
        self.assertEqual([row['receipt'] for row in report['timeline'][1:]], receipts)
        self.rig.reopen('console')
        self.assertEqual(self.rig.report('opening'), report)

    def test_v8_unavailable_evidence(self):
        self.rig.ready_show()
        receipts = self.rig.play('opening', self.cuts)
        key = ('right', 'GET', ('screens', 'right', 'fixed-steps', 'opening', 'r-up'))
        self.rig.held.add(key)
        self.assertEqual(self.rig.close('opening', status=202)['missing'], ['r-up'])
        self.assertEqual(self.rig.captured[key], receipts[2])
        self.rig.report('opening', status=404)
        self.rig.held.remove(key)
        report = self.rig.close('opening')
        self.assertEqual([row['receipt'] for row in report['timeline'][1:]], receipts)

    def test_v8_receipt_order(self):
        data = self.rig.register_sample()
        cuts = [self.cuts[0], {'step_id': 'r-dim', 'side': 'right', 'frame_id': 'R4'},
                self.cuts[1], {'step_id': 'r-home', 'side': 'right', 'frame_id': 'R0'}]
        draft = {**data['draft'], 'revision_id': 'interleaved', 'cuts': cuts}
        self.rig.call('console', 'POST', ('drafts',), draft)
        self.rig.call('console', 'POST', ('releases',), {'release_id': 'interleaved', 'revision_id': 'interleaved'})
        self.rig.ready_show(release_id='interleaved')
        receipts = self.rig.play('opening', cuts)
        self.rig.responses.clear()
        report = self.rig.close('opening')
        response_order = [(name, parts[-1]) for ((name, method, parts), status) in self.rig.responses
                          if method == 'GET' and parts[2:3] == ('fixed-steps',) and status == 200]
        self.assertEqual(response_order, [('right', 'r-dim'), ('right', 'r-home'),
                                          ('left', 'l-up'), ('left', 'l-down')])
        timeline = report['timeline']
        self.assertEqual([(row['position'], row['left'], row['right'], row['total']) for row in timeline],
                         [(0, 5, 5, 10), (1, 6, 5, 11), (2, 6, 4, 10), (3, 5, 4, 9), (4, 5, 5, 10)])
        self.assertEqual([row['receipt'] for row in timeline[1:]], receipts)

    def test_v8_archive_replay(self):
        self.rig.ready_show()
        receipts = self.rig.play('opening', self.cuts)
        report = self.rig.close('opening')
        self.assertEqual((report['report_id'], report['show_id'], report['release_id']),
                         ('opening', 'opening', 'courtyard-program'))
        self.assertEqual([row['receipt'] for row in report['timeline'][1:]], receipts)
        self.assertEqual(self.rig.close('opening'), report)
        self.assertEqual(self.rig.report('opening'), report)
        self.rig.reopen('console')
        self.rig.stop('right')
        self.assertEqual(self.rig.report('opening'), report)
        self.assertEqual(self.rig.close('opening'), report)
        self.assertEqual(self.rig.step('left', 'opening', 'l-up'), receipts[0])
        phase = self.rig.call('console', 'GET', ('shows', 'opening', 'phase'))
        self.assertEqual(phase['phase'], 'closed')

    def test_v8_failed_finish_does_not_leave_a_report(self):
        self.rig.ready_show()
        receipts = self.rig.play('opening', self.cuts)
        with database(self.rig.db_path('console')) as db:
            db.execute('''CREATE TRIGGER refuse_finish BEFORE UPDATE OF phase ON shows
                          WHEN NEW.phase = 'closed'
                          BEGIN SELECT RAISE(ABORT, 'finish refused'); END''')
        self.rig.close('opening', status=500)
        self.rig.reopen('console')
        self.rig.report('opening', status=404)
        self.assertEqual(self.rig.call('console', 'GET', ('shows', 'opening', 'phase'))['phase'], 'open')
        with database(self.rig.db_path('console')) as db:
            db.execute('DROP TRIGGER refuse_finish')
        report = self.rig.close('opening')
        self.assertEqual([row['receipt'] for row in report['timeline'][1:]], receipts)
