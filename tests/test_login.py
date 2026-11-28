"""Regression: login reward/member pages must not imply authentication failure."""
import os
import unittest
from unittest.mock import patch
from main import Bot, BASE, LOGIN
from core import StopRun


class Page:
    def __init__(self):
        self.url = LOGIN
        self.submissions = 0
    def on(self, *args): pass
    def locator(self, selector):
        page = self
        class Field:
            def fill(self, value): pass
            def click(self): page.submissions += 1
            def is_visible(self): return True
        return Field()


class LoginTests(unittest.TestCase):
    @patch.dict(os.environ, {'INVEN_ID':'fixture', 'INVEN_PASSWORD':'fixture'})
    def test_member_page_or_stalled_redirect_requires_positive_account(self):
        for timeout in (False, True):
            with self.subTest(timeout=timeout):
                page = Page()
                bot = Bot(page, 'fixture', check_only=True)
                visits = []
                bot.goto = visits.append
                verified = []
                bot.account_check = lambda: verified.append(True)
                def wait(predicate, seconds):
                    if timeout:
                        raise StopRun('fixture timeout', 'TIMEOUT')
                    page.url = 'https://member.inven.co.kr/user/reward'
                    self.assertTrue(predicate())
                bot.wait = wait
                bot.login()
                self.assertEqual(page.submissions, 1)
                self.assertEqual(visits, [LOGIN, BASE + '/attendance/', 'https://www.inven.co.kr/attendance/'])
                self.assertEqual(verified, [True, True])
                self.assertIn('로그인 성공', bot.report['login'])

    @patch.dict(os.environ, {'INVEN_ID':'fixture', 'INVEN_PASSWORD':'fixture'})
    def test_unverified_account_cannot_be_reported_as_success(self):
        page = Page()
        bot = Bot(page, 'fixture')
        bot.goto = lambda _: None
        def timeout(*args): raise StopRun('fixture timeout', 'TIMEOUT')
        bot.wait = timeout
        bot.account_check = timeout
        with self.assertRaises(StopRun) as caught:
            bot.login()
        self.assertEqual(caught.exception.code, 'AUTH_FAILED')
        self.assertEqual(page.submissions, 1)
        self.assertEqual(bot.report['login'], '시작 전')

    @patch.dict(os.environ, {'INVEN_ID':'fixture', 'INVEN_PASSWORD':'fixture'})
    def test_security_error_is_not_swallowed_by_redirect_fallback(self):
        page = Page()
        bot = Bot(page, 'fixture')
        visits = []
        bot.goto = visits.append
        def blocked(*args): raise StopRun('fixture security error', 'SITE_BLOCKED')
        bot.wait = blocked
        with self.assertRaises(StopRun) as caught: bot.login()
        self.assertEqual(caught.exception.code, 'SITE_BLOCKED')
        self.assertEqual(visits, [LOGIN])
        self.assertEqual(page.submissions, 1)


class AttendanceNoteTests(unittest.TestCase):
    def test_only_today_official_attendance_notes_are_allowed(self):
        from main import attendance_note_id
        good = ('[인벤 출석체크] 이니 포인트를 획득하셨습니다.', '관리자', '10-30 08:01:40', 'javascript:viewNote(123);', '10-30')
        self.assertEqual(attendance_note_id(*good), '123')
        for index, value in [(0,'[관리자] 투표에 참여하여 포인트가 지급되었습니다..'), (0,good[0] + ' 다른 안내'), (1,'다른사람'), (2,'10-29 08:01:40'), (3,'javascript:deleteNote(123);')]:
            with self.subTest(index=index, value=value):
                changed = list(good)
                changed[index] = value
                self.assertIsNone(attendance_note_id(*changed))

    def test_note_failure_reports_completed_rewards_without_raw_content(self):
        from main import record_error
        from reporting import base_report, render
        report = base_report() | {'phase':'출석 보상 쪽지 읽음 확인', 'attendance':'출석 완료', 'marble':'완료'}
        record_error(report, ValueError('PRIVATE_NOTE_BODY'))
        self.assertEqual(report['failure']['code'], 'NOTES_READ')
        text = render(report)
        self.assertNotIn('PRIVATE_NOTE_BODY', text)
        self.assertIn('출석 완료', text)
        self.assertIn('쪽지', text)
