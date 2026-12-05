import unittest

from mail_report import Section, parse_report, render_html


class MailReportHtmlTests(unittest.TestCase):

    def test_read_only_inven_check_does_not_present_zero_filled_rewards_as_real(self):
        markdown = """### 연결 검사 성공 | 인벤 출석·마블

**결과: 연결 검사 성공. 출석 보상·주사위·쪽지 읽음 처리는 하지 않았습니다.**

#### 인벤 레벨·경험치
- **현재 레벨:** Lv68
- **현재 경험치:** 106,431 / 107,001 (88%) · 다음 레벨까지 570 EXP

#### 처리 결과
- **로그인:** 로그인 성공; 본인 닉네임 확인 완료
- **출석:** 점검 모드: 도장 클릭 안 함
- **마블:** 점검 모드: 무료 6회·추가 2회 남음; 실행 안 함
- **보상 쪽지:** 점검 모드: 오늘 출석 쪽지 0통 안읽음; 읽음 처리 안 함
- **주사위:** 무료 0회 / 추가 0회

#### 오늘 마블 누적
- 오늘 합계: 경험치 0 · 베니 0 · 순이니 +0
"""
        sections, _ = parse_report(markdown)
        inven = sections[0]
        self.assertIn("마블: 점검 모드: 무료 6회·추가 2회 남음; 실행 안 함", inven.details)
        self.assertNotIn("주사위: 무료 0회 / 추가 0회", inven.details)
        self.assertFalse(any("오늘 합계:" in line for line in inven.details))

    def test_poe_paused_card_explains_pause_and_resume(self):
        markdown = """### POE1 필터 자동 갱신

**상태: 시즌 오프 · 자동 업데이트 일시 중지**

PoE1 시즌 종료에 따라 필터 원본 확인·다운로드·클라우드 전달을 건너뛰었습니다. 기존 PC 필터와 Google Drive 전달 파일은 변경하지 않았습니다.

**재개 방법:** GitHub 저장소 변수 `POE_FILTER_UPDATES_ENABLED`를 `true`로 변경하면 다음 일일 실행부터 자동 갱신이 재개됩니다.
"""
        sections, _ = parse_report(markdown)
        poe = sections[0]
        self.assertEqual(poe.status, "paused")
        self.assertTrue(any("시즌 종료" in line for line in poe.details))
        self.assertTrue(any("기존 PC 필터" in line for line in poe.details))
        self.assertTrue(any("재개 방법:" in line for line in poe.details))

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


    def test_expected_poe_pending_does_not_make_overall_report_need_attention(self):
        markdown = """### 인벤 출석·마블
- 출석: 완료

### WoW 백업
- PC 백업 성공

### POE1 필터 자동 갱신
- 상태: 필터 전달 완료 · PC 적용 확인 대기
- PC 적용: 적용 예정 · PC 동기화 및 설치 파일 검증 대기
- 다음 확인: PC가 켜지고 Drive 동기화가 끝난 뒤 자동 적용·검증됩니다.
"""
        sections, overall = parse_report(markdown)
        poe = next(section for section in sections if "필터" in section.title)
        self.assertEqual(poe.status, "pending")
        self.assertEqual(overall, "success")

    def test_actual_poe_error_still_marks_overall_as_warning(self):
        markdown = """### 인벤 출석·마블
- 출석: 완료

### POE1 필터 자동 갱신
- 상태: 확인 필요
- 오류: 다운로드 실패
"""
        sections, overall = parse_report(markdown)
        self.assertEqual(sections[-1].status, "warning")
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

    def test_cgv_api_outage_warns_without_failing_daily_tasks(self):
        markdown = """### 성공 | 인벤 출석·마블
- 출석: 완료

### WoW 백업
- PC 백업 성공

### CGV 예매 현황 · 어벤져스-둠스데이
- **상태:** CGV 응답 확인 실패 · 예매 미오픈으로 간주하지 않음
- **오류 유형:** CgvCheckError
- **오류 내용:** HTTP 403
"""
        sections, overall = parse_report(markdown)
        cgv = next(section for section in sections if "CGV" in section.title)
        self.assertEqual(cgv.status, "warning")
        self.assertEqual(overall, "warning")
        self.assertIn("미오픈으로 간주하지 않음", cgv.summary)

    def test_html_uses_consistent_korean_font_stack(self):
        result = render_html([], "success", None, None, "일일 점검 결과")
        self.assertIn("Noto Sans CJK KR", result)
        self.assertIn("Noto Sans KR", result)

    def test_html_fallback_does_not_require_inline_image_to_explain_next_step(self):
        result = render_html([], "warning", None, None, "일일 점검 결과")
        self.assertIn("alt=", result)
        self.assertIn("실행 로그", result)
        self.assertNotIn("<ul", result)


if __name__ == "__main__":
    unittest.main()
