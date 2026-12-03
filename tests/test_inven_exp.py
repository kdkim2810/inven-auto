import unittest

from inven_exp import earned_between, forecast, normalize_history, parse_progress_text, record_day, should_skip_partial_first_day


class InvenExpTests(unittest.TestCase):
    def setUp(self):
        self.progress = {"level": 21, "current": 3314, "percent": 28, "total": 3601}

    def test_parse_inventory_card(self):
        self.assertEqual(
            parse_progress_text("Lv21", "EXP 3,314 (28%) / 3,601"),
            self.progress)

    def test_parse_live_member_inventory_profile_format(self):
        self.assertEqual(
            parse_progress_text("Lv68", "EXP 105,036 (60%) / 107,001"),
            {"level": 68, "current": 105036, "percent": 60, "total": 107001})

    def test_parse_rejects_incomplete_or_invalid_values(self):
        self.assertIsNone(parse_progress_text("Lv21", "EXP 3,314 / 3,601"))
        self.assertIsNone(parse_progress_text("Lv21", "EXP 4,000 (110%) / 3,601"))

    def test_same_level_delta(self):
        after = self.progress | {"current": 3400, "percent": 94}
        self.assertEqual(earned_between(self.progress, after), 86)

    def test_one_level_up_delta(self):
        after = {"level": 22, "current": 120, "percent": 5, "total": 4200}
        self.assertEqual(earned_between(self.progress, after), 407)

    def test_ambiguous_level_change_is_not_guessed(self):
        after = {"level": 23, "current": 120, "percent": 5, "total": 5000}
        self.assertIsNone(earned_between(self.progress, after))

    def test_history_aggregates_multiple_runs_same_day(self):
        history = {"days": []}
        record_day(history, "2026-11-28", 120)
        record_day(history, "2026-11-28", 80)
        self.assertEqual(history["days"], [
            {"date": "2026-11-28", "xp": 200, "measurements": 2}
        ])

    def test_malformed_cached_history_is_repaired_and_valid_days_preserved(self):
        history = {"days": [
            {"date": "2026-11-26", "xp": "100"},
            None,
            {"date": "not-a-date", "xp": 999},
            {"date": "2026-11-27", "xp": 200, "measurements": 2},
            {"date": "2026-11-26", "xp": 50, "measurements": 1},
        ]}
        self.assertEqual(normalize_history(history), {"days": [
            {"date": "2026-11-26", "xp": 150, "measurements": 2},
            {"date": "2026-11-27", "xp": 200, "measurements": 2},
        ]})

    def test_non_dictionary_or_non_list_history_is_safe(self):
        self.assertEqual(normalize_history(["legacy", "bad"]), {"days": []})
        self.assertEqual(normalize_history({"days": "corrupt"}), {"days": []})
        self.assertEqual(record_day(["legacy"], "2026-11-28", 20), {
            "days": [{"date": "2026-11-28", "xp": 20, "measurements": 1}]
        })

    def test_forecast_waits_for_three_measured_days(self):
        history = {"days": [
            {"date": "2026-11-26", "xp": 100},
            {"date": "2026-11-27", "xp": 200},
        ]}
        result = forecast(history, "2026-11-28", 900)
        self.assertEqual(result, {"days": 2, "average": None, "eta_days": None})

    def test_forecast_uses_reward_only_daily_average(self):
        history = {"days": [
            {"date": "2026-11-26", "xp": 100},
            {"date": "2026-11-27", "xp": 200},
            {"date": "2026-11-28", "xp": 300},
        ]}
        result = forecast(history, "2026-11-28", 900)
        self.assertEqual(result, {"days": 3, "average": 200.0, "eta_days": 5})

    def test_missing_measurement_is_not_recorded_as_zero(self):
        history = {"days": []}
        record_day(history, "2026-11-28", None)
        self.assertEqual(history["days"], [])


    def test_partial_first_day_is_excluded_but_full_morning_start_is_kept(self):
        self.assertFalse(should_skip_partial_first_day({"days": []}, 8))
        self.assertTrue(should_skip_partial_first_day({"days": []}, 20))
        self.assertFalse(should_skip_partial_first_day({"days": [{"date": "2026-11-27", "xp": 20}]}, 20))


if __name__ == "__main__":
    unittest.main()
