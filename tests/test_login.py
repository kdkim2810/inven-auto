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
                self.assertEqual(visits, [LOGIN, BASE + '/attendance/'])
                self.assertEqual(verified, [True])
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
