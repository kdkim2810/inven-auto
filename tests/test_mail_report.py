import unittest

from mail_report import Section, parse_report, render_html


class MailReportHtmlTests(unittest.TestCase):

    def test_happy_daenak_table_is_included_in_daily_report(self):
        markdown = """### 인벤 출석·마블
- 출석: 완료

#### 해피대낙 후기

| 항목 | 결과 |
|---|---|
| 결과 | ✅ 성공 |
| 로그인 | 성공 |
| 리뷰 등록 | 등록 성공 |
| 포인트 변동 | +50P |
| 적립 확인 | 50P 증가 확인 |

### WoW 백업
- 처리: 1,204개
"""
        sections, overall = parse_report(markdown)
        happy = next(section for section in sections if "해피대낙" in section.title)
        self.assertEqual(happy.status, "success")
        self.assertIn("로그인: 성공", happy.details)
        self.assertIn("포인트 변동: +50P", happy.details)
        self.assertEqual(len(sections), 3)

    def test_happy_daenak_failure_is_marked_as_warning_or_failure(self):
        markdown = """#### 해피대낙 후기

| 항목 | 결과 |
|---|---|
| 결과 | ⚠️ 확인 필요 |
| 리뷰 등록 | 등록 결과 불명 |
"""
        sections, overall = parse_report(markdown)
        self.assertEqual(sections[0].status, "warning")
        self.assertEqual(overall, "warning")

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
