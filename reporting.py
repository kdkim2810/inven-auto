"""Sanitized, nontechnical failure reports. No raw exceptions or site content."""
import json
import os
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

# Repeating the same credentials cannot fix these; the user has to act first.
TERMINAL_CODES = frozenset({
    'CONFIG_MISSING', 'PASSWORD_CHANGE_REQUIRED', 'CAPTCHA_REQUIRED', 'SESSION_EXPIRED'})

GUIDES = {
    'PASSWORD_CHANGE_REQUIRED': ('인벤이 비밀번호 변경을 요구해 로그인하지 못했습니다.', '비밀번호 변경 안내가 표시됐고 본인 계정이 확인되지 않았습니다. 다시 시도해도 같은 화면이 나올 가능성이 큽니다.', ['인벤에 직접 로그인해 비밀번호 변경 화면을 처리하세요.', '비밀번호를 바꿨다면 GitHub Secrets의 INVEN_PASSWORD를 직접 갱신하세요. 채팅이나 이슈에는 적지 마세요.', 'Actions에서 mode=check로 로그인만 점검하세요.']),
    'CAPTCHA_REQUIRED': ('인벤이 캡차(자동입력 방지) 확인을 요구해 멈췄습니다.', '반복 접속이나 새로운 접속 환경 때문에 사람 확인이 필요할 수 있습니다. 프로그램은 캡차를 풀거나 우회하지 않습니다.', ['반복 실행하지 말고 인벤에 직접 로그인해 캡차가 나오는지 확인하세요.', '직접 로그인이 정상이면 시간을 두고 mode=check로 점검하세요.']),
    'SESSION_EXPIRED': ('작업 도중 로그인 상태가 풀렸습니다.', '세션 만료 또는 다른 곳에서의 로그인·비밀번호 변경일 수 있습니다. 일부 작업은 이미 처리되었을 수 있습니다.', ['아래 완료된 작업과 인벤 마블의 보상·구매 내역을 먼저 확인하세요.', '인벤에 직접 로그인해 추가 인증이나 안내가 있는지 확인하세요.', '확인 뒤 mode=check로 점검하고, 정상이면 직접 다시 실행하세요.']),
    'SITE_MAINTENANCE': ('인벤 점검 중으로 해당 작업을 건너뛰었습니다.', '사이트의 현재 점검 안내를 확인했습니다. 매월 1일 03:50~11:00(한국시간) 마블 정기 정보 갱신은 실패로 처리하지 않고 11:00 이후 첫 시간 슬롯으로 연기합니다.', ['점검이 끝나면 다음 시간 슬롯 예약에서 다시 확인합니다.', '비밀번호 변경이나 주사위 재구매는 필요하지 않습니다.']),
    'NOTES_READ': ('출석 보상 쪽지의 읽음 처리를 완료하지 못했습니다.', '쪽지함 화면 변경, 로그인 상태 또는 목록·읽음 확인 지연일 수 있습니다. 출석과 마블 결과는 아래 완료 내역을 따로 확인하세요.', ['인벤 쪽지함에서 오늘 관리자가 보낸 [인벤 출석체크] 보상 쪽지가 읽음 상태인지 확인하세요.', '이미 받은 보상을 다시 받거나 주사위를 다시 구매할 필요는 없습니다.', '반복되면 실행 링크와 중단 단계를 보내 쪽지함 처리 수정을 요청하세요.']),
    'CONFIG_MISSING': ('인벤 로그인 정보가 등록되지 않았습니다.', 'GitHub에 저장된 아이디 또는 비밀번호가 비어 있을 수 있습니다.', ['저장소 Settings → Secrets and variables → Actions를 여세요.', 'INVEN_ID와 INVEN_PASSWORD를 직접 등록하거나 수정하세요. 채팅이나 이슈에는 적지 마세요.', 'Actions에서 mode=check로 로그인만 점검하세요.']),
    'AUTH_FAILED': ('로그인을 완료하지 못했습니다.', '비밀번호 변경, 추가 인증 또는 인벤의 일시적인 로그인 오류일 수 있습니다. 비밀번호 오류로 단정하지 않습니다.', ['직접 인벤에 로그인해 아이디·비밀번호와 추가 인증 여부를 확인하세요.', '비밀번호를 바꿨다면 GitHub의 INVEN_PASSWORD를 직접 갱신하세요.', '로그인이 정상인 것을 확인한 뒤 Actions에서 mode=check를 실행하세요.']),
    'ACCOUNT_CHECK': ('로그인한 계정 확인에 실패했습니다.', '닉네임 변경 또는 출석 화면 변경일 수 있습니다.', ['인벤에서 본인 닉네임을 확인하세요.', '닉네임이 바뀌었다면 GitHub Variables의 INVEN_NICKNAME을 갱신하세요.', '닉네임이 맞으면 이 보고서 링크를 보내 프로그램 수정을 요청하세요.']),
    'AUTH_REQUIRED': ('인벤이 로그인 또는 추가 인증을 요구했습니다.', '세션 만료나 보안 인증이 필요할 수 있습니다.', ['직접 인벤에 접속해 추가 인증 또는 안내를 확인하세요.', '인증 우회나 반복 로그인을 시도하지 마세요.', '정상 접속을 확인한 뒤 mode=check로 점검하세요.']),
    'SITE_BLOCKED': ('사이트의 접근 제한 안내를 확인했습니다.', '인벤이 이 실행의 접근을 제한하거나 보안 확인을 요구했습니다.', ['반복 실행하지 말고 직접 인벤의 안내를 확인하세요.', '이 보고서 링크로 접근 제한 문제를 문의하세요. 자동 우회하지 않습니다.']),
    'SITE_ERROR': ('인벤이 처리 오류를 표시했습니다.', '인벤 서버의 일시적인 오류일 수 있습니다. 주사위가 이미 처리되었을 가능성도 있습니다.', ['인벤 마블의 보상 내역과 남은 주사위를 먼저 확인하세요.', '추가 구매가 있었다면 구매비와 보상을 확인한 뒤 재실행 여부를 결정하세요.', '계속 발생하면 이 보고서 링크를 보내 수정 또는 사이트 확인을 요청하세요.']),
    'BALANCE_LOW': ('추가 주사위를 살 이니가 부족합니다.', '무료 주사위는 이미 처리되었을 수 있습니다.', ['인벤에서 이니 잔액을 확인하세요.', '추가 주사위는 1회 100이니, 최대 200이니가 필요합니다.', '지출을 원하지 않으면 mode=free로 무료 주사위만 실행하세요.']),
    'PURCHASE_LIMIT': ('구매 가격 또는 지출 한도가 맞지 않아 멈췄습니다.', '기존 100이니 가격이나 하루 최대 200이니 조건과 다를 수 있습니다.', ['인벤의 실제 주사위 가격과 오늘 구매 내역을 확인하세요.', '가격이 바뀌었다면 프로그램 수정 전까지 추가 구매하지 마세요.']),
    'PURCHASE_UNCERTAIN': ('추가 주사위 구매 결과를 확정하지 못했습니다.', '버튼 클릭 뒤 응답이 끊겼거나 구매 기록과 사용 결과가 다를 수 있습니다.', ['인벤 마블의 보상 내역에서 구매와 사용 기록을 확인하세요.', '이니가 차감되었는지 확인하기 전에는 다시 구매하지 마세요.', '보고서 링크를 보내 확인을 요청하세요.']),
    'HISTORY_MISMATCH': ('보상 기록을 정확하게 계산하지 못했습니다.', '월 초기화, 기록 누락, 화면 변경 또는 다른 동시 실행이 원인일 수 있습니다.', ['인벤 마블의 보상 내역과 이번 실행의 무료·추가 사용 횟수를 비교하세요.', '수치를 확인하지 못한 항목은 0으로 계산하지 않았습니다.', '이 보고서 링크로 기록 계산 수정을 요청하세요.']),
    'TIMEOUT': ('화면이나 처리 결과가 제한 시간 안에 확인되지 않았습니다.', '사이트 지연 또는 화면 구조 변경일 수 있습니다. 클릭한 작업이 이미 처리되었을 수도 있습니다.', ['아래 중단 단계와 완료된 작업을 먼저 확인하세요.', '출석·주사위를 클릭한 단계라면 인벤에서 완료 여부와 구매 내역을 먼저 확인하세요.', '정상 접속이 가능하면 mode=check로 점검하고, 반복되면 이 보고서 링크로 수정을 요청하세요.']),
    'UI_CHANGED': ('화면에서 필요한 항목을 찾거나 읽지 못했습니다.', '인벤 화면 구조가 바뀌었거나 내용이 아직 로딩되지 않았을 수 있습니다.', ['직접 인벤 화면이 정상인지 확인하세요.', '이 보고서 링크와 중단 단계를 보내 프로그램 수정을 요청하세요. 비밀번호는 보내지 마세요.']),
    'NETWORK': ('인벤 페이지 연결을 완료하지 못했습니다.', '사이트 또는 실행 서버의 연결 문제일 수 있습니다.', ['직접 인벤에 정상 접속되는지 확인하세요.', '정상이라면 잠시 후 mode=check로 점검하세요.', '계속 실패하면 보고서 링크로 연결 문제를 문의하세요.']),
    'BROWSER_SETUP': ('실행용 브라우저를 시작하지 못했습니다.', 'GitHub 실행 환경 또는 브라우저 설치 문제일 수 있습니다.', ['인벤 비밀번호를 변경할 필요는 없습니다.', '보고서 링크를 보내 실행 환경 수정을 요청하세요.']),
    'INFRA_INSTALL': ('자동화 실행에 필요한 프로그램 설치에 실패했습니다.', 'GitHub 서버 또는 프로그램 다운로드 문제일 수 있습니다. 인벤 보상 작업은 시작하지 않았습니다.', ['인벤 아이디·비밀번호를 바꾸지 마세요.', '잠시 후 다시 실행하거나, 반복되면 보고서 링크로 설치 문제를 문의하세요.']),
    'INFRA_TEST': ('프로그램의 사전 검사에 실패했습니다.', '계산·지출 한도 검사에서 문제가 발견되어 인벤 작업을 시작하지 않았습니다.', ['인벤에서 별도 조치를 할 필요는 없습니다.', '보고서 링크를 보내 코드 수정을 요청하세요.']),
    'INFRA_RUN': ('프로그램 실행을 완료하지 못했습니다.', '결과 파일을 만들기 전에 실행이 끝났습니다. 실행 내역 확인이 필요합니다.', ['인벤 보상 내역과 구매 기록을 먼저 확인하세요.', '보고서 링크를 보내 실행 오류 확인을 요청하세요.']),
    'PROCESS_STOPPED': ('예상과 다른 응답 때문에 작업을 멈췄습니다.', '화면이나 처리 방식이 달라졌을 수 있습니다.', ['아래 중단 단계와 확인된 상황을 확인하세요.', '구매를 눌렀다면 구매 내역을 확인하기 전까지 재구매하지 마세요.', '이 보고서 링크를 보내 확인을 요청하세요.']),
    'TEST_FAILURE': ('오류 알림 기능을 시험한 결과입니다.', '의도적으로 만든 모의 오류이며 인벤에 접속하거나 보상을 사용하지 않았습니다.', ['알림 메일에 중단 단계·원인·해결 순서가 보이는지 확인하세요.', '이 모의 오류는 계정 문제가 아니므로 비밀번호를 바꾸거나 인벤에서 조치할 필요가 없습니다.']),
}


