import unittest

from core import StopRun, delta_logs


class MixedRewardTests(unittest.TestCase):
    def test_unknown_reward_cannot_be_hidden_by_known_reward(self):
        row = '[2026-11-04 08:00:00] 50경험치 획득 1아이템 획득'
        with self.assertRaises(StopRun) as caught:
            delta_logs(set(), {row})
        self.assertEqual(caught.exception.code, 'HISTORY_MISMATCH')
