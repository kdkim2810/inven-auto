import unittest

from reporting import render


class InvenExperienceReportTests(unittest.TestCase):
    def test_current_level_and_daily_reward_forecast_are_rendered(self):
        report = {
            "status": "completed",
            "started_at": "2026-11-28T08:00:00+09:00",
            "experience_progress": {
                "level": 21,
                "current": 3314,
                "total": 3601,
                "percent": 28,
                "earned_run": 180,
                "earned_today": 250,
                "average_days": 3,
                "average_daily": 200.0,
                "eta_days": 2,
            },
        }
        body = render(report)
        self.assertIn("Lv21", body)
        self.assertIn("3,314 / 3,601 (28%)", body)
        self.assertIn("이번 자동화 획득 경험치:** 180 EXP", body)
        self.assertIn("오늘 로그인·마블 누적:** 250 EXP", body)
        self.assertIn("다음 레벨 예상 2일", body)

    def test_missing_progress_is_not_fabricated(self):
        report = {
            "status": "completed",
            "started_at": "2026-11-28T08:00:00+09:00",
            "experience_progress_status": "인벤 프로필의 레벨·경험치 영역을 확인하지 못함",
        }
        body = render(report)
        self.assertIn("인벤 레벨·경험치", body)
        self.assertIn("영역을 확인하지 못함", body)
        self.assertNotIn("Lv0", body)


if __name__ == "__main__":
    unittest.main()
