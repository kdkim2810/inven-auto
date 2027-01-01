"""Persist daily attempt state; run at 08:00 and retry once at 09:00 KST.

Inven resets connections from some GitHub runners. When that happens on the login
page, before credentials are sent, the run is repeated on a fresh runner instead.

On the 1st of each month marble is unavailable 03:50-11:00 KST for its regular
information reset. That window defers marble instead of failing: the cycle stays
pending without consuming an attempt, and the first hourly slot at/after 11:00
reruns (attendance is idempotent, so only marble is newly processed).
"""
import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid
from zoneinfo import ZoneInfo

from reporting import GUIDES, TERMINAL_CODES

KST = ZoneInfo('Asia/Seoul')
STATE = Path('daily-state.json')
PLAN = Path('daily-plan.json')
ARTIFACT = 'inven-daily-state'
LOGIN_PHASE = '인벤 로그인 페이지 연결'
MAX_CONNECT_RETRIES = 3


def now():
    return datetime.now(KST)


def atomic_write(path, content):
    """Replace a small state file atomically so an interrupted write cannot truncate it."""
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def validate_state(state):
    """Fail closed on malformed persisted state; never interpret corruption as a fresh run."""
    if state == {}:
        return state
    required = {'cycle', 'attempts', 'status', 'notice'}
    if not isinstance(state, dict) or not required <= state.keys():
        raise ValueError('Invalid daily state; stop rather than repeat a completed run')
    try:
        datetime.strptime(state['cycle'], '%Y-%m-%d')
    except (TypeError, ValueError):
        raise ValueError('Invalid daily state cycle; stop rather than repeat a completed run') from None
    if isinstance(state['attempts'], bool) or not isinstance(state['attempts'], int) or state['attempts'] < 0:
        raise ValueError('Invalid daily state attempt count; stop rather than repeat a completed run')
    if state['status'] not in ('pending', 'completed'):
        raise ValueError('Invalid daily state status; stop rather than repeat a completed run')
    if state['notice'] not in (None, 'initial', 'recovered', 'failed'):
        raise ValueError('Invalid daily state notice; stop rather than lose a pending notification')
    if 'notice_id' in state and (not isinstance(state['notice_id'], str) or not state['notice_id'].strip()):
        raise ValueError('Invalid daily state notice ID; stop rather than risk duplicate delivery')
    for key in ('last_attempt_at', 'notice_sent_at', 'marble_deferred_until'):
        if key in state:
            try:
                stamp = datetime.fromisoformat(state[key])
                if stamp.tzinfo is None:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValueError(f'Invalid daily state timestamp ({key}); stop rather than repeat work') from None
    if 'stop_reason' in state and state['stop_reason'] not in TERMINAL_CODES:
        raise ValueError('Invalid daily state stop reason; stop rather than repeat a blocked login')
    retries = state.get('connect_retries', 0)
    if isinstance(retries, bool) or not isinstance(retries, int) or not 0 <= retries <= MAX_CONNECT_RETRIES:
        raise ValueError('Invalid connection retry count; stop rather than retry without a limit')
    if 'retry_queued' in state and not isinstance(state['retry_queued'], bool):
        raise ValueError('Invalid queued retry flag; stop rather than repeat work')
    if 'queued_manual_full' in state and not isinstance(state['queued_manual_full'], bool):
        raise ValueError('Invalid queued manual FULL flag; stop rather than lose the request')
    return state


def cycle_at(current):
    current = current.astimezone(KST)
    return (current.date() - timedelta(days=current.hour < 8)).isoformat()


def decide(state, current):
    # Pending mail must survive day rollover; never discard a notice before Gmail acknowledges it.
    if state and state.get('notice'):
        return 'notify', state
    cycle = cycle_at(current)
    if not state or state.get('cycle') != cycle:
        if current.astimezone(KST).hour < 8:
            return 'idle', state
        state = {'cycle': cycle, 'attempts': 0, 'status': 'pending', 'notice': None}
    if state.get('status') == 'completed' or state.get('stop_reason'):
        return 'idle', state
    if state.get('marble_deferred_until'):
        # Monthly marble reset: wait out the window, then run even if the
        # ordinary attempts are exhausted; the deferral itself is no failure.
        resume = datetime.fromisoformat(state['marble_deferred_until'])
        return ('run' if current >= resume else 'idle'), state
    # A queued fresh-runner retry that never started falls back to the hourly tick.
    exhausted = state.get('attempts', 0) >= 2 and not state.get('retry_queued')
    if exhausted:
        return 'idle', state
    if state.get('last_attempt_at'):
        last = datetime.fromisoformat(state['last_attempt_at'])
        # Permit exactly one retry at the next hourly slot (09:00 KST).
        due = last.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        if current < due:
            return 'idle', state
    return 'run', state


