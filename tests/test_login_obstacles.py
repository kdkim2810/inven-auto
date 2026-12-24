"""States a retry cannot fix are named, logged and stop the scheduled retry.

All screens here are synthetic; the real Inven wording has not been captured.
"""
import contextlib
import io
import json
import os
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily_schedule as daily
from core import StopRun
from main import BASE, CAPTCHA_WIDGETS, LOGIN, Bot, log_failure
from mail_report import parse_report
from reporting import GUIDES, TERMINAL_CODES, base_report, failure, render


class Locator:
    def __init__(self, page, selector):
        self.page, self.selector = page, selector

    def fill(self, value):
        self.page.fills += 1

    def click(self):
        self.page.submissions += 1
        self.page.text = self.page.after_text
        self.page.captcha = self.page.captcha or self.page.after_captcha

    def is_visible(self):
        return '/mlogin' in self.page.url

    def inner_text(self, **kwargs):
        return self.page.text

    def count(self):
        if self.selector == CAPTCHA_WIDGETS:
            return int(self.page.captcha)
        if self.selector == 'input[type="password"]:visible':
            return self.page.password_fields
        return 0


class Page:
    def __init__(self, before='로그인', after='로그인', captcha=False, after_captcha=False,
                 password_fields=1, login_button=0):
        self.url = LOGIN
        self.text, self.after_text = before, after
        self.captcha, self.after_captcha = captcha, after_captcha
        self.password_fields = password_fields
        self.login_button = login_button
        self.fills = self.submissions = 0

    def on(self, *args): pass
    def wait_for_timeout(self, ms): pass
    def locator(self, selector): return Locator(self, selector)

    def get_by_role(self, *args, **kwargs):
        button = Locator(self, 'button')
        button.count = lambda: self.login_button
        return button


class Dialog:
    def __init__(self, kind, message):
        self.type, self.message, self.accepted = kind, message, False
    def accept(self): self.accepted = True
    def dismiss(self): pass


@patch.dict(os.environ, {'INVEN_ID': 'fixture', 'INVEN_PASSWORD': 'fixture'})
class LoginObstacleTests(unittest.TestCase):
    def attempt(self, page, verified=False, dialog=None):
        bot = Bot(page, 'fixture')
        visits = []
        bot.goto = visits.append
        def wait(predicate, seconds):
            if dialog:
                bot.dialog(dialog)
            bot.guard()
            if not predicate():
                raise StopRun('fixture timeout', 'TIMEOUT')
        def account_check():
            if not verified:
                raise StopRun('fixture timeout', 'TIMEOUT')
        bot.wait, bot.account_check = wait, account_check
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                bot.login()
                code = None
            except StopRun as exc:
                code = exc.code
        return bot, visits, code

    def test_password_change_screen_checks_account_once_then_stops(self):
        for page in (Page(after='비밀번호를 변경해 주세요'), Page(password_fields=2)):
            _, visits, code = self.attempt(page)
            self.assertEqual(code, 'PASSWORD_CHANGE_REQUIRED')
            self.assertEqual(visits, [LOGIN, BASE + '/attendance/'])
            self.assertEqual(page.submissions, 1)

    def test_password_change_recommendation_does_not_block_a_verified_login(self):
        page = Page(after='90일 동안 비밀번호를 변경하지 않았습니다. 다음에 변경')
        bot, _, code = self.attempt(page, verified=True)
        self.assertIsNone(code)
        self.assertTrue(bot.login_verified)

    def test_password_change_popup_is_dismissed_and_judged_by_account(self):
        for kind in ('alert', 'confirm'):
            for verified, expected in ((True, None), (False, 'PASSWORD_CHANGE_REQUIRED')):
                with self.subTest(kind=kind, verified=verified):
                    dialog = Dialog(kind, '비밀번호를 변경하시겠습니까?')
                    _, _, code = self.attempt(Page(), verified, dialog)
                    self.assertEqual(code, expected)
                    self.assertFalse(dialog.accepted)

    def test_wrong_password_popup_is_not_called_a_password_change(self):
        dialog = Dialog('alert', '비밀번호가 일치하지 않습니다. 다시 확인해주세요.')
        self.assertEqual(self.attempt(Page(), dialog=dialog)[2], 'AUTH_REQUIRED')

    def test_captcha_before_submission_never_enters_credentials(self):
        page = Page(captcha=True)
        _, visits, code = self.attempt(page)
        self.assertEqual(code, 'CAPTCHA_REQUIRED')
        self.assertEqual((page.fills, page.submissions, visits), (0, 0, [LOGIN]))

    def test_captcha_after_submission_stops_without_resubmitting(self):
        for page in (Page(after_captcha=True), Page(after='보안문자를 입력하세요')):
            _, visits, code = self.attempt(page)
            self.assertEqual(code, 'CAPTCHA_REQUIRED')
            self.assertEqual(page.submissions, 1)
            self.assertEqual(visits, [LOGIN])

    def test_permanent_help_text_is_not_evidence(self):
        text = '자동입력 방지 안내 / 비밀번호 변경이 필요하면 고객센터'
        self.assertIsNone(self.attempt(Page(text, text), verified=True)[2])
        self.assertEqual(self.attempt(Page(text, text))[2], 'AUTH_FAILED')

    def test_stalled_login_page_alone_does_not_stop_a_verified_login(self):
        # 2026-12-24: the page stayed on /mlogin for 25s, yet login had worked.
        bot, _, code = self.attempt(Page(), verified=True)
        self.assertIsNone(code)
        self.assertIn('전환 시간 초과', bot.report['login_transition'])


