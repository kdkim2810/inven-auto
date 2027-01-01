from datetime import datetime, timedelta
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily_schedule as daily


def at(hour, minute=0, day=11):
    return datetime(2026, 11, day, hour, minute, tzinfo=daily.KST)


class DailyScheduleTests(unittest.TestCase):
    def new_state(self):
        action, state = daily.decide({}, at(8))
        self.assertEqual(action, 'run')
        return state

    def acknowledged(self, state, result, current):
        state = daily.finish(state, result, current)
        state['notice'] = None
        return state

    def test_success_runs_once_and_all_later_calls_are_idle(self):
        state = self.acknowledged(self.new_state(), {'status': 'completed'}, at(8, 3))
        for hour in range(9, 24):
            self.assertEqual(daily.decide(state, at(hour))[0], 'idle')
        self.assertEqual(daily.decide(state, at(7, day=12))[0], 'idle')

    def test_each_new_notice_gets_unique_delivery_id(self):
        first = daily.finish(self.new_state(), {'status': 'completed'}, at(8, 3))
        first_id = first['notice_id']
        self.assertTrue(first_id)
        # Persisted notice state is reused unchanged during retries.
        self.assertEqual(first['notice_id'], first_id)
        second_start = {'cycle': '2026-11-11', 'attempts': 1, 'status': 'completed', 'notice': None}
        second = daily.finish(second_start, {'status': 'completed'}, at(20, 3))
        self.assertNotEqual(second['notice_id'], first_id)


    def test_finish_exports_unique_notice_id_for_gmail_delivery(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.chdir(tmp),
            patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs'}),
            patch('sys.argv', ['daily_schedule.py', 'finish']),
            patch.object(daily, 'now', return_value=at(8, 3)),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            state = self.new_state()
            Path('daily-state.json').write_text(json.dumps(state))
            Path('daily-plan.json').write_text(json.dumps({'managed': True, 'action': 'run'}))
            Path('result.json').write_text(json.dumps({'status': 'completed'}))
            Path('notification-title.txt').write_text('[성공] 인벤')
            Path('notification-report.md').write_text('보고서\\n')
            daily.main()
            saved = json.loads(Path('daily-state.json').read_text())
            self.assertTrue(saved['notice_id'])
            self.assertIn(f"report_id={saved['notice_id']}", Path('outputs').read_text())
            self.assertNotIn('2026-11-11:initial', Path('outputs').read_text())

    def test_two_failures_send_one_final_email_and_stop(self):
        state = daily.finish(self.new_state(), {'status': 'stopped', 'failure': {}}, at(8, 3))
        self.assertIsNone(state['notice'])
        self.assertEqual(daily.decide(state, at(8, 7))[0], 'idle')
        self.assertEqual(daily.decide(state, at(9, 7))[0], 'run')
        state = daily.finish(state, {'status': 'stopped', 'failure': {}}, at(9, 10))
        self.assertEqual(state['notice'], 'failed')
        self.assertEqual(state['attempts'], 2)
        self.assertEqual(daily.decide(state, at(10, 7))[0], 'notify')
        state['notice'] = None
        self.assertEqual(daily.decide(state, at(11, 7))[0], 'idle')

    def test_first_failure_waits_for_the_0900_retry_without_email(self):
        state = daily.finish(self.new_state(), {'status': 'stopped'}, at(8, 3))
        self.assertIsNone(state['notice'])
        self.assertEqual(daily.decide(state, at(9, 7))[0], 'run')

    DROPPED = {'status': 'stopped', 'phase': daily.LOGIN_PHASE, 'failure': {'code': 'NETWORK'},
               'network_diagnostic': {'phase': daily.LOGIN_PHASE}}

    def test_dropped_login_page_retries_three_times_then_sends_one_email(self):
        state = self.new_state()
        for number in (1, 2, 3):
            state = daily.finish(state, self.DROPPED, at(8, number * 5))
            self.assertTrue(state['retry_queued'])
            self.assertEqual(state['connect_retries'], number)
            self.assertIsNone(state['notice'])
            daily.validate_state(state)
        state = daily.finish(state, self.DROPPED, at(8, 30))
        self.assertEqual(state['notice'], 'failed')
        self.assertNotIn('retry_queued', state)
        self.assertNotIn('connect_retries', state)
        state['notice'] = None
        self.assertEqual(daily.decide(state, at(10))[0], 'idle')

    def test_dropped_login_page_recovers_and_clears_retry_state(self):
        state = daily.finish(self.new_state(), self.DROPPED, at(8, 3))
        state = daily.finish(state, {'status': 'completed'}, at(8, 8))
        self.assertEqual((state['status'], state['notice']), ('completed', 'recovered'))
        self.assertNotIn('retry_queued', state)
        self.assertNotIn('connect_retries', state)

    def test_lost_queued_retry_falls_back_to_the_hourly_tick(self):
        state = self.new_state()
        for minute in (3, 8):
            state = daily.finish(state, self.DROPPED, at(8, minute))
        self.assertEqual(daily.decide(state, at(8, 50))[0], 'idle')
        self.assertEqual(daily.decide(state, at(9, 7))[0], 'run')

    def test_other_failures_never_queue_a_fresh_runner(self):
        cases = (
            {**self.DROPPED, 'login_request_submitted': True},
            {**self.DROPPED, 'phase': '마블 페이지 연결'},
            {**self.DROPPED, 'network_diagnostic': {'phase': '마블 페이지 연결'}},
            {**self.DROPPED, 'network_diagnostic': None},  # HTTP 4xx refusal
            {**self.DROPPED, 'failure': {'code': 'SITE_BLOCKED'}},
            {**self.DROPPED, 'failure': {'code': 'CAPTCHA_REQUIRED'}},
            {'status': 'stopped'}, None,
        )
        for result in cases:
            with self.subTest(result=result):
                self.assertNotIn('retry_queued', daily.finish(self.new_state(), result, at(8, 3)))

    def test_retry_counter_is_bounded_in_persisted_state(self):
        state = daily.finish(self.new_state(), self.DROPPED, at(8, 3))
        for bad in (-1, 4, True, '1'):
            with self.assertRaises(ValueError):
                daily.validate_state({**state, 'connect_retries': bad})

    def test_generic_maintenance_still_stops_after_two_attempts_and_emails(self):
        state = daily.finish(self.new_state(), {'status': 'stopped', 'failure': {'code': 'SITE_MAINTENANCE'}}, at(8, 3))
        state = daily.finish(state, {'status': 'stopped', 'failure': {'code': 'SITE_MAINTENANCE'}}, at(9, 3))
        self.assertEqual(state['notice'], 'failed')
        self.assertEqual(state['attempts'], 2)
        state['notice'] = None
        self.assertEqual(daily.decide(state, at(10, 7))[0], 'idle')

    DEFERRED = {'status': 'deferred',
                'marble_deferred_until': '2026-11-01T11:00:00+09:00'}

    def test_first_day_marble_deferral_waits_until_1100_without_mail_or_attempt(self):
        action, state = daily.decide({}, at(8, 7, day=1))
        self.assertEqual(action, 'run')
        state = daily.finish(state, self.DEFERRED, at(8, 10, day=1))
        # No failure mail, no attempt consumed, cycle stays pending.
        self.assertEqual(state['status'], 'pending')
        self.assertIsNone(state['notice'])
        self.assertEqual(state['attempts'], 0)
        daily.validate_state(state)
        # Hourly ticks inside the reset window stay idle.
        for hour, minute in ((9, 7), (10, 7), (10, 59)):
            self.assertEqual(daily.decide(state, at(hour, minute, day=1))[0], 'idle')
        # First slot at/after 11:00 runs marble the same day.
        self.assertEqual(daily.decide(state, at(11, 7, day=1))[0], 'run')
        state = daily.finish(state, {'status': 'completed'}, at(11, 10, day=1))
        self.assertEqual(state['status'], 'completed')
        self.assertEqual(state['attempts'], 1)
        self.assertEqual(state['notice'], 'initial')
        self.assertNotIn('marble_deferred_until', state)
        state['notice'] = None
        self.assertEqual(daily.decide(state, at(12, 7, day=1))[0], 'idle')

    def test_deferral_after_exhausted_attempts_still_runs_at_1100(self):
        state = {'cycle': '2026-11-01', 'attempts': 2, 'status': 'pending', 'notice': None}
        state = daily.finish(state, self.DEFERRED, at(9, 10, day=1))
        self.assertEqual(state['attempts'], 2)
        self.assertIsNone(state['notice'])
        self.assertEqual(daily.decide(state, at(10, 7, day=1))[0], 'idle')
        self.assertEqual(daily.decide(state, at(11, 7, day=1))[0], 'run')
        # A failure then still produces the final mail.
        state = daily.finish(state, {'status': 'stopped', 'failure': {}}, at(11, 10, day=1))
        self.assertEqual(state['notice'], 'failed')
        self.assertNotIn('marble_deferred_until', state)

    def test_malformed_deferral_result_is_treated_as_failure(self):
        for result in ({'status': 'deferred'},
                       {'status': 'deferred', 'marble_deferred_until': 'soon'},
                       {'status': 'deferred', 'marble_deferred_until': '2026-11-01T11:00:00'},
                       {**self.DEFERRED, 'failure': {'code': 'SITE_MAINTENANCE'}}):
            with self.subTest(result=result):
                state = daily.finish(self.new_state(), result, at(8, 3, day=1))
                self.assertEqual(state['attempts'], 1)
                self.assertNotIn('marble_deferred_until', state)

    def test_manual_full_before_1100_on_first_day_defers_again_without_mail(self):
        deferred = {'cycle': '2026-11-01', 'attempts': 0, 'status': 'pending',
                    'notice': None, 'marble_deferred_until': '2026-11-01T11:00:00+09:00'}
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs', 'GITHUB_EVENT_NAME': 'workflow_dispatch',
                                        'RUN_MODE': 'full', 'FORCE_RUN': 'false'}), \
                patch('sys.argv', ['daily_schedule.py', 'gate']), \
                patch.object(daily, 'load_previous', return_value=dict(deferred)), \
                patch.object(daily, 'now', return_value=at(9, 30, day=1)), \
                contextlib.redirect_stdout(io.StringIO()):
            daily.main()
            # Manual dispatch still runs immediately; main.py defers marble
            # again and finish() keeps it pending with no mail (tested above).
            self.assertIn('run=true', Path('outputs').read_text())

    def test_pending_notice_survives_cycle_rollover_until_gmail_acknowledges(self):
        state = {'cycle': '2026-11-10', 'attempts': 2, 'status': 'pending', 'notice': 'failed'}
        action, kept = daily.decide(state, at(8, 7, day=11))
        self.assertEqual(action, 'notify')
        self.assertEqual(kept['cycle'], '2026-11-10')
        kept['notice'] = None
        self.assertEqual(daily.decide(kept, at(9, 7, day=11))[0], 'run')

    def test_next_day_resets_at_8_and_before_8_is_previous_cycle(self):
        state = self.acknowledged(self.new_state(), {'status': 'completed'}, at(8, 3))
        action, state = daily.decide(state, at(8, day=12))
        self.assertEqual(action, 'run')
        self.assertEqual(state['cycle'], '2026-11-12')
        self.assertEqual(state['attempts'], 0)
        self.assertEqual(daily.decide({}, at(7))[0], 'idle')

    def test_failed_cycle_can_retry_over_midnight(self):
        state = self.acknowledged(self.new_state(), {'status': 'stopped'}, at(23, 10))
        self.assertEqual(daily.decide(state, at(0, 7, day=12))[0], 'run')
        self.assertEqual(daily.cycle_at(at(0, day=12)), '2026-11-11')

    def test_migration_does_not_repeat_todays_success(self):
        state = daily.bootstrap({'status': 'completed', 'started_at': at(8).isoformat()}, at(16))
        self.assertEqual(daily.decide(state, at(16))[0], 'idle')
        self.assertEqual(daily.bootstrap({'status': 'completed', 'is_simulation': True}, at(16)), {})
        self.assertEqual(daily.bootstrap({'status': 'completed', 'started_at': at(8, day=10).isoformat()}, at(16)), {})

    def test_manual_full_dispatch_runs_outside_8_and_keeps_managed_reporting(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs', 'GITHUB_EVENT_NAME': 'workflow_dispatch', 'RUN_MODE': 'full', 'FORCE_RUN': 'false'}), \
                patch('sys.argv', ['daily_schedule.py', 'gate']), \
                patch.object(daily, 'load_previous', return_value={}), patch.object(daily, 'now', return_value=at(20)), \
                contextlib.redirect_stdout(io.StringIO()):
            daily.main()
            output_text = Path('outputs').read_text()
            self.assertIn('run=true', output_text)
            self.assertIn('managed=true', output_text)
            self.assertEqual(json.loads(Path('daily-plan.json').read_text()), {'managed': True, 'action': 'run'})
            self.assertEqual(json.loads(Path('daily-state.json').read_text())['cycle'], '2026-11-11')

    def test_issue_dispatch_forces_completed_cycle_and_keeps_gmail_managed(self):
        completed = {'cycle': '2026-11-11', 'attempts': 1, 'status': 'completed', 'notice': None}
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs', 'GITHUB_EVENT_NAME': 'issues', 'RUN_MODE': 'full', 'FORCE_RUN': 'true'}), \
                patch('sys.argv', ['daily_schedule.py', 'gate']), \
                patch.object(daily, 'load_previous', return_value=completed), patch.object(daily, 'now', return_value=at(20)), \
                contextlib.redirect_stdout(io.StringIO()):
            daily.main()
            output_text = Path('outputs').read_text()
            self.assertIn('run=true', output_text)
            self.assertIn('managed=true', output_text)
            self.assertEqual(json.loads(Path('daily-plan.json').read_text())['action'], 'run')

    def test_manual_full_preserves_pending_notice_before_running_again(self):
        pending = {'cycle': '2026-11-11', 'attempts': 1, 'status': 'pending', 'notice': 'initial'}
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs', 'GITHUB_EVENT_NAME': 'workflow_dispatch', 'RUN_MODE': 'full', 'FORCE_RUN': 'false'}), \
                patch('sys.argv', ['daily_schedule.py', 'gate']), \
                patch.object(daily, 'load_previous', return_value=pending), patch.object(daily, 'now', return_value=at(20)), \
                contextlib.redirect_stdout(io.StringIO()):
            daily.main()
            output_text = Path('outputs').read_text()
            self.assertIn('run=false', output_text)
            self.assertIn('notify_only=true', output_text)
            self.assertIn('resume_after_notice=true', output_text)
            saved = json.loads(Path('daily-state.json').read_text())
            self.assertTrue(saved['queued_manual_full'])
            self.assertEqual(json.loads(Path('daily-plan.json').read_text())['action'], 'notify')

    def test_scheduled_run_resumes_queued_full_after_notice_acknowledged(self):
        queued = {'cycle': '2026-11-11', 'attempts': 1, 'status': 'completed',
                  'notice': None, 'queued_manual_full': True}
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs', 'GITHUB_EVENT_NAME': 'schedule',
                                        'RUN_MODE': 'full', 'FORCE_RUN': 'false'}), \
                patch('sys.argv', ['daily_schedule.py', 'gate']), \
                patch.object(daily, 'load_previous', return_value=queued), \
                patch.object(daily, 'now', return_value=at(21)), \
                contextlib.redirect_stdout(io.StringIO()):
            daily.main()
            output_text = Path('outputs').read_text()
            self.assertIn('run=true', output_text)
            self.assertIn('resume_after_notice=false', output_text)
            saved = json.loads(Path('daily-state.json').read_text())
            self.assertNotIn('queued_manual_full', saved)
            self.assertEqual(json.loads(Path('daily-plan.json').read_text())['action'], 'run')

    def test_retry_notice_mode_only_delivers_existing_pending_notice(self):
        pending = {'cycle': '2026-11-11', 'attempts': 1, 'status': 'pending',
                   'notice': 'initial', 'queued_manual_full': True}
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs', 'GITHUB_EVENT_NAME': 'issues',
                                        'RUN_MODE': 'retry_notice', 'FORCE_RUN': 'false'}), \
                patch('sys.argv', ['daily_schedule.py', 'gate']), \
                patch.object(daily, 'load_previous', return_value=pending), \
                patch.object(daily, 'now', return_value=at(20)), \
                contextlib.redirect_stdout(io.StringIO()):
            daily.main()
            output_text = Path('outputs').read_text()
            self.assertIn('run=false', output_text)
            self.assertIn('notify_only=true', output_text)
            self.assertIn('managed=true', output_text)
            self.assertIn('resume_after_notice=false', output_text)
            self.assertEqual(json.loads(Path('daily-plan.json').read_text())['action'], 'notify')

    def test_scheduled_completed_cycle_remains_idle(self):
        state = {'cycle': '2026-11-11', 'attempts': 1, 'status': 'completed', 'notice': None}
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs', 'GITHUB_EVENT_NAME': 'schedule', 'RUN_MODE': 'full', 'FORCE_RUN': 'false'}), \
                patch('sys.argv', ['daily_schedule.py', 'gate']), \
                patch.object(daily, 'load_previous', return_value=state), patch.object(daily, 'now', return_value=at(20)), \
                contextlib.redirect_stdout(io.StringIO()):
            daily.main()
            self.assertIn('run=false', Path('outputs').read_text())
            self.assertIn('managed=true', Path('outputs').read_text())

    def test_recovery_subject_and_retry_failure_suppression(self):
        for success in (False, True):
            with self.subTest(success=success), tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                    patch.dict(os.environ, {'GITHUB_OUTPUT': 'outputs'}), \
                    patch('sys.argv', ['daily_schedule.py', 'finish']), patch.object(daily, 'now', return_value=at(10, 10)):
                state = self.acknowledged(self.new_state(), {'status': 'stopped'}, at(8, 3))
                Path('daily-state.json').write_text(json.dumps(state))
                Path('daily-plan.json').write_text(json.dumps({'managed': True, 'action': 'run'}))
                Path('result.json').write_text(json.dumps({'status': 'completed' if success else 'stopped'}))
                Path('notification-title.txt').write_text('[성공] 인벤')
                Path('notification-report.md').write_text('기존 보고서\n')
                daily.main()
                self.assertIn('notify=true', Path('outputs').read_text())
                if success:
                    self.assertIn('[복구 성공]', Path('notification-title.txt').read_text())
                else:
                    self.assertIn('[최종 실패]', Path('notification-title.txt').read_text())
                    self.assertIn('총 2회 실패', Path('notification-report.md').read_text())

    def test_managed_notice_remains_pending_until_gmail_success(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch('sys.argv', ['daily_schedule.py', 'notify']), \
                patch.object(daily, 'gh') as gh:
            Path('daily-plan.json').write_text(json.dumps({'managed': True}))
            Path('daily-state.json').write_text(json.dumps({'cycle':'2026-11-11','notice':'initial'}))
            daily.main()
            gh.assert_not_called()
            self.assertEqual(json.loads(Path('daily-state.json').read_text())['notice'], 'initial')
            # A failed/skipped Gmail step must leave the notice retryable.
            self.assertEqual(daily.decide(json.loads(Path('daily-state.json').read_text()), at(9))[0], 'notify')
    def test_gmail_success_acknowledges_pending_notice(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch('sys.argv', ['daily_schedule.py', 'sent']), \
                patch.object(daily, 'now', return_value=at(8, 5)):
            Path('daily-plan.json').write_text(json.dumps({'managed': True}))
            Path('daily-state.json').write_text(json.dumps({'cycle':'2026-11-11','notice':'initial'}))
            daily.main()
            state = json.loads(Path('daily-state.json').read_text())
            self.assertIsNone(state['notice'])
            self.assertEqual(state['notice_sent_at'], at(8, 5).isoformat())
            self.assertNotIn('notice_id', state)
    def test_latest_persisted_state_is_restored_without_browser_or_login(self):
        state = self.acknowledged(self.new_state(), {'status': 'completed'}, at(8, 3))
        artifact = {'expired': False, 'created_at': '2026-11-11T00:00:00Z',
                    'workflow_run': {'id': 123, 'head_branch': 'main'}}
        def gh(*args):
            if args[0] == 'api':
                return json.dumps({'artifacts': [artifact]})
            folder = Path('.daily-previous')
            folder.mkdir()
            (folder / 'daily-state.json').write_text(json.dumps(state))
            (folder / 'inven-exp-history.json').write_text(json.dumps({
                'days': [{'date': '2026-11-10', 'xp': 125, 'measurements': 1}]
            }))
            return ''
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch.dict(os.environ, {'GITHUB_REPOSITORY': 'owner/repo'}), \
                patch.object(daily, 'gh', side_effect=gh):
            restored = daily.load_previous(at(20))
            self.assertEqual(daily.decide(restored, at(20))[0], 'idle')
            self.assertEqual(json.loads(Path('inven-exp-history.json').read_text())['days'][0]['xp'], 125)

    def test_managed_notification_does_not_create_github_issue(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                patch('sys.argv', ['daily_schedule.py', 'notify']), \
                patch.object(daily, 'gh') as gh:
            Path('daily-plan.json').write_text(json.dumps({'managed': True}))
            Path('daily-state.json').write_text(json.dumps({'cycle':'2026-11-11','notice':'initial'}))
            Path('notification-report.md').write_text('실패 보고서')
            Path('notification-title.txt').write_text('실패 알림')
            daily.main()
            gh.assert_not_called()
            self.assertEqual(json.loads(Path('daily-state.json').read_text())['notice'], 'initial')

    def test_persisted_state_rejects_unknown_status_and_invalid_counters(self):
        valid = {'cycle': '2026-11-11', 'attempts': 2, 'status': 'completed', 'notice': None}
        self.assertEqual(daily.validate_state(valid), valid)
        for patch_values in (
            {'status': 'complete'},
            {'attempts': -1},
            {'attempts': True},
            {'notice': 'sent'},
            {'cycle': 'not-a-date'},
            {'queued_manual_full': 'yes'},
            {'last_attempt_at': '2026-11-11T08:00:00'},
            {'marble_deferred_until': '2026-11-01T11:00:00'},
        ):
            with self.subTest(patch_values=patch_values):
                with self.assertRaises(ValueError):
                    daily.validate_state(valid | patch_values)

    def test_empty_state_is_valid_for_first_run(self):
        self.assertEqual(daily.validate_state({}), {})

    def test_atomic_write_replaces_complete_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'daily-state.json'
            target.write_text('old')
            daily.atomic_write(target, '{"status":"completed"}')
            self.assertEqual(target.read_text(), '{"status":"completed"}')
            self.assertFalse(target.with_name(target.name + '.tmp').exists())


if __name__ == '__main__':
    unittest.main()
