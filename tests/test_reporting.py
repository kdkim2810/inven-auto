import unittest
from unittest.mock import patch
from datetime import datetime
from reporting import GUIDES, base_report, failure, fallback, render
from main import record_error, Bot
from core import StopRun


class ReportingTests(unittest.TestCase):
    def test_every_error_has_specific_actionable_help(self):
        for code in GUIDES:
            with self.subTest(code=code):
                r = failure(base_report() | {'phase':'보상 내역 합계 읽기'}, code)
                text = render(r)
                self.assertIn('보상 내역 합계 읽기', text)
                self.assertIn('어떻게 해결하나요?', text)
                self.assertIn('1. ', text)
                self.assertIn(code, text)

    def test_raw_browser_exception_is_not_in_report(self):
        report = base_report() | {'phase':'아이디와 비밀번호 입력'}
        record_error(report, ValueError('password=DO_NOT_PRINT'))
        self.assertNotIn('DO_NOT_PRINT', render(report))
        self.assertEqual(report['failure']['code'], 'UI_CHANGED')

    def test_login_timeout_does_not_claim_wrong_password(self):
        report = base_report() | {'phase':'로그인 요청 및 인증 결과 확인'}
        record_error(report, StopRun('처리 결과 확인 시간이 초과되었습니다.', 'TIMEOUT'))
        self.assertEqual(report['failure']['code'], 'AUTH_FAILED')
        self.assertIn('단정하지', render(report))

    def test_workflow_failure_before_login(self):
        for step, code in [('install','INFRA_INSTALL'), ('checks','INFRA_TEST'), ('run','INFRA_RUN')]:
            r = fallback({step:'failure'})
            self.assertEqual(r['failure']['code'], code)
            self.assertEqual(r['free_rolls'], 0)
            self.assertIsNone(r['marble_net'])

    def test_partial_purchase_unknown_is_not_reported_as_zero(self):
        r = failure(base_report() | {'purchase_reserved':100, 'phase':'추가 주사위 보상 팝업 표시'}, 'PURCHASE_UNCERTAIN')
        text = render(r)
        self.assertIn('100이니', text)
        self.assertIn('확인 불가', text)
        self.assertNotIn('이니 +0', text)

    def test_original_error_survives_settlement_error(self):
        class Locator:
            def count(self): return 0
            def wait_for(self): pass
        class Page:
            def on(self, *args): pass
            def get_by_role(self, *args, **kwargs): return Locator()
            def locator(self, *args): return Locator()
        b = Bot(Page(), 'test')
        b.goto = lambda _: None
        b.counts = lambda: (1, 2)
        calls = []
        def logs(**kwargs):
            calls.append(1)
            if len(calls) > 1:
                raise StopRun('정산 오류', 'HISTORY_MISMATCH')
            return set()
        b.logs = logs
        def roll():
            b.report['phase'] = '무료 주사위 클릭 및 사용 결과 확인'
            raise StopRun('원래 오류', 'SITE_ERROR')
        b.roll = roll
        with patch("main.datetime") as clock:
            clock.now.return_value = datetime(2026, 10, 28, 8, 0)
            with self.assertRaisesRegex(StopRun, '원래 오류'):
                b.marble()
        self.assertEqual(b.report['phase'], '무료 주사위 클릭 및 사용 결과 확인')
        self.assertIn('정산', b.report['settlement_error'])


if __name__ == '__main__':
    unittest.main()