def failure(report, code, observed=None, exception_type=None):
    if code not in GUIDES:
        code = 'PROCESS_STOPPED'
    title, cause, actions = GUIDES[code]
    report.update(status='stopped', failure={'code': code, 'title': title,
                  'cause': cause, 'actions': actions,
                  'observed': observed or title,
                  'exception_type': exception_type if exception_type in
                  {'TimeoutError', 'Error', 'ValueError', 'ImportError', 'OSError'} else None})
    return report


def notification_label(report):
    f = report.get('failure')
    if f:
        return '점검으로 건너뜀' if f['code'] == 'SITE_MAINTENANCE' else '실패'
    return {'completed': '성공', 'check_passed': '연결 검사 성공',
            'deferred': '마블 연기'}.get(report.get('status'), '결과 확인 필요')


def notification_title(report):
    label = notification_label(report)
    if report.get('is_simulation'):
        label = '테스트/' + label
    stamp = report.get('started_at', '')
    try:
        stamp = datetime.fromisoformat(stamp).strftime('%m/%d %H:%M')
    except (ValueError, TypeError):
        stamp = '시각 확인 불가'
    f = report.get('failure')
    if f:
        detail = '인벤 점검 중' if f['code'] == 'SITE_MAINTENANCE' else report.get('phase', '실행 준비')
    elif report.get('status') == 'deferred':
        detail = '11:00 이후 마블 수행 예정'
    elif report.get('status') == 'check_passed':
        detail = '보상·구매·쪽지 읽음 처리 없음'
    elif report.get('marble_gross_ini') is not None and report.get('purchase_cost') is not None:
        detail = f"순이니 {report['marble_gross_ini'] - report['purchase_cost']:+,}"
    else:
        detail = '상세 결과 확인'
    return f'[{label}] 인벤 출석·마블 | {stamp} 한국 | {detail}'.replace('\n', ' ')[:180]