class SessionExpiryTests(unittest.TestCase):
    def bot(self, page, verified=True):
        bot = Bot(page, 'fixture')
        bot.login_verified = verified
        return bot

    def test_vague_failures_become_session_expired_only_with_evidence(self):
        lost, fine = Page(), Page()
        fine.url = BASE + '/imarble/'
        vague = StopRun('fixture', 'TIMEOUT')
        self.assertEqual(self.bot(lost).classify(vague).code, 'SESSION_EXPIRED')
        self.assertEqual(self.bot(lost).classify(ValueError('x')).code, 'SESSION_EXPIRED')
        self.assertIs(self.bot(fine).classify(vague), vague)
        self.assertIs(self.bot(lost, verified=False).classify(vague), vague)

    def test_specific_errors_are_never_relabelled(self):
        for code in ('PURCHASE_UNCERTAIN', 'HISTORY_MISMATCH', 'NETWORK', 'SITE_ERROR'):
            error = StopRun('fixture', code)
            self.assertIs(self.bot(Page()).classify(error), error)

    def test_login_popup_after_verification_is_session_expiry(self):
        for verified, code in ((True, 'SESSION_EXPIRED'), (False, 'AUTH_REQUIRED')):
            bot = self.bot(Page(), verified)
            bot.dialog(Dialog('alert', '로그인이 필요합니다.'))
            with self.assertRaises(StopRun) as caught:
                bot.guard()
            self.assertEqual(caught.exception.code, code)

    def test_navigation_back_to_login_page_is_session_expiry(self):
        page = Page()
        page.goto = lambda *args, **kwargs: None
        with self.assertRaises(StopRun) as caught:
            self.bot(page).goto(BASE + '/imarble/')
        self.assertEqual(caught.exception.code, 'SESSION_EXPIRED')

    def test_challenge_served_as_5xx_is_not_retried(self):
        class Response:
            status = 503
        page, calls = Page(before='Checking your browser'), []
        page.goto = lambda *args, **kwargs: calls.append(1) or Response()
        with self.assertRaises(StopRun) as caught:
            self.bot(page).goto(LOGIN)
        self.assertEqual(caught.exception.code, 'SITE_BLOCKED')
        self.assertEqual(len(calls), 1)


class TerminalReportTests(unittest.TestCase):
    def test_terminal_codes_have_guides_and_a_curated_log_line(self):
        for code in TERMINAL_CODES | {'NETWORK'}:
            report = failure(base_report() | {'phase': '단계'}, code, 'PRIVATE_DETAIL')
            self.assertEqual(report['failure']['code'], code)
            self.assertIn(GUIDES[code][0], render(report))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                log_failure(report)
            self.assertIn(f'[중단 원인] {code} | 단계: 단계', out.getvalue())
            self.assertIn('중단\n' if code in TERMINAL_CODES else '가능\n', out.getvalue())
            self.assertNotIn('PRIVATE', out.getvalue())


def at(hour, minute=0, day=11):
    return datetime(2026, 11, day, hour, minute, tzinfo=daily.KST)


