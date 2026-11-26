from datetime import datetime, timedelta, timezone
import unittest

from poe_filter_report import describe


NOW = datetime(2026, 11, 15, 0, tzinfo=timezone.utc)
CLOUD = {'status': 'ok', 'checked_at': NOW.isoformat(), 'source_version': '8.21.test', 'bundle_id': 'a' * 64,
         'file_hashes': {'Strict.filter': '1' * 64, 'Very Strict.filter': '2' * 64,
                         'Uber Strict.filter': '3' * 64, 'coldplay.mp3': '4' * 64},
         'delivery_cleanup_status': 'complete'}


class FilterReportTests(unittest.TestCase):
    def test_season_off_pause_report_is_explicit(self):
        from unittest.mock import patch
        from pathlib import Path
        import os
        import tempfile
        from poe_filter_report import main

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "notification-report.md"
            target.write_text("# Daily report" + chr(10), encoding="utf-8")
            with patch("poe_filter_report.Path", return_value=target), patch.dict(
                os.environ, {"POE_FILTER_UPDATES_ENABLED": "false"}
            ):
                main()
            text = target.read_text(encoding="utf-8")
            self.assertIn("시즌 오프 · 자동 업데이트 일시 중지", text)
            self.assertIn("기존 PC 필터와 Google Drive 전달 파일은 변경하지 않았습니다", text)
            self.assertIn("POE_FILTER_UPDATES_ENABLED", text)

    def pc_record(self, **changes):
        value = {'status': 'ok', 'updater_version': 3, 'bundle_id': 'a' * 64,
                 'checked_at': NOW.isoformat(), 'installed_hashes': {
                     'Strict.filter': '1' * 64, 'Very Strict.filter': '2' * 64,
                     'Uber Strict.filter': '3' * 64, 'coldplay.mp3': '4' * 64}}
        value.update(changes)
        return value

    def test_prepared_or_missing_pc_is_not_reported_as_installed(self):
        self.assertIn('적용 예정', describe(CLOUD, None, NOW))
        self.assertIn('적용 예정', describe(CLOUD, self.pc_record(bundle_id='b' * 64), NOW))
        self.assertIn('갱신 오류 기록', describe(CLOUD, self.pc_record(status='error'), NOW))

    def test_success_requires_pre_email_wait_and_exact_pc_record(self):
        self.assertIn('PC 적용 및 파일 검증 완료', describe(CLOUD, self.pc_record(), NOW))
        self.assertIn('적용 예정', describe(CLOUD, self.pc_record(updater_version=2), NOW))
        self.assertIn('적용 예정', describe(CLOUD, self.pc_record(installed_hashes={}), NOW))
        self.assertIn('적용 예정', describe(CLOUD, self.pc_record(installed_hashes={
            'Strict.filter': 'f' * 64, 'Very Strict.filter': '2' * 64,
            'Uber Strict.filter': '3' * 64, 'coldplay.mp3': '4' * 64}), NOW))
    def test_changed_stage_and_version_are_in_mail(self):
        text = describe({**CLOUD, 'changed': True, 'changed_levels': [3, 5],
                         'previous_source_version': '8.20.test'}, None, NOW)
        self.assertIn('Strict, Uber Strict 규칙 변경', text)
        self.assertIn('2026-11-15 09:00 (한국)', text)
        self.assertIn('Strict.filter, Uber Strict.filter', text)
        self.assertIn('8.20.test → 8.21.test', text)
        self.assertIn('없음 · 기존 필터 유지', describe({**CLOUD, 'changed': False}, None, NOW))

    def test_pc_hash_match_without_drive_cleanup_is_not_final_success(self):
        cloud = {**CLOUD, 'delivery_cleanup_status': 'pending'}
        text = describe(cloud, self.pc_record(), NOW)
        self.assertIn('PC 파일 검증 완료 · 전달 처리 대기', text)
        self.assertNotIn('상태: PC 적용 및 파일 검증 완료', text)

    def test_no_manual_revision_cleanup_is_final_when_drive_manages_retention(self):
        cloud = {**CLOUD, 'delivery_cleanup_status': 'not_required'}
        text = describe(cloud, self.pc_record(), NOW)
        self.assertIn('PC 적용 및 파일 검증 완료', text)
        self.assertIn('별도 백업·수동 버전 삭제 없이 Google Drive 자동 버전 관리 사용', text)

    def test_report_has_clear_status_and_two_column_summary(self):
        text = describe(CLOUD, self.pc_record(changed_files=3), NOW)
        self.assertIn('상태: PC 적용 및 파일 검증 완료', text)
        self.assertIn('| 확인 항목 | 결과 |', text)
        self.assertIn('실제 교체 파일', text)
        self.assertIn('다음 확인', text)

    def test_pending_pc_report_explains_when_application_happens(self):
        text = describe(CLOUD, None, NOW)
        self.assertIn('상태: 필터 전달 완료 · PC 적용 확인 대기', text)
        self.assertIn('PC가 켜지고 Drive 동기화가 끝난 뒤', text)

    def test_stale_pc_is_not_reported_as_current(self):
        self.assertIn('적용 예정', describe(CLOUD, self.pc_record(
            checked_at=(NOW - timedelta(hours=3)).isoformat()), NOW))

    def test_stale_failed_missing_and_future_checks(self):
        for cloud in (None, {'status': 'error'}, {**CLOUD, 'checked_at': 'invalid'},
                      {**CLOUD, 'checked_at': (NOW - timedelta(days=2)).isoformat()},
                      {**CLOUD, 'checked_at': (NOW + timedelta(days=1)).isoformat()}):
            self.assertNotIn('최종 성공', describe(cloud, self.pc_record(), NOW))


if __name__ == '__main__':
    unittest.main()