def failed_before_login(result):
    """Only a dropped login-page load, where no credential, reward or purchase was sent."""
    if not isinstance(result, dict) or result.get('login_request_submitted'):
        return False
    problem, network = result.get('failure'), result.get('network_diagnostic')
    return (isinstance(problem, dict) and problem.get('code') == 'NETWORK' and
            isinstance(network, dict) and network.get('phase') == LOGIN_PHASE and
            result.get('phase') == LOGIN_PHASE)


def deferred_until(result):
    """Resume time when marble was deferred for the monthly reset, else None."""
    if not isinstance(result, dict) or result.get('status') != 'deferred' or result.get('failure'):
        return None
    try:
        resume = datetime.fromisoformat(result['marble_deferred_until'])
    except (KeyError, TypeError, ValueError):
        return None
    return resume if resume.tzinfo is not None else None


def finish(state, result, current):
    state = dict(state)
    retries = state.pop('connect_retries', 0)
    state.pop('retry_queued', None)
    resume = deferred_until(result)
    if resume is not None:
        # Not a failure and not an attempt: keep the cycle pending, send no
        # mail, and let decide() rerun at the first slot at/after resume.
        state['status'] = 'pending'
        state['notice'] = None
        state.pop('notice_id', None)
        state.pop('stop_reason', None)
        state['marble_deferred_until'] = resume.isoformat(timespec='seconds')
        state['last_attempt_at'] = current.isoformat()
        return state
    state.pop('marble_deferred_until', None)
    first = state['attempts'] == 0
    state['attempts'] += 1
    state['last_attempt_at'] = current.isoformat()
    state.pop('stop_reason', None)
    success = isinstance(result, dict) and result.get('status') == 'completed' and not result.get('failure')
    state['status'] = 'completed' if success else 'pending'
    if success:
        state['notice'] = 'initial' if first else 'recovered'
    else:
        # Wait for the 09:00 retry; after two failures send one final email.
        # States only the user can resolve skip the retry and are mailed now.
        problem = result.get('failure') if isinstance(result, dict) else None
        code = problem.get('code') if isinstance(problem, dict) else None
        if code in TERMINAL_CODES:
            state['stop_reason'] = code
        if failed_before_login(result) and retries < MAX_CONNECT_RETRIES:
            state['connect_retries'] = retries + 1
            state['retry_queued'] = True
            state['notice'] = None
        else:
            state['notice'] = 'failed' if state['attempts'] >= 2 or code in TERMINAL_CODES else None
    if state['notice']:
        # New notices get unique IDs; hourly retries retain the persisted ID.
        state['notice_id'] = uuid.uuid4().hex
    else:
        state.pop('notice_id', None)
    return state


def gh(*args):
    return subprocess.run(['gh', *args], check=True, capture_output=True, text=True, timeout=60).stdout


def bootstrap(result, current):
    if not isinstance(result, dict) or result.get('is_simulation'):
        return {}
    try:
        stamp = datetime.fromisoformat(result['started_at'])
        if stamp.tzinfo is None or cycle_at(stamp) != cycle_at(current):
            return {}
    except (KeyError, ValueError, TypeError):
        return {}
    state = {'cycle': cycle_at(current), 'attempts': 0, 'notice': None}
    state = finish(state, result, stamp)
    state['notice'] = None  # The old workflow already mailed this result.
    state.pop('notice_id', None)
    return state


def restore_notice(folder, state):
    """Restore a pending notice; the public state artifact omits the full report."""
    names = ('notification-report.md', 'notification-title.txt')
    if all((folder / name).is_file() for name in names):
        for name in names:
            shutil.copyfile(folder / name, name)
        return
    label = '실패' if state['notice'] == 'failed' else '성공'
    lines = [f'### {label} | 인벤 출석·마블', '',
             f"- **처리 내용:** {state['cycle']} 회차 결과 메일이 늦게 전달되었습니다.", '',
             '#### 지연된 결과 안내', '',
             f"- {state['cycle']} 회차 결과: {label} (시도 {state['attempts']}회)",
             '- 상세 보고서는 공개 저장소에 보관하지 않아 이 메일에 포함하지 못했습니다.']
    if state.get('stop_reason'):
        lines.append('- 원인: ' + GUIDES[state['stop_reason']][0])
    lines.append('- 출석·보상·구매 내역은 인벤에서 직접 확인하세요.')
    atomic_write('notification-report.md', '\n'.join(lines) + '\n')
    atomic_write('notification-title.txt', f'[{label}] 인벤 출석·마블 | 지연된 결과 안내\n')