class ScheduledRetryTests(unittest.TestCase):
    def finish(self, code, current=at(8, 3)):
        _, state = daily.decide({}, at(8))
        return daily.finish(state, {'status': 'stopped', 'failure': {'code': code}}, current)

    def test_terminal_failure_mails_now_and_skips_todays_retry(self):
        for code in TERMINAL_CODES:
            state = self.finish(code)
            self.assertEqual((state['notice'], state['stop_reason']), ('failed', code))
            daily.validate_state(state)
            self.assertEqual(daily.decide(state, at(9, 7))[0], 'notify')
            sent = state | {'notice': None}
            self.assertEqual(daily.decide(sent, at(9, 7))[0], 'idle')
            action, fresh = daily.decide(sent, at(8, day=12))
            self.assertEqual(action, 'run')
            self.assertNotIn('stop_reason', fresh)

    def test_other_failures_keep_the_scheduled_retry(self):
        for code in ('NETWORK', 'AUTH_FAILED', 'TIMEOUT'):
            state = self.finish(code)
            self.assertIsNone(state['notice'])
            self.assertEqual(daily.decide(state, at(9, 7))[0], 'run')

    def test_success_after_manual_rerun_clears_the_stop(self):
        state = daily.finish(self.finish('SESSION_EXPIRED'), {'status': 'completed'}, at(12))
        self.assertNotIn('stop_reason', state)
        self.assertEqual(state['status'], 'completed')

    def test_unknown_stop_reason_is_rejected(self):
        with self.assertRaises(ValueError):
            daily.validate_state(self.finish('SESSION_EXPIRED') | {'stop_reason': 'OTHER'})

    def test_finish_explains_the_stop_instead_of_two_failures(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs'}), \
                patch('sys.argv', ['daily_schedule.py', 'finish']), \
                patch.object(daily, 'now', return_value=at(8, 3)):
            Path('daily-state.json').write_text(json.dumps(daily.decide({}, at(8))[1]))
            Path('daily-plan.json').write_text(json.dumps({'managed': True, 'action': 'run'}))
            Path('result.json').write_text(json.dumps(
                {'status': 'stopped', 'failure': {'code': 'PASSWORD_CHANGE_REQUIRED'}}))
            Path('notification-report.md').write_text('보고서\n')
            daily.main()
            self.assertIn('notify=true', Path('outputs').read_text())
            self.assertIn('재시도 중단', Path('notification-title.txt').read_text())
            body = Path('notification-report.md').read_text()
            self.assertIn('예약 재시도를 중단', body)
            self.assertNotIn('총 2회 실패', body)


class PendingNoticeTests(unittest.TestCase):
    def restore(self, state, files=None):
        artifact = {'expired': False, 'created_at': 'x', 'workflow_run': {'id': 1, 'head_branch': 'main'}}
        def gh(*args):
            if args[0] == 'api':
                return json.dumps({'artifacts': [artifact]})
            folder = Path('.daily-previous')
            folder.mkdir()
            (folder / 'daily-state.json').write_text(json.dumps(state))
            for name, text in (files or {}).items():
                (folder / name).write_text(text)
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_REPOSITORY': 'owner/repo'}), \
                patch.object(daily, 'gh', side_effect=gh):
            self.assertEqual(daily.load_previous(at(9)), state)
            return Path('notification-report.md').read_text(), Path('notification-title.txt').read_text()

    def test_missing_report_does_not_block_the_next_run(self):
        base = {'cycle': '2026-11-11', 'attempts': 1, 'status': 'pending', 'notice_id': 'x'}
        cases = (({'notice': 'failed', 'stop_reason': 'CAPTCHA_REQUIRED'}, '실패', 'failure'),
                 ({'notice': 'initial', 'status': 'completed'}, '성공', 'success'))
        for extra, label, status in cases:
            with self.subTest(label=label):
                body, title = self.restore(base | extra)
                self.assertIn(label, title)
                self.assertIn('2026-11-11', body)
                self.assertEqual(parse_report(body)[0][0].status, status)
                if extra.get('stop_reason'):
                    self.assertIn(GUIDES['CAPTCHA_REQUIRED'][0], body)

    def test_saved_report_is_still_preferred(self):
        state = {'cycle': '2026-11-11', 'attempts': 2, 'status': 'pending', 'notice': 'failed', 'notice_id': 'x'}
        body, title = self.restore(state, {'notification-report.md': '원본', 'notification-title.txt': '제목'})
        self.assertEqual((body, title), ('원본', '제목'))
