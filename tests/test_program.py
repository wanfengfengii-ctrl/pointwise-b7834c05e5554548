import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory

from tests.support import Rig


class ProgramTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.rig = self.enterContext(Rig(root))
        self.data = self.rig.register_sample()

    def save(self, draft=None, status=200):
        return self.rig.call('console', 'POST', ('drafts',), self.data['draft'] if draft is None else draft, status)

    def preview(self, revision_id='courtyard-v1', status=200):
        return self.rig.call('console', 'GET', ('previews', revision_id), status=status)

    def issue(self, release_id='courtyard-program', revision_id='courtyard-v1', status=200):
        return self.rig.call('console', 'POST', ('releases',),
                             {'release_id': release_id, 'revision_id': revision_id}, status)

    def create_successor(self):
        frame = {'frame_id': 'L7', 'side': 'left', 'level': 7}
        self.rig.call('console', 'POST', ('frames',), frame)
        successor = deepcopy(self.data['draft'])
        successor['revision_id'] = 'courtyard-v2'
        successor['cuts'][0]['frame_id'] = 'L7'
        return frame, self.save(successor)

    def test_v1_revision_keeps_original_levels(self):
        original = self.save()
        self.assertEqual(self.save(), original)
        old_preview = self.preview()
        _, successor = self.create_successor()
        self.assertEqual(original['cuts'][0]['frame']['level'], 6)
        self.assertEqual(successor['cuts'][0]['frame']['level'], 7)
        self.assertEqual(self.preview(), old_preview)
        self.assertEqual(self.preview('courtyard-v2')['rows'][1]['total'], 12)
        changed = deepcopy(self.data['draft'])
        changed['cuts'][0]['frame_id'] = 'L7'
        self.save(changed, status=409)
        self.assertEqual(self.rig.call('console', 'GET', ('drafts', 'courtyard-v1')), original)

    def test_v1_frame_validation(self):
        proposed = {'frame_id': 'filtered', 'side': 'left'}
        self.rig.call('console', 'POST', ('frames',), proposed, status=400)
        for value in (True, 6.5, None):
            with self.subTest(value=value):
                self.rig.call('console', 'POST', ('frames',), {**proposed, 'level': value}, status=400)
        self.rig.call('console', 'GET', ('frames', 'filtered'), status=404)
        valid = {**proposed, 'level': 2 ** 70}
        self.assertEqual(self.rig.call('console', 'POST', ('frames',), valid), valid)
        self.assertEqual(self.rig.call('console', 'POST', ('frames',), valid), valid)
        self.rig.call('console', 'POST', ('frames',), {**valid, 'level': 5}, status=409)
        self.assertEqual(self.rig.call('console', 'GET', ('frames', 'filtered')), valid)

    def test_v1_reopen_preserves_catalog(self):
        original = self.save()
        frame, successor = self.create_successor()
        before = [self.preview(), self.preview('courtyard-v2')]
        self.rig.reopen('console')
        self.assertEqual(self.rig.call('console', 'GET', ('frames', 'L7')), frame)
        self.assertEqual(self.rig.call('console', 'GET', ('drafts', 'courtyard-v1')), original)
        self.assertEqual(self.rig.call('console', 'GET', ('drafts', 'courtyard-v2')), successor)
        self.assertEqual([self.preview(), self.preview('courtyard-v2')], before)

    def test_v2_wrong_target_screen(self):
        self.save()
        old = self.preview()
        wrong = deepcopy(self.data['draft'])
        wrong['revision_id'] = 'wrong-screen'
        wrong['cuts'][2]['frame_id'] = 'L6'
        result = self.save(wrong, status=422)
        self.assertEqual(result['error'], 'frame_on_wrong_screen')
        self.preview('wrong-screen', status=404)
        self.assertEqual(self.preview(), old)

    def test_v2_initial_side(self):
        self.save()
        old = self.preview()
        wrong = {**self.data['draft'], 'revision_id': 'swapped', 'initial': {'left': 'R0', 'right': 'L0'}}
        self.save(wrong, status=422)
        self.preview('swapped', status=404)
        self.assertEqual(self.preview(), old)

    def test_v2_missing_frame(self):
        self.save()
        old = self.preview()
        wrong = deepcopy(self.data['draft'])
        wrong['revision_id'] = 'missing-frame'
        wrong['cuts'][-1]['frame_id'] = 'unknown'
        result = self.save(wrong, status=404)
        self.assertEqual(result['frame_id'], 'unknown')
        self.preview('missing-frame', status=404)
        self.assertEqual(self.preview(), old)

    def test_v2_invalid_draft_shape(self):
        draft = self.data['draft']
        invalid = ({'cuts': []}, {'bounds': [11, 9]}, {'bounds': [True, 11]},
                   {'initial': {'left': 'L0'}}, {'cuts': [draft['cuts'][0], draft['cuts'][0]]})
        for change in invalid:
            with self.subTest(change=change):
                self.save({**draft, **change}, status=422)
                self.preview(status=404)
        self.assertEqual(self.save()['revision_id'], draft['revision_id'])

    def test_v3_luminance_and_open(self):
        self.save()
        preview = self.preview()
        self.assertEqual([(row['left'], row['right'], row['total']) for row in preview['rows']],
                         [(5, 5, 10), (6, 5, 11), (5, 5, 10), (5, 6, 11), (5, 5, 10)])
        self.assertIsNone(preview['first_violation'])
        release = self.issue()
        self.assertEqual(release['preview']['rows'], preview['rows'])
        self.assertEqual([step['position'] for step in release['steps']], [1, 2, 3, 4])
        installed = self.rig.install('opening', release['release_id'])
        self.assertEqual(installed['readiness'], {'ready': ['left', 'right'], 'missing': []})
        opened = self.rig.open('opening')
        self.assertEqual(opened, {'show_id': 'opening', 'release_id': 'courtyard-program'})
        self.assertEqual(self.rig.open('opening'), opened)

    def test_v3_release_identity(self):
        self.save()
        base = self.issue()
        distinct = {**self.data['draft'], 'revision_id': 'short', 'cuts': self.data['draft']['cuts'][:2]}
        self.save(distinct)
        self.assertIsNone(self.preview('short')['first_violation'])
        self.assertEqual(self.issue(), base)
        self.issue(revision_id='short', status=409)
        self.assertEqual(self.issue(), base)
        self.assertEqual(self.rig.call('console', 'GET', ('releases', 'courtyard-program')), base)

    def test_v3_partial_install(self):
        self.save()
        release = self.issue()
        key = ('right', 'POST', ('screens', 'right', 'packages'))
        self.rig.blocked.add(key)
        pending = self.rig.install('opening', release['release_id'], status=202)
        self.assertEqual(pending['readiness'], {'ready': ['left'], 'missing': ['right']})
        left_path = ('screens', 'left', 'packages', 'opening')
        confirmation = self.rig.call('left', 'GET', left_path)
        original = self.rig.display('left', 'opening')
        self.assertEqual((original['frame_id'], original['level'], original['position']), ('L0', 5, 0))
        self.rig.open('opening', status=202)
        self.rig.install('opening', 'unrelated', status=409)
        self.rig.blocked.remove(key)
        self.rig.install('opening', release['release_id'])
        self.assertEqual(self.rig.call('left', 'GET', left_path), confirmation)
        self.assertEqual(self.rig.display('left', 'opening'), original)
        self.assertEqual(self.rig.open('opening')['release_id'], release['release_id'])
        self.rig.step('left', 'opening', 'l-up')
        live = self.rig.display('left', 'opening')
        self.rig.install('opening', release['release_id'])
        self.assertEqual(self.rig.display('left', 'opening'), live)

    def test_v3_ready_release_mismatch(self):
        self.save()
        release = self.issue()
        other = self.issue(release_id='other-program')
        self.rig.install('opening', release['release_id'])
        self.rig.install('other-show', other['release_id'])
        key = ('right', 'GET', ('screens', 'right', 'packages', 'opening'))
        other_path = ('screens', 'right', 'packages', 'other-show')
        self.assertEqual(self.rig.call('right', 'GET', other_path)['release_id'], 'other-program')
        self.rig.redirects[key] = other_path
        result = self.rig.open('opening', status=409)
        self.assertEqual(result, {'error': 'install_confirmation_mismatch', 'side': 'right'})
        phase = self.rig.call('console', 'GET', ('shows', 'opening', 'phase'))
        self.assertEqual(phase['phase'], 'ready')
        self.rig.step('left', 'opening', 'l-up', status=409)
        del self.rig.redirects[key]
        self.assertEqual(self.rig.open('opening')['release_id'], release['release_id'])

    def test_v4_overbright_cannot_issue(self):
        self.save()
        cuts = self.data['draft']['cuts']
        self.save({**self.data['draft'], 'revision_id': 'overbright', 'cuts': [cuts[i] for i in (0, 2, 1, 3)]})
        preview = self.preview('overbright')
        self.assertEqual(preview['first_violation'], 2)
        self.assertEqual(preview['rows'][2], {'position': 2, 'step_id': 'r-up', 'left': 6, 'right': 6, 'total': 12})
        self.assertEqual(self.issue(revision_id='overbright', status=422)['first_violation'], 2)
        self.rig.call('console', 'GET', ('releases', 'courtyard-program'), status=404)
        self.assertEqual(self.issue()['revision_id'], 'courtyard-v1')

    def test_v4_initial_limit_counts_even_if_first_step_recovers(self):
        draft = {**self.data['draft'], 'initial': {'left': 'L6', 'right': 'R6'},
                 'cuts': [self.data['draft']['cuts'][1], self.data['draft']['cuts'][3]]}
        self.save(draft)
        preview = self.preview()
        self.assertEqual([row['total'] for row in preview['rows']], [12, 11, 10])
        self.assertEqual(preview['first_violation'], 0)
        self.assertEqual(self.issue(status=422)['first_violation'], 0)
        self.rig.call('console', 'GET', ('releases', 'courtyard-program'), status=404)
