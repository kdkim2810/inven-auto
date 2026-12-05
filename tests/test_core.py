import unittest
from core import Budget, StopRun, delta_logs, parse_counts, parse_reward, purchase_price


class CoreTests(unittest.TestCase):
    def test_purchase_cost_is_subtracted_and_old_rows_excluded(self):
        old = {'[2026-10-28 08:08:42] [주사위 사용: 5] 150이니 획득'}
        new = old | {
            '[2026-10-28 08:19:56] [주사위 구매]',
            '[2026-10-28 08:19:56] [주사위 사용: 5] 200이니 획득',
            '[2026-10-28 08:21:34] [주사위 구매]',
            '[2026-10-28 08:21:34] [주사위 사용: 3] 100이니 획득',
        }
        r, purchases, _ = delta_logs(old, new)
        self.assertEqual(r.ini - purchases * 100, 100)
        self.assertEqual(r.xp, 0)

    def test_repeated_run_has_zero_delta(self):
        rows = {'[2026-10-28 08:10:24] [1회 완주] 1베니 획득'}
        r, purchases, new = delta_logs(rows, rows)
        self.assertEqual((r.ini, r.beni, purchases, new), (0, 0, 0, []))

    def test_partial_failure_records_only_real_purchase(self):
        r, purchases, _ = delta_logs(set(), {
            '[2026-10-28 08:19:56] [주사위 구매]',
            '[2026-10-28 08:19:56] [주사위 사용: 5] 20경험치 획득',
        })
        self.assertEqual((r.xp, r.ini - 100 * purchases), (20, -100))

    def test_monthly_reset_is_not_negative_income(self):
        with self.assertRaises(StopRun):
            delta_logs({'[2026-10-31 08:00:00] 50경험치 획득'}, set())

    def test_budget_and_exact_confirmation(self):
        prompt = "주사위 1개를 '100이니'로 구매하실 수 있습니다.\n\n구매하시겠습니까?"
        self.assertEqual(purchase_price(prompt), 100)
        self.assertIsNone(purchase_price('100이니 경품에 응모하시겠습니까?'))
        b = Budget()
        b.reserve(100)
        b.reserve(100)
        with self.assertRaises(StopRun):
            b.reserve(100)
        with self.assertRaises(StopRun):
            Budget().reserve(101)

    def test_counts_and_rewards(self):
        self.assertEqual(parse_counts('무료: 0 개, 유료: 2 개'), (0, 2))
        with self.assertRaises(StopRun):
            parse_counts('무료: 6 개, 유료: 3 개')
        r = parse_reward('이번회차 획득 포인트: 50경험치,5베니,1,750이니')
        self.assertEqual((r.xp, r.beni, r.ini), (50, 5, 1750))


if __name__ == '__main__':
    unittest.main()
