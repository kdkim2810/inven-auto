import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime
from reporting import GUIDES, base_report, failure, fallback, reconcile_workflow, render
from main import record_error, Bot
from core import StopRun, delta_logs


class ReportingTests(unittest.TestCase):
    def test_every_error_has_specific_actionable_help(self):
        for code in GUIDES:
            with self.subTest(code=code):
                r = failure(base_report() | {'phase':'보상 내역 합계 읽기'}, code)
                text = render(r)
                self.assertIn('보상 내역 합계 읽기', text)
                self.assertIn('확인할 사항', text)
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

    def test_read_only_check_does_not_report_zero_rolls_or_rewards(self):
        report = base_report() | {
            'status':'check_passed', 'check_only':True,
            'login':'로그인 성공; 본인 닉네임 확인 완료',
            'attendance':'점검 모드: 도장 클릭 안 함',
            'marble':'점검 모드: 무료 6회·추가 2회 남음; 실행 안 함',
            'notes':'점검 모드: 오늘 출석 쪽지 0통 안읽음; 읽음 처리 안 함',
            'free_rolls':0, 'paid_rolls':0,
        }
        body = render(report)
        self.assertIn('읽기 전용 점검', body)
        self.assertIn('무료 6회·추가 2회 남음', body)
        self.assertNotIn('주사위:** 무료 0회 / 추가 0회', body)
        self.assertNotIn('이번 실행 보상', body)
        self.assertNotIn('오늘 마블 누적', body)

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

    def test_settlement_error_does_not_skip_attendance_notes(self):
        class Page:
            def on(self, *args): pass
        bot = Bot(Page(), 'fixture')
        def settlement_error():
            bot.report['phase'] = '마블 보상 기록 합산'
            raise StopRun('해석하지 못한 보상', 'HISTORY_MISMATCH')
        bot.marble = settlement_error
        def notes():
            bot.report['phase'] = '출석 보상 쪽지 읽음 확인'
            bot.report['notes'] = '1통 읽음 확인 완료'
        bot.read_attendance_notes = notes
        with self.assertRaises(StopRun) as caught:
            bot.complete_daily_tasks()
        self.assertEqual(caught.exception.code, 'HISTORY_MISMATCH')
        self.assertEqual(bot.report['phase'], '마블 보상 기록 합산')
        self.assertEqual(bot.report['notes'], '1통 읽음 확인 완료')
        def notes_fail(): raise ValueError('PRIVATE_NOTE')
        bot.read_attendance_notes = notes_fail
        with self.assertRaisesRegex(StopRun, '해석하지 못한 보상'):
            bot.complete_daily_tasks()
        self.assertEqual(bot.report['phase'], '마블 보상 기록 합산')
        self.assertNotIn('PRIVATE_NOTE', render(bot.report))

    def test_known_purchase_cost_survives_unknown_reward(self):
        report = failure(base_report() | {'purchase_cost':200, 'purchase_reserved':200}, 'HISTORY_MISMATCH')
        text = render(report)
        self.assertIn('실제 구매비: 200이니', text)
        self.assertIn('마블 순보상: 확인 불가', text)
        self.assertNotIn('이니 +0', text)

    def test_real_empty_square_and_daily_cost_reconciliation(self):
        rows = {
            '* [2026-10-31 08:01:31] [주사위 사용: 5] 50경험치 획득',
            '* [2026-10-31 08:01:34] [주사위 사용: 2] 5베니 획득',
            '* [2026-10-31 08:01:37] [5회 완주] 1베니 획득',
            '* [2026-10-31 08:01:37] [주사위 사용: 1] 0 획득',
            '* [2026-10-31 08:01:39] [주사위 사용: 2] 2베니 획득',
            '* [2026-10-31 08:01:41] [주사위 사용: 3] 150이니 획득',
            '* [2026-10-31 08:01:44] [주사위 사용: 6] 150이니 획득',
            '* [2026-10-31 08:01:48] [주사위 구매]',
            '* [2026-10-31 08:01:48] [주사위 사용: 4] 150이니 획득',
            '* [2026-10-31 08:01:51] [주사위 구매]',
            '* [2026-10-31 08:01:51] [주사위 사용: 1] 3베니 획득',
        }
        reward, purchases, _ = delta_logs(set(), rows)
        self.assertEqual((reward.xp, reward.beni, reward.ini, purchases), (50, 11, 450, 2))
        self.assertEqual(reward.ini - purchases * 100, 250)
        repeated, count, _ = delta_logs(rows, rows)
        self.assertEqual((repeated.xp, repeated.ini, repeated.beni, count), (0, 0, 0, 0))

    def test_unknown_rewards_are_not_silently_treated_as_zero(self):
        for body in ('[주사위 사용: 1] 1 획득', '[주사위 사용: 1] 3제니 획득', '[알 수 없는 보상] 0 획득'):
            with self.subTest(body=body), self.assertRaises(StopRun) as caught:
                delta_logs(set(), {'[2026-10-31 08:00:00] ' + body})
            self.assertEqual(caught.exception.code, 'HISTORY_MISMATCH')

    def test_get_navigation_retries_with_backoff_without_repeating_side_effects(self):
        class Body:
            def inner_text(self): return '출석 체크'
        class Page:
            def __init__(self, failures):
                self.failures = failures
                self.calls = []
                self.waits = []
            def on(self, *args): pass
            def wait_for_timeout(self, ms): self.waits.append(ms)
            def locator(self, selector):
                self.assert_body = selector
                return Body()
            def goto(self, url, **kwargs):
                self.calls.append(url)
                if len(self.calls) <= self.failures:
                    raise TimeoutError('PASSWORD=PRIVATE_VALUE?token=SECRET')
                return None
        page = Page(1)
        bot = Bot(page, 'fixture')
        bot.goto('https://imart.inven.co.kr/attendance/')
        self.assertEqual(len(page.calls), 2)
        self.assertEqual(bot.report['connection_recoveries'], 1)
        self.assertEqual(bot.report['network_diagnostic']['reason'], '페이지 로딩 시간 초과')
        self.assertNotIn('PRIVATE_VALUE', str(bot.report))
        class HttpPage(Page):
            def goto(self, url, **kwargs):
                self.calls.append(url)
                class Response:
                    status = 500 if len(self.calls) == 1 else 200
                return Response()
        server = HttpPage(0)
        bot = Bot(server, 'fixture')
        bot.goto('https://imart.inven.co.kr/attendance/')
        self.assertEqual(len(server.calls), 2)
        self.assertEqual(bot.report['connection_recoveries'], 1)
        page = Page(3)
        bot = Bot(page, 'fixture')
        bot.goto('https://imart.inven.co.kr/attendance/')
        self.assertEqual(len(page.calls), 4)
        self.assertEqual(page.waits, [5000, 15000, 30000])
        self.assertEqual(bot.report['connection_recoveries'], 1)
        page = Page(9)
        bot = Bot(page, 'fixture')
        with self.assertRaises(StopRun) as caught:
            bot.goto('https://imart.inven.co.kr/attendance/')
        self.assertEqual(len(page.calls), 4)
        self.assertEqual(page.waits, [5000, 15000, 30000])
        self.assertEqual(caught.exception.code, 'NETWORK')
        self.assertIn('4회', str(caught.exception))
        self.assertNotIn('PRIVATE_VALUE', str(caught.exception))

    def test_security_or_unknown_connection_errors_are_not_retried(self):
        class Page:
            def __init__(self, body=None):
                self.calls = 0
                self.body = body
            def on(self, *args): pass
            def goto(self, *args, **kwargs):
                self.calls += 1
                if self.body is None: raise ValueError('PRIVATE')
                return None
            def locator(self, selector): return self
            def inner_text(self): return self.body
        for body, code in [(None, 'NETWORK'), ('Verify you are human', 'SITE_BLOCKED')]:
            page = Page(body)
            bot = Bot(page, 'fixture')
            with self.assertRaises(StopRun) as caught:
                bot.goto('https://imart.inven.co.kr/attendance/')
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(page.calls, 1)

    def test_connection_error_categories_do_not_expose_raw_exceptions(self):
        from main import navigation_error_kind
        for token in ['ERR_TIMED_OUT', 'ERR_CONNECTION_RESET', 'ERR_CONNECTION_CLOSED', 'ERR_NAME_NOT_RESOLVED', 'ERR_NETWORK_CHANGED', 'ERR_CONNECTION_REFUSED']:
            reason, retryable = navigation_error_kind(RuntimeError('PRIVATE ' + token))
            self.assertTrue(retryable)
            self.assertNotIn('PRIVATE', reason)

    def test_actual_maintenance_not_calendar_or_old_notice(self):
        from main import maintenance_notice
        self.assertTrue(maintenance_notice('현재 시스템 점검 중입니다. 잠시 후 이용해 주세요.'))
        self.assertTrue(maintenance_notice('서비스 점검을 진행 중입니다.'))
        self.assertFalse(maintenance_notice('인벤 마블\n공지: 11월 1일 점검 안내\n주사위 굴리기'))
        self.assertFalse(maintenance_notice('서비스 정상 이용 가능합니다.'))

    def test_note_list_navigation_stays_on_inven_inbox(self):
        from main import note_list_url
        origin = 'https://www.inven.co.kr/member/note/'
        self.assertEqual(note_list_url('/member/note/index.php?folder=inbox&scale=50', origin), origin+'index.php?folder=inbox&scale=50')
        for value in ('https://example.com/member/note/', '//evil.com/member/note/', '/member/login/', 'javascript:alert(1)', None):
            with self.subTest(value=value), self.assertRaises(StopRun):
                note_list_url(value, origin)

    def test_monthly_marble_maintenance_boundaries_and_other_days(self):
        class Page:
            def on(self, *args): pass
        for day, hour, minute, blocked in (
            (1, 3, 49, False), (1, 3, 50, True), (1, 8, 0, True),
            (1, 10, 59, True), (1, 11, 0, False), (1, 20, 0, False),
            (2, 3, 50, False), (2, 8, 0, False),
        ):
            with self.subTest(day=day, hour=hour, minute=minute):
                bot = Bot(Page(), 'fixture')
                def visit(url): raise StopRun('fixture reached page', 'SITE_ERROR')
                bot.goto = MagicMock(side_effect=visit)
                with patch('main.datetime') as clock:
                    clock.now.return_value = datetime(2026,11,day,hour,minute)
                    if blocked:
                        # Deferral is not a failure: no exception, no page visit.
                        bot.marble()
                    else:
                        with self.assertRaises(StopRun) as caught:
                            bot.marble()
                        self.assertEqual(caught.exception.code, 'SITE_ERROR')
                if blocked:
                    bot.goto.assert_not_called()
                    self.assertEqual(bot.report['purchase_cost'], 0)
                    self.assertEqual(bot.report['free_rolls'], 0)
                    self.assertEqual(bot.report['paid_rolls'], 0)
                    self.assertNotIn('failure', bot.report)
                    self.assertTrue(bot.report['marble_deferred_until'].startswith('2026-11-01T11:00:00'))
                    self.assertIn('11:00 이후로 연기', bot.report['marble'])
                    # Attendance notes are still read after a deferral.
                    bot.read_attendance_notes = MagicMock()
                    with patch('main.datetime') as clock:
                        clock.now.return_value = datetime(2026,11,day,hour,minute)
                        bot.complete_daily_tasks()
                    bot.read_attendance_notes.assert_called_once()
                else:
                    bot.goto.assert_called_once_with('https://imart.inven.co.kr/imarble/')
                    self.assertNotIn('marble_deferred_until', bot.report)


    def test_maintenance_dialog_preserves_failure_but_allows_inbox(self):
        class Page:
            def on(self, *args): pass
        class Dialog:
            type = 'alert'
            message = '현재 서비스 점검 중입니다.'
            def dismiss(self): self.dismissed = True
        bot = Bot(Page(), 'fixture')
        dialog = Dialog()
        bot.dialog(dialog)
        self.assertTrue(dialog.dismissed)
        self.assertEqual(bot.dialog_code, 'SITE_MAINTENANCE')
        bot.marble = bot.guard
        def inbox():
            bot.guard()
            bot.report['notes'] = 'fixture inbox reached'
        bot.read_attendance_notes = inbox
        with self.assertRaises(StopRun) as caught:
            bot.complete_daily_tasks()
        self.assertEqual(caught.exception.code, 'SITE_MAINTENANCE')
        self.assertEqual(bot.report['notes'], 'fixture inbox reached')
        record_error(bot.report, caught.exception)
        self.assertIn('인벤 점검 중', render(bot.report))

    def test_note_open_timeout_requires_persisted_read_state(self):
        for verified in (True, False):
            page = MagicMock()
            page.url = 'https://www.inven.co.kr/member/note/'
            heading = MagicMock()
            heading.inner_text.return_value = 'fixture님의 받은 편지함입니다.'
            option = MagicMock()
            option.get_attribute.return_value = '/member/note/index.php?folder=inbox&scale=50'
            options = MagicMock()
            options.filter.return_value.all.return_value = [option]
            link = MagicMock()
            link.inner_text.return_value = '[인벤 출석체크] 이니 포인트를 획득하셨습니다.'
            link.count.return_value = 1
            link.get_attribute.return_value = 'javascript:viewNote(123);'
            link.click.side_effect = TimeoutError('PRIVATE_NAVIGATION')
            row = MagicMock()
            row.get_attribute.return_value = 'unread'
            sender, date = MagicMock(), MagicMock()
            sender.inner_text.return_value = '관리자'
            date.inner_text.return_value = '11-01 08:01:00'
            row.locator.side_effect = lambda q: {'td.title a':link, 'td.nickname':sender, 'td.date':date}[q]
            rows, persisted, table = MagicMock(), MagicMock(), MagicMock()
            rows.all.return_value = [row]
            table.locator.side_effect = lambda q: rows if q=='tr.read, tr.unread' else persisted
            if not verified:
                persisted.filter.return_value.wait_for.side_effect = TimeoutError('PRIVATE_STATE')
            page.get_by_role.return_value = table
            page.locator.side_effect = lambda q: heading if q=='#noteMain h1' else options if q=='select option' else link
            bot = Bot(page, 'fixture')
            bot.goto = MagicMock()
            with patch('main.datetime') as clock:
                clock.now.return_value = datetime(2026,11,1,8,0)
                if verified:
                    bot.read_attendance_notes()
                    self.assertEqual(bot.report['notes_read'], 1)
                else:
                    with self.assertRaises(TimeoutError): bot.read_attendance_notes()
                    self.assertEqual(bot.report['notes_read'], 0)
            self.assertEqual(link.click.call_count, 1)
            self.assertNotIn('PRIVATE', str(bot.report))
            self.assertNotIn('#aNoteList', [c.args[0] for c in page.locator.call_args_list])

    def test_notification_titles_distinguish_success_failure_and_maintenance(self):
        from reporting import notification_title
        success = base_report() | {'status': 'completed', 'marble_gross_ini': 750, 'purchase_cost': 200}
        self.assertTrue(notification_title(success).startswith('[성공]'))
        self.assertIn('순이니 +550', notification_title(success))
        failed = failure(base_report() | {'phase': '출석 보상 쪽지 열기'}, 'NOTES_READ')
        self.assertTrue(notification_title(failed).startswith('[실패]'))
        self.assertIn('출석 보상 쪽지 열기', notification_title(failed))
        maintenance = failure(base_report(), 'SITE_MAINTENANCE')
        self.assertTrue(notification_title(maintenance).startswith('[점검으로 건너뜀]'))
        self.assertIn('인벤 점검 중', notification_title(maintenance))
        self.assertFalse(notification_title(base_report()).startswith('[성공]'))

    def test_deferred_marble_report_is_not_a_failure(self):
        from reporting import notification_title
        report = base_report() | {
            'status': 'deferred', 'attendance': '출석 완료', 'purchase_cost': 0,
            'marble': '매월 1일 정기 정보 갱신(03:50~11:00)으로 11:00 이후로 연기',
            'marble_deferred_until': '2026-11-01T11:00:00+09:00'}
        self.assertTrue(notification_title(report).startswith('[마블 연기]'))
        body = render(report)
        self.assertIn('실패가 아니며', body)
        self.assertIn('11:00 이후 수행 예정이라 아직 없음', body)
        self.assertNotIn('오후 8시', body)
        # Generic maintenance guidance must match the hourly-slot retry.
        guide = render(failure(base_report(), 'SITE_MAINTENANCE'))
        self.assertIn('다음 시간 슬롯 예약', guide)
        self.assertNotIn('오후 8시', guide)

    def test_success_report_calculates_cost_and_keeps_attendance_separate(self):
        report = base_report() | {'status': 'completed', 'attendance_reward_label': '100 경험치',
            'marble_net': {'experience': 50, 'beni': 8, 'ini': 9999},
            'marble_gross_ini': 750, 'purchase_cost': 200, 'notes_read': 1}
        body = render(report)
        self.assertIn('획득 750 − 구매비 200 = **순이니 +550**', body)
        self.assertNotIn('9,999', body)
        self.assertIn('100 경험치 (마블과 별도)', body)
        self.assertIn('새로 읽음 1통', body)

    def test_evening_zero_delta_report_explains_duplicate_prevention(self):
        report = base_report() | {'status': 'completed', 'attendance': '오늘 이미 출석 완료',
            'notes': '오늘 보상 쪽지 1통 이미 읽음', 'marble_gross_ini': 0, 'purchase_cost': 0,
            'marble_net': {'experience': 0, 'beni': 0, 'ini': 0},
            'marble_day_net': {'experience': 50, 'beni': 8, 'ini': 550},
            'marble_day_gross_ini': 750, 'marble_day_purchase_cost': 200}
        body = render(report)
        self.assertIn('중복 방지 정상', body)
        self.assertIn('획득 0 − 구매비 0 = **순이니 +0**', body)
        self.assertIn('이전 실행을 포함한 오늘의 합계입니다.', body)
        self.assertIn('오늘 누적 이니 계산: 획득 750 − 구매비 200', body)

    def test_external_dispatch_is_not_reported_as_definitely_manual(self):
        with patch.dict('os.environ', {'GITHUB_EVENT_NAME': 'workflow_dispatch'}):
            self.assertIn('외부 예약 호출 또는 직접 실행', base_report()['trigger'])

    def test_notification_simulations_publish_labeled_files_without_inven(self):
        import json, os, subprocess, sys, tempfile
        from pathlib import Path
        script = Path(__file__).resolve().parents[1] / 'reporting.py'
        for flag, label in [('--simulate-success', '[테스트/성공]'), ('--simulate-failure', '[테스트/실패]')]:
            with tempfile.TemporaryDirectory() as folder:
                env = os.environ.copy()
                env.pop('GITHUB_STEP_SUMMARY', None)
                env.pop('INVEN_ID', None)
                env.pop('INVEN_PASSWORD', None)
                completed = subprocess.run([sys.executable, str(script), flag], cwd=folder, env=env,
                                           capture_output=True, text=True, timeout=10)
                self.assertEqual(completed.returncode, 0)
                title = Path(folder, 'notification-title.txt').read_text()
                body = Path(folder, 'notification-report.md').read_text()
                result = json.loads(Path(folder, 'result.json').read_text())
                self.assertTrue(title.startswith(label))
                self.assertTrue(result['is_simulation'])
                self.assertIn('인벤에 접속하거나 보상·구매·쪽지 처리를 하지 않았습니다.', body)
                self.assertEqual(body, Path(folder, 'failure-report.md').read_text())


    def test_workflow_install_failure_cannot_leave_a_false_success(self):
        import json, tempfile, os
        from pathlib import Path
        report = base_report() | {'status': 'completed', 'login': '성공'}
        with tempfile.TemporaryDirectory() as folder:
            old = os.getcwd()
            os.chdir(folder)
            try:
                Path('result.json').write_text(json.dumps(report), encoding='utf-8')
                fixed = reconcile_workflow(report, {'install': 'failure', 'checks': 'success', 'run': 'skipped'})
                self.assertEqual(fixed['status'], 'stopped')
                self.assertEqual(fixed['failure']['code'], 'INFRA_INSTALL')
                self.assertEqual(json.loads(Path('result.json').read_text())['status'], 'stopped')
            finally:
                os.chdir(old)

    def test_workflow_reconciliation_preserves_original_site_failure(self):
        import json, tempfile, os
        from pathlib import Path
        original = failure(base_report() | {'phase': '주사위 결과 확인'}, 'HISTORY_MISMATCH')
        with tempfile.TemporaryDirectory() as folder:
            old = os.getcwd()
            os.chdir(folder)
            try:
                Path('result.json').write_text(json.dumps(original), encoding='utf-8')
                fixed = reconcile_workflow(original, {'install': 'success', 'checks': 'success', 'run': 'failure'})
                self.assertEqual(fixed['failure']['code'], 'HISTORY_MISMATCH')
                self.assertEqual(fixed['phase'], '주사위 결과 확인')
            finally:
                os.chdir(old)

    def test_workflow_reconciliation_does_not_change_a_clean_success(self):
        import json, tempfile, os
        from pathlib import Path
        report = base_report() | {'status': 'completed'}
        with tempfile.TemporaryDirectory() as folder:
            old = os.getcwd()
            os.chdir(folder)
            try:
                Path('result.json').write_text(json.dumps(report), encoding='utf-8')
                fixed = reconcile_workflow(report, {'install': 'success', 'checks': 'success', 'run': 'success'})
                self.assertEqual(fixed, report)
            finally:
                os.chdir(old)


if __name__ == '__main__':
    unittest.main()