def render(report):
    f = report.get('failure')
    label = notification_label(report)
    lines = ['### ' + label + ' | 인벤 출석·마블', '']
    if report.get('is_simulation'):
        lines += ['**알림 양식 테스트입니다. 아래 횟수·보상은 예시이며 인벤에 접속하거나 보상·구매·쪽지 처리를 하지 않았습니다.**', '']
    if f:
        lines += ['**결과: ' + f['title'] + '**']
    elif report.get('status') == 'completed':
        lines += ['**결과: 이번 실행을 정상적으로 마쳤습니다.**']
        if (report.get('free_rolls') == 0 and report.get('paid_rolls') == 0
                and report.get('purchase_cost') == 0 and '이미 출석' in report.get('attendance', '')
                and '이미 읽' in report.get('notes', '')):
            lines += ['중복 방지 정상: 이미 처리된 출석·주사위·쪽지를 다시 처리하거나 구매하지 않았습니다.']
    elif report.get('status') == 'deferred':
        lines += ['**결과: 출석 등 나머지 작업은 마쳤고, 마블은 매월 1일 정기 정보 갱신(03:50~11:00)으로 11:00 이후 첫 시간 슬롯으로 연기했습니다. 실패가 아니며, 연기만으로는 메일을 보내지 않습니다.**']
    elif report.get('status') == 'check_passed':
        lines += ['**결과: 연결 검사 성공. 출석 보상·주사위·쪽지 읽음 처리는 하지 않았습니다.**']
    else:
        lines += ['**결과를 확정하지 못했습니다. 성공으로 간주하지 마세요.**']
    stamp = report.get('started_at', '확인 불가')
    try:
        stamp = datetime.fromisoformat(stamp).strftime('%Y-%m-%d %H:%M:%S')
    except (ValueError, TypeError):
        pass
    lines += ['', '**실행 시각:** ' + stamp + ' (한국)', '']
    if f:
        lines += ['', '#### 중단 단계',
                  '**' + report.get('phase', '실행 준비') + '** — ' + f['title'],
                  '', '확인된 상황: ' + f['observed'], '',
                  '가능한 원인: ' + f['cause'], '', '#### 확인할 사항']
        lines += [str(i) + '. ' + a for i, a in enumerate(f['actions'], 1)]
    def cell(value):
        return str(value).replace('|', r'\|').replace('\n', ' ')
    progress = report.get('experience_progress') or report.get('experience_after')
    if progress:
        lines += ['', '#### 인벤 레벨·경험치', '',
                  f"- **현재 레벨:** Lv{progress['level']}",
                  f"- **현재 경험치:** {progress['current']:,} / {progress['total']:,} ({progress['percent']}%) · 다음 레벨까지 {progress['total'] - progress['current']:,} EXP"]
        detail = report.get('experience_progress', {})
        if detail.get('earned_run') is not None:
            lines.append(f"- **이번 자동화 획득 경험치:** {detail['earned_run']:,} EXP")
        if detail.get('earned_today') is not None:
            lines.append(f"- **오늘 로그인·마블 누적:** {detail['earned_today']:,} EXP")
        if detail.get('average_daily') is not None:
            lines.append(f"- **최근 {detail['average_days']}일 일평균:** {detail['average_daily']:,.1f} EXP · 다음 레벨 예상 {detail['eta_days']}일" if detail.get('eta_days') is not None else f"- **최근 {detail['average_days']}일 일평균:** {detail['average_daily']:,.1f} EXP · 예상 일수 계산 대기")
        elif detail.get('average_days'):
            lines.append(f"- **레벨업 예상:** 경험치 통계 수집 중 ({detail['average_days']}일 기록; 3일 이상부터 계산)")
        elif report.get('experience_progress_status'):
            lines.append('- ' + report['experience_progress_status'])
    elif report.get('experience_progress_status'):
        lines += ['', '#### 인벤 레벨·경험치', '',
                  '- ' + report['experience_progress_status']]
    check_only = bool(report.get('check_only') or report.get('status') == 'check_passed')
    lines += ['#### 처리 결과', '',
              '- **로그인:** ' + cell(report.get('login', '시작 전')),
              '- **출석:** ' + cell(report.get('attendance', '시작 전')),
              '- **마블:** ' + cell(report.get('marble', '시작 전')),
              '- **보상 쪽지:** ' + cell(report.get('notes', '시작 전')) + f" · 새로 읽음 {report.get('notes_read', 0)}통"]
    if check_only:
        lines += ['', '**읽기 전용 점검:** 출석 도장·주사위 사용/구매·보상 쪽지 읽음 처리는 실행하지 않았습니다.']
    else:
        lines += [f"- **주사위:** 무료 {report.get('free_rolls',0)}회 / 추가 {report.get('paid_rolls',0)}회", '',
                  '#### 이번 실행 보상', '',
                  '이번 실행에서 새로 확인된 보상만 표시합니다. 이전 실행분은 오늘 마블 누적에 포함됩니다.', '',
                  '- **출석:** ' + cell(report.get('attendance_reward_label', '이번 실행에서 별도 보상 수치 확인 없음')) + ' (마블과 별도)']
        net = report.get('marble_net')
        gross, cost = report.get('marble_gross_ini'), report.get('purchase_cost')
        if net is not None and gross is not None and cost is not None:
            # Calculate from confirmed income and cost, never from a cached net.
            lines += [f"- **마블 순보상:** 경험치 {net['experience']} · 베니 {net['beni']} · **이니 {gross - cost:+,}**",
                      f"- **이니 정산:** 획득 {gross:,} − 구매비 {cost:,} = **순이니 {gross - cost:+,}**"]
        elif report.get('status') == 'deferred':
            lines += ['- 마블 순보상: 11:00 이후 수행 예정이라 아직 없음', '',
                      '- 실제 구매비: 0이니 (연기된 실행에서는 구매하지 않음)']
        else:
            lines += ['- 마블 순보상: 확인 불가 (0으로 간주하지 않음)', '']
            if cost is not None:
                lines.append(f'- 기록으로 확인된 실제 구매비: {cost:,}이니')
            else:
                lines += ['- 실제 구매비: 확인 불가 (0으로 간주하지 않음)',
                          f"- 구매 확인창 승인 금액: {report.get('purchase_reserved',0)}이니 (실제 차감 확정액과 다를 수 있음)"]
        day = report.get('marble_day_net')
        if day is not None:
            day_gross, day_cost = report['marble_day_gross_ini'], report['marble_day_purchase_cost']
            lines += ['', '#### 오늘 마블 누적', '',
                      '이전 실행을 포함한 오늘의 합계입니다.',
                      f"- 오늘 합계: 경험치 {day['experience']} · 베니 {day['beni']} · 순이니 {day_gross - day_cost:+,}",
                      f'- 오늘 누적 이니 계산: 획득 {day_gross:,} − 구매비 {day_cost:,} = **순이니 {day_gross - day_cost:+,}**']
    if report.get('settlement_error'):
        lines.append('- 별도 정산 오류: ' + report['settlement_error'])
    if f:
        lines += ['', '실패한 작업은 자동으로 반복 구매하지 않습니다. 다음 예약 실행도 사이트의 남은 횟수를 다시 확인합니다.',
                  '', '기술 지원용 오류 코드: `' + f['code'] + '`']
        if f.get('exception_type'):
            lines.append('예외 종류: `' + f['exception_type'] + '` (비밀값 보호를 위해 원문은 제외)')
    if report.get('run_url'):
        lines += ['', '[실행 상세 화면](' + report['run_url'] + ')']
    return '\n'.join(lines) + '\n'


