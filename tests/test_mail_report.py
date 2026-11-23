import unittest

from mail_report import Section, render_html


class MailReportHtmlTests(unittest.TestCase):
    def test_html_shows_report_image_once_without_duplicate_report_cards(self):
        sections = [
            Section("인벤 출석·마블", "success", "출석·마블 및 보상 내역", ["출석: 완료"]),
            Section("WoW 백업", "success", "PC 백업 결과", ["처리: 1,204개"]),
        ]
        result = render_html(
            sections, "success", None, "https://example.com/run", "2026-11-24 일일 점검"
        )

        self.assertEqual(result.count('src="cid:daily-report"'), 1)
        self.assertEqual(result.count("<img "), 1)
        self.assertNotIn("01. 인벤 출석", result)
        self.assertNotIn("02. WoW 백업", result)
        self.assertIn("이미지가 표시되지 않으면", result)
        self.assertIn("https://example.com/run", result)

    def test_html_fallback_does_not_require_inline_image_to_explain_next_step(self):
        result = render_html([], "warning", None, None, "일일 점검 결과")
        self.assertIn("alt=", result)
        self.assertIn("실행 로그", result)
        self.assertNotIn("<ul", result)


if __name__ == "__main__":
    unittest.main()