def load_previous(current):
    repo = os.environ['GITHUB_REPOSITORY']
    payload = json.loads(gh('api', f'repos/{repo}/actions/artifacts?name={ARTIFACT}&per_page=20'))
    candidates = [a for a in payload['artifacts'] if not a['expired'] and
                  a.get('workflow_run', {}).get('head_branch') == 'main']
    folder = Path('.daily-previous')
    if candidates:
        artifact = max(candidates, key=lambda a: a['created_at'])
        gh('run', 'download', str(artifact['workflow_run']['id']), '--name', ARTIFACT, '--dir', str(folder))
        state = json.loads((folder / STATE.name).read_text())
        validate_state(state)
        # Keep the verified EXP history beside the durable daily-state artifact.
        # The checked-in seed remains a fallback for deployments predating this file.
        history = folder / 'inven-exp-history.json'
        if history.is_file():
            temporary = Path('inven-exp-history.json.tmp')
            shutil.copyfile(history, temporary)
            os.replace(temporary, Path('inven-exp-history.json'))
        if state.get('notice'):
            restore_notice(folder, state)
        return state
    # Migrate an existing deployment without replaying today's completed work.
    runs = json.loads(gh('api', f'repos/{repo}/actions/workflows/inven.yml/runs?branch=main&per_page=20'))
    for run in runs['workflow_runs']:
        if (run['status'] != 'completed' or str(run['id']) == os.getenv('GITHUB_RUN_ID') or
                not run.get('display_title', '').endswith((' · full', ' · free'))):
            continue
        artifacts = json.loads(gh('api', f'repos/{repo}/actions/runs/{run["id"]}/artifacts'))['artifacts']
        matches = [a for a in artifacts if not a['expired'] and a['name'].startswith('inven-result-')]
        if not matches:
            continue
        artifact = max(matches, key=lambda a: a['created_at'])
        gh('run', 'download', str(run['id']), '--name', artifact['name'], '--dir', str(folder))
        file = folder / 'result.json'
        return bootstrap(json.loads(file.read_text()), current) if file.exists() else {}
    return {}


