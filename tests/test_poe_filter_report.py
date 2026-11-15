from datetime import datetime, timedelta, timezone
import unittest

from poe_filter_report import describe


NOW = datetime(2026, 11, 15, 0, tzinfo=timezone.utc)
CLOUD = {'status': 'ok', 'checked_at': NOW.isoformat(), 'source_version': '8.21.test', 'bundle_id': 'a' * 64}


class FilterReportTests(unittest.TestCase):
    def test_prepared_is_not_installed(self):
        self.assertIn('적용 확인 대기', describe(CLOUD, None, NOW))
        self.assertIn('적용 확인 대기', describe(CLOUD, {'status': 'ok', 'bundle_id': 'b' * 64}, NOW))
        self.assertIn('적용 확인 대기', describe(CLOUD, {'status': 'error', 'bundle_id': 'a' * 64}, NOW))

    def test_matching_pc_record_is_required(self):
        self.assertIn('적용 확인 ·', describe(CLOUD, {'status': 'ok', 'bundle_id': 'a' * 64}, NOW))

    def test_stale_failed_missing_and_future_checks(self):
        for cloud in (None, {'status': 'error'}, {**CLOUD, 'checked_at': 'invalid'},
                      {**CLOUD, 'checked_at': (NOW - timedelta(days=2)).isoformat()},
                      {**CLOUD, 'checked_at': (NOW + timedelta(days=1)).isoformat()}):
            self.assertNotIn('적용 확인 ·', describe(cloud, {'status': 'ok', 'bundle_id': 'a' * 64}, NOW))


if __name__ == '__main__':
    unittest.main()