def base_report():
    repo = os.getenv('GITHUB_REPOSITORY', '')
    run = os.getenv('GITHUB_RUN_ID', '')
    return {'status': 'running', 'phase': '실행 준비',
            'started_at': datetime.now(ZoneInfo('Asia/Seoul')).isoformat(timespec='seconds'),
            'trigger': {'schedule':'예약 실행', 'workflow_dispatch':'외부 예약 호출 또는 직접 실행(workflow_dispatch)'}.get(os.getenv('GITHUB_EVENT_NAME'), '로컬 실행'),
            'run_url': f'https://github.com/{repo}/actions/runs/{run}' if repo and run else None,
            'login':'시작 전', 'attendance':'시작 전', 'marble':'시작 전', 'notes':'시작 전', 'notes_read':0,
            'free_rolls':0, 'paid_rolls':0, 'purchase_cost':None, 'marble_net':None, 'check_only':False,
            'purchase_reserved':0}


def publish(report):
    Path('result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    body = render(report)
    title = notification_title(report)
    Path('notification-report.md').write_text(body, encoding='utf-8')
    Path('notification-title.txt').write_text(title, encoding='utf-8')
    # Keep old artifact names compatible with earlier runs and tooling.
    Path('failure-report.md').write_text(body, encoding='utf-8')
    Path('failure-title.txt').write_text(title, encoding='utf-8')
    print('실행 보고서 생성 완료; 상세 내용은 이메일로 전송하며 공개 로그에는 기록하지 않습니다.')
    if report.get('failure') and os.getenv('REPORTING_SUPPRESS_GITHUB_ANNOTATIONS', '').lower() not in {'1', 'true', 'yes'}:
        f = report['failure']
        # Static curated strings only; never include original Playwright errors.
        print('::error title=' + title + '::' + f['title'] + ' 해결: ' + f['actions'][0])
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as stream:
            stream.write('실행 보고서가 생성되었습니다. 상세 내용은 이메일에서 확인하세요.\n')



def reconcile_workflow(report, outcomes):
    """Make workflow infrastructure failures authoritative before daily state is finalized."""
    steps = (
        ('install', 'INFRA_INSTALL', '실행 프로그램 설치'),
        ('checks', 'INFRA_TEST', '보상 계산 사전 검사'),
        ('run', 'INFRA_RUN', '자동 출석 프로그램 실행'),
    )
    for step, code, phase in steps:
        if outcomes.get(step) in ('failure', 'cancelled'):
            # Preserve the original site/browser failure. Replace only a false
            # success or an unclassified result with the workflow-level failure.
            if not report.get('failure') or report.get('status') == 'completed':
                report = failure(report | {'phase': phase}, code)
            publish(report)
            return report
    if not Path('result.json').exists():
        report = fallback(outcomes)
        publish(report)
    return report

def fallback(outcomes):
    # If Python/main crashed before publishing, identify the workflow layer.
    for step, code in [('install','INFRA_INSTALL'), ('checks','INFRA_TEST'), ('run','INFRA_RUN')]:
        if outcomes.get(step) == 'failure':
            return failure(base_report() | {'phase': {'install':'실행 프로그램 설치', 'checks':'보상 계산 사전 검사', 'run':'자동 출석 프로그램 실행'}[step]}, code)
    return failure(base_report(), 'INFRA_RUN')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--fallback', action='store_true')
    parser.add_argument('--reconcile-workflow', action='store_true')
    simulation = parser.add_mutually_exclusive_group()
    simulation.add_argument('--simulate-failure', action='store_true')
    simulation.add_argument('--simulate-success', action='store_true')
    args = parser.parse_args()
    if args.simulate_failure:
        publish(failure(base_report() | {'phase':'알림 모의 시험 (인벤 작업 없음)', 'is_simulation': True}, 'TEST_FAILURE'))
    elif args.simulate_success:
        publish(base_report() | {
            'status': 'completed', 'is_simulation': True,
            'phase': '성공 알림 모의 시험 (인벤 작업 없음)',
            'login': '모의 로그인 성공', 'attendance': '모의 출석 완료',
            'attendance_reward_label': '예시 100 경험치', 'marble': '모의 마블 완료',
            'notes': '모의 보상 쪽지 읽음 확인', 'notes_read': 1,
            'free_rolls': 6, 'paid_rolls': 2, 'purchase_cost': 200,
            'marble_gross_ini': 450, 'marble_net': {'experience': 50, 'beni': 11, 'ini': 250}})
    elif args.reconcile_workflow:
        outcomes = {s:os.getenv('OUTCOME_' + s.upper()) for s in ['install','checks','run']}
        report = json.loads(Path('result.json').read_text(encoding='utf-8')) if Path('result.json').exists() else base_report()
        reconcile_workflow(report, outcomes)
    elif args.fallback and not Path('result.json').exists():
        publish(fallback({s:os.getenv('OUTCOME_' + s.upper()) for s in ['install','checks','run']}))