def output(**values):
    with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
        for key, value in values.items():
            stream.write(f'{key}={str(value).lower() if isinstance(value, bool) else value}\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['gate', 'finish', 'notify', 'sent'])
    args = parser.parse_args()
    current = now()
    mode = os.getenv('RUN_MODE', 'full')
    managed = mode in ('full', 'free', 'retry_notice')
    manual_execution = (os.getenv('GITHUB_EVENT_NAME') == 'workflow_dispatch' and
                        managed and mode != 'retry_notice')
    force_execution = os.getenv('FORCE_RUN') == 'true' or manual_execution
    if args.command == 'gate':
        if not managed:
            atomic_write(PLAN, json.dumps({'managed': False, 'action': 'run'}))
            output(run=True, notify_only=False, managed=False)
            return
        state = load_previous(current)
        if state.get('notice') and not state.get('notice_id'):
            # Migrate pending notices from older deployments and persist one stable retry ID.
            state['notice_id'] = uuid.uuid4().hex
        if mode == 'retry_notice':
            # Safe operator path: deliver only an already-pending notice.
            # Never run site actions or automatically resume queued FULL work.
            action = 'notify' if state.get('notice') else 'idle'
        elif force_execution:
            # An explicit manual FULL/FREE request is an operator command, not a
            # scheduled tick. Preserve a pending email first; otherwise run now
            # even when today's scheduled cycle is already marked completed.
            if state.get('notice'):
                if mode == 'full':
                    state['queued_manual_full'] = True
                action = 'notify'
            else:
                if not state or state.get('cycle') != cycle_at(current):
                    state = {'cycle': cycle_at(current), 'attempts': 0, 'status': 'pending', 'notice': None}
                state.pop('queued_manual_full', None)
                action = 'run'
        elif state.get('queued_manual_full') and not state.get('notice'):
            # Recover a queued operator request if dispatching the follow-up run
            # failed after the pending notification had already been delivered.
            state.pop('queued_manual_full', None)
            action = 'run'
        else:
            action, state = decide(state, current)
        resume_after_notice = bool(state.get('queued_manual_full')) and mode != 'retry_notice'
        atomic_write(STATE, json.dumps(state, ensure_ascii=False))
        atomic_write(PLAN, json.dumps({'managed': True, 'action': action}))
        output(run=action == 'run', notify_only=action == 'notify', managed=True,
               resume_after_notice=resume_after_notice)
        print('예약 판단:', action, '| 회차:', state.get('cycle', '08시 대기'))
        return
    plan = json.loads(PLAN.read_text())
    if args.command == 'finish':
        if not plan['managed']:
            output(notify=True)
            return
        if plan['action'] != 'run':
            state = json.loads(STATE.read_text()) if STATE.exists() else {}
            report_id = state.get('notice_id', '') if state.get('notice') else ''
            output(notify=plan['action'] == 'notify', report_id=report_id)
            return
        result = json.loads(Path('result.json').read_text())
        previous = json.loads(STATE.read_text())
        was_deferred = bool(previous.get('marble_deferred_until'))
        state = finish(previous, result, current)
        atomic_write(STATE, json.dumps(state, ensure_ascii=False))
        if state['notice'] == 'recovered':
            suffix = ' · 해피대낙 세션 갱신 필요' if '해피대낙 세션 갱신 필요' in Path('notification-title.txt').read_text() else ''
            atomic_write(Path('notification-title.txt'), f'[복구 성공] 인벤 출석·마블 | {state["attempts"]}번째 시도 성공{suffix}\n')
        elif state['notice'] == 'failed':
            cause = '재시도 중단: ' + GUIDES[state['stop_reason']][0] if state.get('stop_reason') else f'{state["attempts"]}회 시도 후 실패'
            atomic_write(Path('notification-title.txt'), f'[최종 실패] 인벤 출석·마블 | {cause}\n')
        if state['notice']:
            with open('notification-report.md', 'a') as stream:
                stream.write('\n#### 예약 실행\n\n')
                stream.write(f'- 이번 회차 시도: {state["attempts"]}회\n')
                if was_deferred:
                    stream.write('- 매월 1일 정기 정보 갱신으로 11:00 이후로 연기했던 마블을 이번 실행에서 처리했습니다.\n'
                                 if state['status'] == 'completed' else
                                 '- 매월 1일 정기 정보 갱신으로 연기했던 마블 실행 결과입니다.\n')
                if state.get('stop_reason'):
                    stream.write('- 다시 시도해도 해결되지 않는 상태라 이번 회차의 예약 재시도를 중단했습니다. 위 확인할 사항을 처리한 뒤 직접 실행하세요.\n')
                elif state['notice'] == 'failed':
                    stream.write(f'- 재시도까지 총 {state["attempts"]}회 실패했습니다. 이번 회차의 자동 재시도는 중단했으며, 아래 실행 상세에서 원인을 확인할 수 있습니다.\n')
                elif state['status'] == 'completed':
                    stream.write('- 처리 완료. 다음 정규 실행은 오전 8시입니다.\n')
                else:
                    stream.write('- 재시도에서 복구에 성공했습니다.\n')
        report_id = state.get('notice_id', '') if state.get('notice') else ''
        output(notify=bool(state['notice']), report_id=report_id,
               retry=bool(state.get('retry_queued')), retry_number=state.get('connect_retries', 0))
        return
    if not plan['managed']:
        if args.command == 'notify':
            gh('issue', 'create', '--title', Path('notification-title.txt').read_text().strip(),
               '--body-file', 'notification-report.md', '--assignee', os.environ['GITHUB_REPOSITORY_OWNER'])
        return
    state = json.loads(STATE.read_text())
    if not state.get('notice'):
        return
    if args.command == 'sent':
        # Acknowledge the notice only after Gmail confirms successful delivery.
        state['notice'] = None
        state.pop('notice_id', None)
        state['notice_sent_at'] = now().isoformat(timespec='seconds')
        atomic_write(STATE, json.dumps(state, ensure_ascii=False))
        print('GMAIL_NOTICE_ACKNOWLEDGED')
        return
    # Keep the notice pending until the Gmail sender succeeds. If rendering or
    # delivery fails, the next hourly run retries the same report without rerunning site actions.


if __name__ == '__main__':
    main()
