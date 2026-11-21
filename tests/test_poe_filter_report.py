from datetime import datetime, timedelta, timezone
import unittest

from poe_filter_report import describe


NOW = datetime(2026, 11, 15, 0, tzinfo=timezone.utc)
CLOUD = {'status': 'ok', 'checked_at': NOW.isoformat(), 'source_version': '8.21.test', 'bundle_id': 'a' * 64}


class FilterReportTests(unittest.TestCase):
    def pc_record(self, **changes):
        value = {'status': 'ok', 'updater_version': 3, 'bundle_id': 'a' * 64,
                 'checked_at': NOW.isoformat(), 'installed_hashes': {
                     'Strict.filter': '1' * 64, 'Very Strict.filter': '2' * 64,
                     'Uber Strict.filter': '3' * 64, 'coldplay.mp3': '4' * 64}}
        value.update(changes)
        return value

    def test_prepared_or_missing_pc_is_not_reported_as_installed(self):
        self.assertIn('적용 확인 실패', describe(CLOUD, None, NOW, 'failure'))
        self.assertIn('적용 확인 실패', describe(CLOUD, self.pc_record(bundle_id='b' * 64), NOW, 'failure'))
        self.assertIn('검증 생략', describe(CLOUD, self.pc_record(status='error'), NOW, 'skipped'))

    def test_success_requires_pre_email_wait_and_exact_pc_record(self):
        self.assertIn('적용 확인 실패', describe(CLOUD, self.pc_record(), NOW, 'not_run'))
        self.assertIn('4개 파일 해시', describe(CLOUD, self.pc_record(), NOW, 'success'))
        self.assertIn('적용 확인 실패', describe(CLOUD, self.pc_record(updater_version=2), NOW, 'success'))
        self.assertIn('적용 확인 실패', describe(CLOUD, self.pc_record(installed_hashes={}), NOW, 'success'))
    def test_changed_stage_and_version_are_in_mail(self):
        text = describe({**CLOUD, 'changed': True, 'changed_levels': [3, 5],
                         'previous_source_version': '8.20.test'}, None, NOW)
        self.assertIn('Strict, Uber Strict 규칙 갱신', text)
        self.assertIn('8.20.test → 8.21.test', text)
        self.assertIn('없음 · 기존 필터 유지', describe({**CLOUD, 'changed': False}, None, NOW))

    def test_stale_pc_is_not_reported_as_current(self):
        self.assertIn('적용 확인 실패', describe(CLOUD, self.pc_record(
            checked_at=(NOW - timedelta(hours=3)).isoformat()), NOW, 'success'))

    def test_stale_failed_missing_and_future_checks(self):
        for cloud in (None, {'status': 'error'}, {**CLOUD, 'checked_at': 'invalid'},
                      {**CLOUD, 'checked_at': (NOW - timedelta(days=2)).isoformat()},
                      {**CLOUD, 'checked_at': (NOW + timedelta(days=1)).isoformat()}):
            self.assertNotIn('적용 확인 ·', describe(cloud, self.pc_record(), NOW, 'success'))


if __name__ == '__main__':
    unittest.main()
