"""해피대낙 후기 작업. 비밀값과 원본 브라우저 오류를 출력하지 않는다."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ORIGIN = 'https://www.xn--b20bo9bgx6cnga.com'
PROFILE = ORIGIN + '/profile/?tab=profile'
TEXT = '역시 대낙 GOAT'
CACHE = Path('.private/session.enc')
RESULT = Path('happy-result.json')
KST = ZoneInfo('Asia/Seoul')


class TaskError(Exception):
    def __init__(self, message, retryable=True, session_required=False):
        super().__init__(message)
        self.retryable = retryable
        self.session_required = session_required


def login_failure(page):
    try:
        body = page.locator('body').inner_text(timeout=5000)
    except Exception:
        return TaskError('구글 로그인 페이지 응답을 확인하지 못했습니다.')
    if re.search(r"couldn.t sign you in|browser or app may not be secure|로그인할 수 없|안전하지 않을", body, re.I):
        return TaskError('구글이 GitHub 실행 환경의 로그인을 거부했습니다. 브라우저 보안 확인에서 중단.', False)
    if re.search(r'wrong password|비밀번호가 틀|incorrect password', body, re.I):
        return TaskError('구글 비밀번호 확인 실패. Secrets 값을 점검하세요.', False)
    if re.search(r'couldn.t find your|계정을 찾을 수', body, re.I):
        return TaskError('구글 계정을 찾지 못했습니다. 이메일 설정 확인 필요.', False)
    if page.locator('iframe[src*="recaptcha"], iframe[src*="dkaptcha"]').count() or re.search(r'not a robot|로봇이 아닙니다', body, re.I):
        return TaskError('구글 CAPTCHA가 나타났습니다. 자동 로그인을 중단했습니다.', False)
    return TaskError('구글 비밀번호 입력 단계에 도달하지 못했습니다. 로그인 화면 변경 또는 추가 인증 확인 필요.')


def now():
    return datetime.now(KST)


def key(password, account):
    from cryptography.fernet import Fernet
    raw = hashlib.pbkdf2_hmac('sha256', password.encode(),
                              ('happy-session-v1:' + account).encode(), 600_000)
    return Fernet(base64.urlsafe_b64encode(raw))


def parse_browser_seed(raw, account):
    from urllib.parse import unquote
    auth_key = 'sb-ddgqoypogfcrkgceykzx-auth-token'
    auth_pattern = re.escape(auth_key) + r'(?:\.\d+)?'
    stage = 'raw-size'
    try:
        if len(raw) > 200_000:
            raise ValueError
        stage = 'outer-json'
        state = json.loads(raw)
        if not isinstance(state, dict):
            raise ValueError
        cookies, origins = state.get('cookies', []), state.get('origins', [])
        if not isinstance(cookies, list) or not isinstance(origins, list):
            raise ValueError
        if cookies:
            stage = 'cookie-structure'
            if origins or not 1 <= len(cookies) <= 20:
                raise ValueError
            normalized = []
            for cookie in cookies:
                if not isinstance(cookie, dict):
                    raise ValueError
                name = cookie.get('name')
                domain = cookie.get('domain')
                if (not isinstance(name, str) or not re.fullmatch(auth_pattern, name) or
                        not isinstance(cookie.get('value'), str) or not cookie['value'] or
                        not isinstance(domain, str) or domain.lstrip('.') not in
                        ('www.xn--b20bo9bgx6cnga.com', 'xn--b20bo9bgx6cnga.com') or
                        cookie.get('path') != '/' or
                        cookie.get('sameSite') not in ('Strict', 'Lax', 'None') or
                        not isinstance(cookie.get('httpOnly'), bool) or
                        not isinstance(cookie.get('secure'), bool) or
                        not isinstance(cookie.get('expires'), (int, float))):
                    raise ValueError
                normalized.append({k: cookie[k] for k in
                                   ('name', 'value', 'domain', 'path', 'expires',
                                    'httpOnly', 'secure', 'sameSite')})
            names = [c['name'] for c in normalized]
            if len(set(names)) != len(names):
                raise ValueError
            if auth_key in names:
                if len(names) != 1:
                    raise ValueError
                value = normalized[0]['value']
            else:
                chunks = sorted(normalized, key=lambda c: int(c['name'].rsplit('.', 1)[1]))
                if any(c['name'] != auth_key + '.' + str(i) for i, c in enumerate(chunks)):
                    raise ValueError
                value = ''.join(c['value'] for c in chunks)
            stage = 'cookie-decode'
            value = unquote(value)
            if value.startswith('base64-'):
                encoded = value[7:]
                value = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)).decode()
            result = {'cookies': normalized, 'origins': []}
        else:
            stage = 'local-storage-structure'
            if len(origins) != 1 or origins[0]['origin'] != ORIGIN:
                raise ValueError
            items = origins[0]['localStorage']
            if len(items) != 1 or items[0]['name'] != auth_key:
                raise ValueError
            value = items[0]['value']
            result = {'cookies': [], 'origins': origins}
        stage = 'session-json'
        session = json.loads(value)
        stage = 'account-match'
        account_match = (isinstance(session.get('user'), dict) and
                         isinstance(session['user'].get('email'), str) and
                         session['user']['email'].lower() == account.lower())
        print(f"[session-check] seed_account_match={str(account_match).lower()}")
        if not account_match:
            raise ValueError
        stage = 'token-fields'
        if not isinstance(session['access_token'], str) or not session['access_token']:
            raise ValueError
        if not isinstance(session['refresh_token'], str) or not session['refresh_token']:
            raise ValueError
        return result
    except (ValueError, KeyError, TypeError, AttributeError, UnicodeError):
        print(f"[session-check] seed_parse_failure_stage={stage}")
        raise TaskError('등록한 해피대낙 세션 형식 또는 계정이 다릅니다. 다시 복사해 등록하세요.', False, session_required=True) from None


def load_state(password, account):
    from cryptography.fernet import InvalidToken
    data = {}
    encrypted = os.getenv('HAPPY_SESSION_ENCRYPTED', '').strip()
    if CACHE.exists() or encrypted:
        try:
            payload = CACHE.read_bytes() if CACHE.exists() else encrypted.encode()
            data = json.loads(key(password, account).decrypt(payload))
        except (InvalidToken, ValueError, KeyError):
            data = {}
    raw = os.getenv('HAPPY_STORAGE_STATE_RAW', '').strip()
    if raw:
        fingerprint = hashlib.sha256(raw.encode()).hexdigest()
        print(f"[session-check] supplied_seed=true fingerprint={fingerprint[:12]}")
        if data.get('_seed_hash') != fingerprint:
            # Keep the daily submission ledger while replacing an explicitly updated seed.
            data['storage'] = parse_browser_seed(raw, account)
            data['_seed_hash'] = fingerprint
            print("[session-check] supplied_seed_parsed=true source=GitHub_secret")
    else:
        print("[session-check] supplied_seed=false")
    return data


def refresh_state(data, password, account):
    """Refresh expired site sessions through its published Supabase Auth endpoint."""
    from urllib.error import HTTPError, URLError
    from urllib.parse import unquote
    from urllib.request import Request, urlopen
    auth_key = 'sb-ddgqoypogfcrkgceykzx-auth-token'
    storage = data.get('storage', {})
    cookies = [c for c in storage.get('cookies', [])
               if re.fullmatch(re.escape(auth_key) + r'(?:\.\d+)?', c['name'])]
    if cookies:
        cookies.sort(key=lambda c: int(c['name'].rsplit('.', 1)[1]) if c['name'] != auth_key else -1)
        value = unquote(''.join(c['value'] for c in cookies))
        if value.startswith('base64-'):
            value = base64.urlsafe_b64decode(value[7:] + '=' * (-len(value[7:]) % 4)).decode()
    else:
        value = next((item['value'] for origin in storage.get('origins', []) if origin['origin'] == ORIGIN
                      for item in origin.get('localStorage', []) if item['name'] == auth_key), '')
    if not value:
        return False
    try:
        session = json.loads(value)
        expires = session.get('expires_at')
        if expires is None:
            payload = session['access_token'].split('.')[1]
            expires = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))['exp']
        token = session['refresh_token']
        if session['user']['email'].lower() != account.lower() or not isinstance(token, str) or not token:
            raise ValueError
        seconds_left = int(float(expires) - now().timestamp())
        print(f"[session-check] auth_payload_parsed=true refresh_token_present=true access_token_expires_in={seconds_left}s")
        if seconds_left > 120:
            print("[session-check] refresh_request_skipped=access_token_still_valid")
            return False
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise TaskError('저장된 세션의 만료 정보 또는 계정 확인 실패. 세션 재등록 필요.', False, session_required=True) from None
    # This is the site's public anonymous client key, not an account credential.
    public_key = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImRkZ3FveXBvZ2ZjcmtnY2V5a3p4Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3NDcyNTE0NTIsImV4cCI6MjA2MjgyNzQ1Mn0.0qEjhMzLlkS8wDdXJlWYIKJsSVCgnvzSrle9D5SFHWE'
    request = Request('https://ddgqoypogfcrkgceykzx.supabase.co/auth/v1/token?grant_type=refresh_token',
                      data=json.dumps({'refresh_token': token}).encode(),
                      headers={'apikey': public_key, 'Content-Type': 'application/json'}, method='POST')
    try:
        with urlopen(request, timeout=30) as response:
            refreshed = json.load(response)
    except HTTPError as exc:
        # Supabase may return useful error codes (e.g. invalid_grant or
        # refresh_token_not_found). Log only allow-listed, non-secret fields.
        error_code = 'unknown'
        try:
            payload = json.loads(exc.read().decode('utf-8', errors='replace'))
            candidate = payload.get('error_code') or payload.get('code') or payload.get('error')
            if isinstance(candidate, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', candidate):
                error_code = candidate
        except (ValueError, AttributeError, TypeError):
            pass
        print(f"[session-check] refresh_http_status={exc.code} provider_error_code={error_code}")
        if exc.code in (400, 401, 403):
            raise TaskError(f'해피대낙 세션 갱신 거부 (HTTP {exc.code}, {error_code}). 세션 재등록 또는 토큰 발급 경로 확인 필요.', False, session_required=True) from None
        raise TaskError(f'해피대낙 세션 갱신 서버 일시 오류 (HTTP {exc.code}). 1시간 후 재시도합니다.') from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise TaskError('해피대낙 세션 갱신 통신 실패. 1시간 후 재시도합니다.') from None
    try:
        if refreshed['user']['email'].lower() != account.lower():
            raise ValueError
        if not all(isinstance(refreshed[k], str) and refreshed[k] for k in ('access_token', 'refresh_token')):
            raise ValueError
        refreshed['expires_at'] = refreshed.get('expires_at') or int(now().timestamp()) + int(refreshed['expires_in'])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise TaskError('세션 갱신 응답의 계정·토큰 확인 실패.', False) from None
    encoded = 'base64-' + base64.urlsafe_b64encode(json.dumps(refreshed, separators=(',', ':'), ensure_ascii=False).encode()).decode().rstrip('=')
    chunks = [encoded[i:i + 3180] for i in range(0, len(encoded), 3180)]
    data['storage'] = {'cookies': [{'name': auth_key + ('.' + str(i) if len(chunks) > 1 else ''),
                                   'value': chunk, 'domain': 'www.xn--b20bo9bgx6cnga.com', 'path': '/',
                                   'expires': now().timestamp() + 365 * 86400, 'httpOnly': False,
                                   'secure': True, 'sameSite': 'Lax'} for i, chunk in enumerate(chunks)], 'origins': []}
    # Persist the rotated token before opening any page or returning a result.
    save_state(data, password, account)
    return True


def save_state(data, password, account):
    CACHE.parent.mkdir(mode=0o700, exist_ok=True)
    tmp = CACHE.with_suffix('.tmp')
    tmp.write_bytes(key(password, account).encrypt(json.dumps(data).encode()))
    tmp.chmod(0o600)
    tmp.replace(CACHE)


def notify(title, body):
    if not os.getenv('GH_TOKEN'):
        return
    subprocess.run(['gh', 'issue', 'create', '--title', title, '--body', body,
                    '--assignee', os.environ['GITHUB_REPOSITORY_OWNER']],
                   capture_output=True, timeout=30, check=True)


def close_popups(page):
    for _ in range(5):
        close = page.get_by_role('button', name='닫기', exact=True)
        if not close.count():
            return
        close.last.click(timeout=3000)


def is_signed_in(page):
    return (page.url.startswith(ORIGIN + '/') and
            page.get_by_role('button', name='로그아웃', exact=True).is_visible())


def google_login(page, account, password):
    page.goto(ORIGIN + '/login/', wait_until='domcontentloaded')
    page.get_by_role('button', name='구글로 로그인하기', exact=True).click()
    page.locator('input[name="identifier"]').fill(account, timeout=30000)
    page.get_by_role('button', name=re.compile(r'^(Next|다음)$')).click()
    try:
        page.locator('input[name="Passwd"]').fill(password, timeout=30000)
    except Exception:
        raise login_failure(page) from None
    page.get_by_role('button', name=re.compile(r'^(Next|다음)$')).click()
    deadline = time.monotonic() + 180
    announced = False
    announced_numbers = set()
    while time.monotonic() < deadline:
        if is_signed_in(page):
            return
        body = page.locator('body').inner_text(timeout=5000)
        if re.search(r'couldn.t sign you in|browser or app may not be secure|로그인할 수 없|안전하지 않을', body, re.I):
            raise TaskError('구글이 이 실행 환경의 로그인을 거부했습니다. 인증 우회 없이 중단했습니다.', False)
        if page.locator('iframe[src*="recaptcha"], iframe[src*="dkaptcha"]').count() or re.search(r'not a robot|로봇이 아닙니다', body, re.I):
            raise TaskError('CAPTCHA가 나타나 자동 진행을 중단했습니다.', False)
        if re.search(r'2-Step Verification|2단계 인증|Check your|기기를 확인', body):
            if not announced:
                notify('[인증 필요] 해피대낙 · 3분 이내 구글 승인',
                       '휴대폰 Google 로그인 알림을 확인하세요. 승인 완료를 감지하면 즉시 진행합니다.\n'
                       '숫자 선택이 필요한 경우 아래 알림을 확인하세요.\n' + run_url())
                announced = True
            numbers = re.findall(r'^\s*(\d{1,2})\s*$', body, re.M)
            for number in numbers:
                if number not in announced_numbers:
                    notify('[구글 인증 숫자] ' + number + ' · 해피대낙',
                           '이번 로그인 요청의 휴대폰 숫자 선택: **' + number + '**\n' + run_url())
                    announced_numbers.add(number)
        # Existing connection consent only; account creation/terms are never accepted here.
        if 'accounts.google.com/signin/oauth/' in page.url and re.search(r'다시 로그인|signing back in', body, re.I):
            page.get_by_role('button', name=re.compile(r'^(계속|Continue)$')).click()
        page.wait_for_timeout(1000)
    raise TaskError('구글 인증이 3분 안에 완료되지 않았습니다.')


def run_url():
    return ('https://github.com/' + os.getenv('GITHUB_REPOSITORY', '') +
            '/actions/runs/' + os.getenv('GITHUB_RUN_ID', ''))


def balance(page, account):
    page.goto(PROFILE, wait_until='domcontentloaded')
    page.get_by_role('button', name='로그아웃', exact=True).wait_for(timeout=30000)
    close_popups(page)
    page.get_by_text(account, exact=False).first.wait_for(timeout=10000)
    text = page.locator('body').inner_text()
    match = re.search(r'포인트\s*([\d,]+)\s*P', text)
    if not match:
        raise TaskError('계정 또는 포인트 잔액을 확인하지 못했습니다.')
    return int(match.group(1).replace(',', ''))


def verify_points(page, account, before):
    """Re-read fresh profile pages; a delayed credit must not trigger another post."""
    after = None
    errors = 0
    for delay in (0, 2000, 5000, 10000):
        if delay:
            page.wait_for_timeout(delay)
        try:
            after = balance(page, account)
            if after - before == 50:
                return {'balance': after, 'after': after, 'point_delta': 50,
                        'points_status': '50P 증가 확인', 'points_confirmed': True}
        except Exception:
            errors += 1
    return {'balance': after, 'after': after,
            'point_delta': after - before if after is not None else None,
            'points_status': ('조회 실패' if after is None else
                              '아직 반영되지 않음' if after == before else '예상 증가액과 다름'),
            'points_confirmed': False, 'point_read_errors': errors}


def execute(check_only=False):
    account = os.getenv('HAPPY_GOOGLE_EMAIL', '').strip()
    password = os.getenv('HAPPY_GOOGLE_PASSWORD', '')
    if not account or not password:
        return {'status': 'setup_required', 'detail': '구글 계정 Secrets 등록 대기', 'retryable': False}
    data = load_state(password, account)
    if not data.get('storage') and os.getenv('HAPPY_ALLOW_GOOGLE_LOGIN') != 'true':
        return {'status': 'setup_required', 'detail': '초기 해피대낙 세션 등록 필요', 'retryable': False, 'session_required': True}
    refreshed = refresh_state(data, password, account)
    day = now().date().isoformat()
    result = {'session_refreshed': refreshed, 'login_status': '미확인', 'review_status': '미시도',
              'points_status': '미확인', 'before': None, 'after': None,
              'balance': None, 'point_delta': None, 'points_confirmed': False,
              'review_text': TEXT, 'stage': '로그인 세션 확인', 'retryable': False}
    submitted = False
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state=data.get('storage'), locale='en-US', timezone_id='Asia/Seoul')
        page = context.new_page()
        page.set_default_timeout(15000)

        def persist():
            state = context.storage_state()
            state['origins'] = [s for s in state['origins'] if s['origin'] == ORIGIN]
            state['cookies'] = [s for s in state['cookies'] if s['domain'].lstrip('.') in
                                ('www.xn--b20bo9bgx6cnga.com', 'xn--b20bo9bgx6cnga.com')]
            data['storage'] = state
            save_state(data, password, account)

        try:
            page.goto(PROFILE, wait_until='domcontentloaded')
            try:
                page.get_by_role('button', name='로그아웃', exact=True).wait_for(timeout=15000)
            except Exception:
                if os.getenv('HAPPY_ALLOW_GOOGLE_LOGIN') != 'true':
                    raise TaskError('세션이 만료되거나 거부되었습니다. 세션 재등록 필요.', False, session_required=True) from None
                google_login(page, account, password)
            result['stage'] = '계정·포인트 조회'
            before = balance(page, account)
            result.update(login_status='성공', before=before, balance=before)
            persist()
            state = data['storage']
            browser.close()
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(storage_state=state, locale='en-US', timezone_id='Asia/Seoul')
            page = context.new_page()
            page.set_default_timeout(15000)
            result['stage'] = '브라우저 재시작 후 계정 확인'
            before = balance(page, account)
            result.update(before=before, balance=before)
            if check_only:
                persist()
                return {**result, 'status': 'checked', 'review_status': '미실행 (로그인 점검)',
                        'points_status': '미실행 (로그인 점검)', 'after': before,
                        'detail': '로그인 및 브라우저 종료·재실행 후 세션 복원 확인'}
            previous = data.get('review_status') if data.get('day') == day else None
            if previous in ('success', 'pending'):
                saved = data.get('review_result', {})
                result.update({k: saved.get(k) for k in ('before', 'after', 'point_delta', 'points_confirmed')})
                result.update(balance=before, review_status='기존 등록 성공' if previous == 'success' else
                              '기존 등록 성공' if data.get('review_confirmed') else '이전 요청 결과 불명',
                              points_status=saved.get('points_status', '이전 적립 내역 미확인'),
                              status='already_done' if previous == 'success' else 'review_unknown',
                              detail='오늘 처리 기록이 있어 재등록하지 않았습니다.')
                if previous == 'pending' and data.get('review_confirmed') and result['before'] is not None:
                    result['stage'] = '기존 등록의 포인트 재확인'
                    result.update(verify_points(page, account, result['before']))
                    if result['points_confirmed']:
                        result.update(status='success', detail='기존 후기 등록 건의 지연 적립 50P 확인')
                        data['review_status'] = 'success'
                data['review_result'] = result.copy()
                persist()
                return result
            result['stage'] = '리뷰 작성 화면'
            page.goto(ORIGIN + '/review/', wait_until='domcontentloaded')
            page.get_by_role('button', name='리뷰 작성하기', exact=True).click()
            page.get_by_role('textbox', name='리뷰 내용', exact=True).fill(TEXT)
            assert len(TEXT) == 10
            # Save before the click: uncertain requests must never cause a duplicate post.
            result.update(review_status='등록 요청 결과 확인 중', stage='리뷰 등록 요청')
            data.update(day=day, review_status='pending', review_confirmed=False,
                        review_result=result.copy())
            persist()
            submitted = True
            page.get_by_role('button', name='작성완료', exact=True).click()
            result['stage'] = '리뷰 등록 완료 응답'
            try:
                page.get_by_text('리뷰가 성공적으로 작성되었습니다!', exact=True).wait_for(timeout=30000)
            except Exception:
                result['review_status'] = '등록 결과 불명'
            else:
                result['review_status'] = '등록 성공'
                data['review_confirmed'] = True
                data['review_result'] = result.copy()
                persist()
            result['stage'] = '작성 후 포인트 재조회'
            result.update(verify_points(page, account, before))
            if data.get('review_confirmed') and result['points_confirmed']:
                result.update(status='success', detail='후기 등록과 50P 증가를 모두 확인했습니다.')
                data['review_status'] = 'success'
            else:
                result.update(status='review_unknown', detail='등록 여부와 포인트 확인 결과를 확인하세요. 중복 방지를 위해 재등록하지 않습니다.')
            result['review_confirmed'] = bool(data.get('review_confirmed'))
            if result['status'] == 'review_unknown' and result['review_confirmed']:
                result.update(retryable=True, retry_kind='points_only')
            data['review_result'] = result.copy()
            persist()
            return result
        except Exception as exc:
            uncertain = submitted or (data.get('day') == day and data.get('review_status') == 'pending')
            detail = str(exc) if isinstance(exc, TaskError) else '화면 처리·통신 또는 상태 저장 실패. 원본 오류는 비밀값 보호를 위해 생략했습니다.'
            result.update(status='review_unknown' if uncertain else 'failed', detail=detail,
                          retryable=False if uncertain else getattr(exc, 'retryable', True),
                          session_required=getattr(exc, 'session_required', False))
            if submitted and result['review_status'] == '등록 요청 결과 확인 중':
                result['review_status'] = '등록 결과 불명'
            return result
        finally:
            try:
                browser.close()
            except Exception:
                pass


def notification_title(result, combined=False):
    if result.get('session_required'):
        return ('[조치 필요] 인벤·해피대낙 | 해피대낙 세션 갱신 필요' if combined else
                '[조치 필요] 해피대낙 세션 갱신 필요')
    return ('[확인 필요] 인벤·해피대낙 | 후기 작업 확인 필요' if combined else
            '[해피대낙] ' + result['status'] + ' · 실행 결과')


def report(result):
    labels = {'success': '✅ 성공', 'checked': '✅ 로그인 점검 성공', 'already_done': '✅ 오늘 처리 완료',
              'setup_required': '⏸ 설정 대기', 'review_unknown': '⚠️ 확인 필요', 'failed': '❌ 실패'}
    def points(value):
        return f'{value:,}P' if isinstance(value, int) else '미확인'
    def cell(value):
        return str(value).replace('|', '\\|').replace('\n', ' ')
    delta = result.get('point_delta')
    change = f'{delta:+,}P' if isinstance(delta, int) else '미확인'
    rows = [
        ('결과', labels.get(result.get('status'), '⚠️ 결과 불명')),
        ('로그인', result.get('login_status', '미확인')),
        ('세션 갱신', '완료' if result.get('session_refreshed') else '미실행'),
        ('리뷰 등록', result.get('review_status', '미시도')),
        ('작성 문구', result.get('review_text', TEXT)),
        ('작성 전 포인트', points(result.get('before'))),
        ('작성 후 포인트', points(result.get('after'))),
        ('포인트 변동', change),
        ('적립 확인', result.get('points_status', '미확인')),
        ('현재 보유 포인트', points(result.get('balance'))),
        ('확인 단계', result.get('stage', '실행 준비')),
        ('처리 내용', result.get('detail', '결과 확인 필요')),
        ('재시도', ('1시간 후 포인트만 재확인 (리뷰 재작성 없음)' if result.get('retry_kind') == 'points_only' else
                   '실패 시점으로부터 1시간 후 1회 예정') if result.get('retryable') else
         '재등록하지 않음 (중복 방지)' if result.get('status') == 'review_unknown' else '없음'),
    ]
    action = (
        '\n**⚠️ 해피대낙 세션 갱신 필요 — 자동 갱신으로 복구할 수 없어 직접 재등록해야 합니다.**\n\n'
        '**[① 해피대낙 로그인 페이지 열기](https://www.xn--b20bo9bgx6cnga.com/login/)**\n\n'
        '1. 위 링크에서 구글 로그인을 완료합니다.\n'
        '2. 브라우저 확장 프로그램에서 **해피대낙 세션 복사**를 누릅니다.\n'
        '3. [② GitHub 세션 저장 화면 열기](https://github.com/kdkim2810/inven-auto/settings/secrets/actions)에서 '
        '**HAPPY_STORAGE_STATE_RAW**를 새 값으로 저장합니다.\n\n'
        '세션 값이나 비밀번호를 메일 답장으로 보내지 마세요.\n'
    ) if result.get('session_required') else ''
    return '\n#### 해피대낙 후기\n\n' + action + '\n| 항목 | 결과 |\n|---|---|\n' + ''.join(
        f'| {cell(name)} | {cell(value)} |\n' for name, value in rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--append', action='store_true')
    parser.add_argument('--morning', action='store_true')
    parser.add_argument('--notify', action='store_true')
    parser.add_argument('--retry', action='store_true')
    args = parser.parse_args()
    if args.morning and not 8 <= now().hour < 12 and os.getenv('HAPPY_FORCE_REVIEW') != 'true':
        return
    if args.append:
        try:
            result = json.loads(RESULT.read_text())
            if not isinstance(result, dict) or 'status' not in result:
                raise ValueError('invalid result')
        except (OSError, ValueError):
            result = {'status': 'failed', 'detail': '결과 파일 없음: 설치 또는 실행 단계 확인 필요', 'retryable': False}
        with open('notification-report.md', 'a') as f:
            f.write(report(result))
        if result['status'] in ('failed', 'review_unknown', 'setup_required'):
            title = Path('notification-title.txt')
            title.write_text(notification_title(result, combined=True) + '\n')
        return
    try:
        result = execute(args.check)
    except TaskError as exc:
        result = {'status': 'failed', 'detail': str(exc), 'retryable': exc.retryable and not args.check,
                  'session_required': exc.session_required}
    except Exception:
        # Raw errors can contain OAuth URLs or credentials. Expose a fixed message only.
        result = {'status': 'failed', 'detail': '로그인 또는 화면 처리 실패. 사이트 변경·네트워크·추가 인증 확인 필요.', 'retryable': not args.check}
    if args.retry:
        result.update(retryable=False, retry_attempt=True)
    result.update(finished_at=now().isoformat(), date=now().date().isoformat(), check_only=args.check)
    if result.get('retryable'):
        result['retry_at'] = (now() + timedelta(hours=1)).isoformat()
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    Path('happy-report.md').write_text(report(result))
    print(report(result))
    if args.notify:
        notify(notification_title(result), report(result) + '\n' + run_url())
    if result['status'] in ('failed', 'review_unknown'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
