"""Inven browser automation. Credentials enter only the site's normal login UI.

No hidden API endpoints, CAPTCHA solvers, cookie export, or retrying payments.
Run `python main.py --check-only` first to test login/selectors without rewards.
"""
import argparse
import json
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlsplit, urlencode

from core import Budget, StopRun, delta_logs, parse_counts, parse_log_rows, purchase_price
from inven_exp import earned_between, forecast as exp_forecast, normalize_history, parse_progress_text, record_day, should_skip_partial_first_day

from reporting import TERMINAL_CODES, base_report, failure, publish

BASE = "https://imart.inven.co.kr"
LOGIN = "https://member.inven.co.kr/user/scorpio/mlogin"


def navigation_error_kind(exc):
    """Return curated diagnostics; never publish raw URLs or exception text."""
    if type(exc).__name__ == 'TimeoutError':
        return '페이지 로딩 시간 초과', True
    message = str(exc)
    for token, reason in (
        ('ERR_TIMED_OUT', '서버 응답 시간 초과'),
        ('ERR_CONNECTION_RESET', '연결이 도중에 끊김'),
        ('ERR_CONNECTION_CLOSED', '서버가 연결을 종료함'),
        ('ERR_NAME_NOT_RESOLVED', '사이트 주소 확인 실패'),
        ('ERR_NETWORK_CHANGED', '실행 서버의 네트워크 변경'),
        ('ERR_CONNECTION_REFUSED', '사이트 연결 거절'),
    ):
        if token in message:
            return reason, True
    return '분류되지 않은 페이지 연결 오류', False


# Wording and selectors below are best-effort: no capture of the real Inven
# password-change or CAPTCHA screen was available when they were written.
PASSWORD_CHANGE = re.compile(
    r'비밀번호[^\n]{0,20}(?:변경|재설정|바꾸|바꿔)[^\n]{0,15}'
    r'(?:하셔야|해야|해\s*주|하시기|하시겠|하세요|필요|권장|주세요)'
    r'|\d+\s*(?:개월|일)[^\n]{0,40}비밀번호[^\n]{0,20}(?:변경|바꾸)')
CAPTCHA_TEXT = re.compile(
    r'자동\s*(?:입력|등록|가입|로그인)\s*방지|보안\s*문자|로봇이\s*아닙니다|captcha', re.I)
SESSION_EXPIRED = re.compile(
    r'세션[^\n]{0,15}(?:만료|종료)|로그인[^\n]{0,10}(?:만료|풀렸|필요|후\s*이용)|로그인\s*(?:해\s*주|하세요|하셔야)')
# Visible challenges only. An invisible reCAPTCHA badge is present on pages
# that work normally and must not stop the run.
CAPTCHA_WIDGETS = ', '.join((
    'iframe[src*="/recaptcha/"][src*="/bframe"]:visible',
    'iframe[src*="/recaptcha/"][src*="/anchor"]:not([src*="size=invisible"]):visible',
    'iframe[src*="hcaptcha.com"]:not([src*="size=invisible"]):visible',
    'iframe[src*="challenges.cloudflare.com"]:visible',
    'input[name*="captcha" i]:not([type="hidden"]):visible',
    'img[src*="captcha" i]:visible',
))


def note_list_url(value, current_url):
    if not value:
        raise StopRun('쪽지 목록 주소가 비어 있습니다.', 'NOTES_READ')
    target = urljoin(current_url, value)
    parts = urlsplit(target)
    if parts.scheme != 'https' or parts.netloc != 'www.inven.co.kr' or parts.path not in ('/member/note/', '/member/note/index.php'):
        raise StopRun('쪽지 목록 주소 형식이 달라 중단했습니다.', 'NOTES_READ')
    return target


def maintenance_notice(body):
    # Require an active outage statement on a short notice page, not an old
    # maintenance announcement linked from an otherwise working game page.
    return len(body) < 2500 and bool(re.search(
        r'(?:현재|서비스|시스템|서버)[^\n.]{0,40}점검[^\n.]{0,15}(?:중|진행)|점검을?\s*진행\s*중', body))


def attendance_note_id(title, sender, date, href, today):
    """Allow only today's official attendance notifications, never other notes."""
    if sender.strip() != '관리자':
        return None
    if not re.fullmatch(r'\[인벤 출석체크\] (?:이니|베니|경험치) 포인트를 획득하셨습니다\.', title.strip()):
        return None
    if not re.fullmatch(re.escape(today) + r' \d{2}:\d{2}:\d{2}', date.strip()):
        return None
    match = re.fullmatch(r'javascript:viewNote\((\d+)\);', href or '')
    return match[1] if match else None


class ProgressReport(dict):
    """Emit only curated phase labels so long runner delays are diagnosable."""
    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        if key == 'phase':
            print('[진행 단계] ' + value, flush=True)


class Bot:
    def __init__(self, page, nickname, check_only=False, paid=True):
        self.page = page
        self.nickname = nickname
        self.check_only = check_only
        self.paid_enabled = paid
        self.budget = Budget()
        self.pending_purchase = False
        self.dialog_stop = None
        self.alerts = []
        self.report = ProgressReport(base_report())
        self.experience_before = None
        self.dialog_code = 'PROCESS_STOPPED'
        self.submitting_login = False
        self.login_verified = False
        self.password_change_seen = False
        page.on("dialog", self.dialog)

    def dialog(self, dialog):
        msg = dialog.message
        if self.submitting_login and dialog.type in ("alert", "confirm") and PASSWORD_CHANGE.search(msg):
            # May be only a recommendation. login() decides after the
            # read-only account check instead of stopping here.
            self.password_change_seen = True
            dialog.dismiss()
            return
        if dialog.type == "confirm":
            try:
                if not self.pending_purchase:
                    raise StopRun("예상하지 못한 확인창입니다. 작업을 멈췄습니다.")
                self.budget.reserve(purchase_price(msg))
                self.pending_purchase = False  # At most one acceptance per roll.
                dialog.accept()
            except StopRun as exc:
                self.dialog_stop = str(exc)
                self.dialog_code = exc.code
                dialog.dismiss()
        elif dialog.type == "alert":
            # Only sanitized known categories are stored, never raw login alerts.
            if re.search(r'점검[^\n]{0,60}(?:중|시간|진행)|(?:현재|서비스)[^\n]{0,30}점검', msg):
                self.dialog_code = 'SITE_MAINTENANCE'
                self.dialog_stop = '인벤 점검 중: 사이트의 점검 안내 팝업 확인'
                self.report['maintenance_reason'] = self.dialog_stop
            elif re.search(r"이미.*출석|출석.*이미|오늘.*출석.*완료", msg):
                self.alerts.append("attendance_already")
            elif "주사위를 1개 구입하였습니다" in msg:
                self.alerts.append("purchase_ok")
            elif msg.strip().startswith("code"):
                self.dialog_code = "SITE_ERROR"
                self.dialog_stop = "사이트가 code 오류를 반환했습니다. 중복 결제를 막기 위해 재구매하지 않습니다."
            elif '부족' in msg:
                self.dialog_code = 'BALANCE_LOW'
                self.dialog_stop = '추가 주사위를 구매할 이니가 부족합니다.'
            elif CAPTCHA_TEXT.search(msg):
                self.dialog_code = 'CAPTCHA_REQUIRED'
                self.dialog_stop = '사이트가 캡차(자동입력 방지) 확인을 요구해 중단했습니다.'
            elif self.login_verified and SESSION_EXPIRED.search(msg):
                self.dialog_code = 'SESSION_EXPIRED'
                self.dialog_stop = '로그인 확인 뒤 사이트가 다시 로그인을 요구했습니다.'
            elif re.search(r'로그인|비밀번호|인증|보안', msg):
                self.dialog_code = 'AUTH_REQUIRED'
                self.dialog_stop = '사이트가 로그인 또는 인증 확인을 요구했습니다.'
            elif re.search(r"실패|오류|차단", msg):
                self.dialog_code = 'SITE_ERROR' 
                self.dialog_stop = "사이트가 로그인/인증/잔액/처리 오류를 표시했습니다. 직접 확인이 필요합니다."
            dialog.dismiss()
        else:
            self.dialog_stop = "예상하지 못한 브라우저 대화상자입니다."
            dialog.dismiss()

    def guard(self):
        if self.dialog_stop:
            raise StopRun(self.dialog_stop, self.dialog_code)

    def wait(self, predicate, seconds=45):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.guard()
            if predicate():
                return
            self.page.wait_for_timeout(350)
        raise StopRun("처리 결과 확인 시간이 초과되었습니다. 같은 작업을 자동 재시도하지 않습니다.", "TIMEOUT")

    def page_text(self):
        """Best-effort visible text; empty while the page is navigating."""
        try:
            text = self.page.locator("body").inner_text(timeout=3000)
        except Exception:
            return ''
        return text if isinstance(text, str) else ''

    def captcha_visible(self):
        try:
            count = self.page.locator(CAPTCHA_WIDGETS).count()
        except Exception:
            return False
        return isinstance(count, int) and count > 0

    def stop_on_captcha(self):
        # Detection only: never interact with, solve or work around it.
        if self.captcha_visible():
            raise StopRun('로그인 화면에 캡차(자동입력 방지)가 표시되어 중단했습니다.', 'CAPTCHA_REQUIRED')

    def password_change_form(self):
        """A new-password form has at least two visible password inputs."""
        try:
            count = self.page.locator('input[type="password"]:visible').count()
        except Exception:
            return False
        return isinstance(count, int) and count >= 2

    def logged_out(self):
        """Positive evidence of a logged-out page; unknown is never logged out."""
        if '/mlogin' in str(getattr(self.page, 'url', '')):
            return True
        try:
            count = self.page.get_by_role("button", name="로그인", exact=True).count()
        except Exception:
            return False
        return isinstance(count, int) and count > 0

    def classify(self, exc):
        """Name a session loss that surfaced as a vague wait failure."""
        if (self.login_verified and getattr(exc, 'code', None) in (None, 'TIMEOUT', 'NOTES_READ')
                and self.logged_out()):
            return StopRun('작업 중 로그인 상태가 풀린 화면을 확인했습니다.', 'SESSION_EXPIRED')
        return exc

    # Read-only GET navigation retry delays. GitHub-hosted runners see
    # intermittent connection resets from Inven (2026-12-22/23 login page
    # failures), so spread attempts out instead of failing after one retry.
    NAVIGATION_RETRY_DELAYS_MS = (5000, 15000, 30000)

    def goto(self, url):
        # Only read-only GET navigation is retried. Reward buttons, purchases
        # and credential submission never enter this retry path.
        max_attempts = len(self.NAVIGATION_RETRY_DELAYS_MS) + 1
        for attempt in range(1, max_attempts + 1):
            try:
                response = self.page.goto(url, wait_until="domcontentloaded", timeout=45000)
            except Exception as exc:
                reason, retryable = navigation_error_kind(exc)
            else:
                self.guard()
                status = response.status if response is not None else None
                body = self.page.locator("body").inner_text()
                if maintenance_notice(body):
                    self.report['maintenance_reason'] = '인벤 점검 중: 사이트의 현재 점검 안내 확인'
                    raise StopRun(self.report['maintenance_reason'], 'SITE_MAINTENANCE')
                # Challenge pages are often served as 403/503; check them
                # before treating a 5xx status as a transient server error.
                if re.search(r"verify you are human|checking your browser|access denied|자동화된|비정상적인 접근", body, re.I):
                    raise StopRun("사이트 보안 확인/접근 차단 안내로 중단했습니다.", "SITE_BLOCKED")
                if status is not None and status >= 500:
                    reason, retryable = '인벤 서버 오류(HTTP 5xx)', True
                else:
                    if status is not None and status >= 400:
                        raise StopRun(f'사이트가 페이지 요청을 거절했습니다(HTTP {status}). 반복 조회하지 않습니다.', 'NETWORK')
                    if self.login_verified and '/mlogin' in str(getattr(self.page, 'url', '')):
                        raise StopRun('페이지 이동 중 로그인 화면으로 돌아갔습니다.', 'SESSION_EXPIRED')
                    if attempt > 1:
                        self.report.setdefault('connection_recoveries', 0)
                        self.report['connection_recoveries'] += 1
                    return
            self.report['network_diagnostic'] = {'phase':self.report.get('phase'), 'reason':reason, 'attempts':attempt}
            # Curated reason only; safe for the public Actions log and lets
            # connection failures be diagnosed without the failure email.
            print(f"[연결 진단] {self.report.get('phase')}: {reason} "
                  f"({attempt}/{max_attempts}회)", flush=True)
            if attempt < max_attempts and retryable:
                self.guard()
                self.page.wait_for_timeout(
                    self.NAVIGATION_RETRY_DELAYS_MS[attempt - 1])
                continue
            raise StopRun(f'페이지 연결 실패: {reason}. 페이지 조회 {attempt}회 후 중단했습니다. 보상 버튼과 구매는 재시도하지 않았습니다.', 'NETWORK') from None

    def read_member_progress(self):
        """Read the public member EXP card in an isolated tab before or after login."""
        def read_from(page):
            section = page.locator(".inventory-section").first
            if section.count():
                char_nick = section.get_attribute("data-charnick")
                if not char_nick or char_nick.strip() != self.nickname:
                    return None
                level_img = section.locator('.right_info .nickname img[alt^="Lv"]').first
                if level_img.count() == 0:
                    level_img = section.locator('img[alt^="Lv"]').first
                exp_node = section.locator(".tooltip-exp .tooltip_wrap").first
                if level_img.count() and exp_node.count():
                    return parse_progress_text(
                        level_img.get_attribute("alt") or "",
                        exp_node.text_content() or "")
            body = page.locator("body").inner_text()
            level_match = re.search(r"Lv\s*(\d+)", body, re.I)
            exp_match = re.search(
                r"EXP\s*([\d,]+)\s*\(([\d,]+)%\)\s*/\s*([\d,]+)",
                body, re.I)
            if level_match and exp_match and self.nickname in body:
                return parse_progress_text(
                    "Lv" + level_match.group(1), exp_match.group(0))
            return None

        try:
            progress = read_from(self.page)
            if progress:
                return progress
            profile_page = self.page.context.new_page()
            try:
                profile_page.set_default_timeout(12000)
                response = profile_page.goto(
                    "https://www.inven.co.kr/member/inventory/view_inventory.php?"
                    + urlencode({"nick": self.nickname}),
                    wait_until="domcontentloaded", timeout=15000)
                if response is not None and response.status >= 400:
                    return None
                return read_from(profile_page)
            finally:
                profile_page.close()
        except Exception:
            return None

    def capture_experience_after(self):
        previous_phase = self.report.get("phase")
        self.report["phase"] = "인벤 레벨·경험치 재확인"
        try:
            after = self.read_member_progress()
        finally:
            self.report["phase"] = previous_phase
        if not after:
            self.report["experience_progress_status"] = "인벤 프로필의 레벨·경험치 영역을 확인하지 못함"
            return
        self.report["experience_after"] = after
        earned = earned_between(self.experience_before, after)
        self.report["experience_run_earned"] = earned
        if earned is None:
            self.report["experience_progress_status"] = "실행 전후 경험치 차이를 확정하지 못해 통계에서 제외"
            return
        try:
            history_path = "inven-exp-history.json"
            try:
                with open(history_path, encoding="utf-8") as stream:
                    history = json.load(stream)
            except (OSError, ValueError):
                history = {"days": []}
            history = normalize_history(history)
            now = datetime.now(ZoneInfo("Asia/Seoul"))
            today = now.strftime("%Y-%m-%d")
            if should_skip_partial_first_day(history, now.hour):
                self.report["experience_progress"] = {
                    **after, "earned_run": earned, "earned_today": None,
                    "average_days": 0, "average_daily": None, "eta_days": None,
                }
                self.report["experience_progress_status"] = (
                    "첫 수집일은 오전 보상 기록이 빠질 수 있어 일평균 통계에서 제외; 다음 날부터 누적")
                return
            history = record_day(history, today, earned)
            with open(history_path, "w", encoding="utf-8") as stream:
                json.dump(history, stream, ensure_ascii=False, indent=2)
            today_total = next(
                (item["xp"] for item in history.get("days", []) if item.get("date") == today), 0)
            stats = exp_forecast(history, today, after["total"] - after["current"])
            self.report["experience_progress"] = {
                **after,
                "earned_run": earned,
                "earned_today": today_total,
                "average_days": stats["days"] if stats else 0,
                "average_daily": stats["average"] if stats else None,
                "eta_days": stats["eta_days"] if stats else None,
            }
            self.report["experience_progress_status"] = "확인 완료"
        except Exception as exc:
            self.report["experience_progress_status"] = "현재 레벨·경험치는 확인했지만 일일 경험치 통계를 저장하지 못함"
            self.report["experience_progress_error"] = type(exc).__name__
            print("[경험치 통계 저장 실패] " + type(exc).__name__, flush=True)

    def account_check(self):
        self.report["phase"] = "로그인한 계정과 닉네임 확인"
        self.page.locator("#invenAttendCheck").wait_for()
        # Positive account evidence: never trust disappearance of login alone.
        expected = self.page.get_by_text(re.compile(re.escape(self.nickname) + r"\s*님의 포인트"))
        self.wait(lambda: expected.count() == 1 and expected.is_visible(), 20)

    def login(self):
        self.report["phase"] = "GitHub 로그인 정보 설정 확인"
        user = os.getenv("INVEN_ID", "")
        password = os.getenv("INVEN_PASSWORD", "")
        if not user or not password:
            raise StopRun("GitHub Secrets에 INVEN_ID와 INVEN_PASSWORD를 등록하세요.", "CONFIG_MISSING")
        # Snapshot before submitting credentials so login-awarded EXP is counted.
        self.report["phase"] = "로그인 전 인벤 레벨·경험치 확인"
        self.experience_before = self.read_member_progress()
        self.report["phase"] = "인벤 로그인 페이지 연결"
        self.goto(LOGIN)
        self.report["phase"] = "아이디와 비밀번호 입력"
        self.stop_on_captcha()
        self.page.locator('input[name="user_id"]').fill(user)
        self.page.locator('input[name="password"]').fill(password)
        self.report["phase"] = "로그인 요청 및 인증 결과 확인"
        # Only wording that appears after submission counts as evidence, so
        # permanent help text on the login page cannot stop a valid login.
        text_before = self.page_text()
        self.submitting_login = True
        self.page.locator("#loginBtn").click()
        self.report['login_request_submitted'] = True
        # A successful first login may stay on member.inven.co.kr to display
        # daily login rewards. URL departure alone is not authentication proof.
        transition_timeout = False
        def left_login_page():
            self.stop_on_captcha()
            return "/mlogin" not in self.page.url
        try:
            self.wait(left_login_page, 25)
        except StopRun as exc:
            if exc.code != 'TIMEOUT':
                raise
            transition_timeout = True
        self.guard()
        self.stop_on_captcha()
        text_after = self.page_text()
        if CAPTCHA_TEXT.search(text_after) and not CAPTCHA_TEXT.search(text_before):
            raise StopRun('로그인 제출 뒤 캡차(자동입력 방지) 안내가 표시되어 중단했습니다.', 'CAPTCHA_REQUIRED')
        if self.password_change_form() or (
                PASSWORD_CHANGE.search(text_after) and not PASSWORD_CHANGE.search(text_before)):
            self.password_change_seen = True
        login_form_remained = self.page.locator('#loginBtn').is_visible()
        self.report['login_transition'] = (
            '로그인 화면 전환 시간 초과' if transition_timeout else
            '회원 페이지에 머묾' if 'member.inven.co.kr' in self.page.url else
            '다른 페이지로 이동')
        self.report["phase"] = "출석 페이지 연결"
        # Read-only verification; never submit credentials a second time.
        self.goto(BASE + "/attendance/")
        try:
            self.account_check()
        except Exception as exc:
            if getattr(exc, 'code', None) != 'TIMEOUT' and type(exc).__name__ != 'TimeoutError':
                raise
            if self.password_change_seen:
                raise StopRun('로그인 제출 뒤 비밀번호 변경 화면이 표시됐고, 출석 페이지에서 본인 계정이 확인되지 않았습니다.', 'PASSWORD_CHANGE_REQUIRED') from None
            if login_form_remained:
                raise StopRun('로그인 제출 후에도 로그인 입력 화면이 남았고, 출석 페이지에서 본인 계정도 확인되지 않았습니다.', 'AUTH_FAILED') from None
            if self.logged_out():
                raise StopRun('로그인 제출 후 출석 페이지가 로그아웃 상태로 표시됐습니다.', 'AUTH_FAILED') from None
            raise
        finally:
            self.submitting_login = False
        self.login_verified = True
        self.report["login"] = "로그인 성공; 본인 닉네임 확인 완료; " + self.report['login_transition']
        if self.check_only:
            self.report["phase"] = "읽기 전용 인벤 레벨·경험치 확인"
            progress = self.read_member_progress()
            if progress:
                self.report["experience_after"] = progress
                self.report["experience_progress_status"] = "확인 완료 (읽기 전용 점검; 경험치 통계는 갱신하지 않음)"
            else:
                self.report["experience_progress_status"] = "읽기 전용 점검에서 인벤 레벨·경험치 영역을 확인하지 못함"

    def attend(self):
        self.report["phase"] = "오늘 출석 횟수 읽기"
        count = self.page.locator("#invenAttendCheck .countNum")
        before = int(count.inner_text().strip())
        if self.check_only:
            self.report["attendance"] = "점검 모드: 도장 클릭 안 함"
            return
        alert_start = len(self.alerts)
        self.report["phase"] = "출석 도장 클릭 및 완료 확인"
        self.page.get_by_role("link", name="출석체크 도장찍기", exact=True).click()
        self.wait(lambda: int(count.inner_text().strip()) == before + 1 or
                  "attendance_already" in self.alerts[alert_start:])
        if int(count.inner_text().strip()) == before + 1:
            self.report["attendance"] = "출석 완료"
            self.report["phase"] = "새 출석 보상 읽기"
            # Exact reward label from the newly stamped row, no guessed totals.
            self.report["attendance_reward_label"] = self.page.locator(
                "#invenAttendCheck .countList > li").nth(before).locator(".goodsTitle").inner_text()
        else:
            self.report["attendance"] = "오늘 이미 출석 완료"

    def read_attendance_notes(self):
        self.report['phase'] = '출석 보상 쪽지함 연결'
        self.goto('https://www.inven.co.kr/member/note/')
        heading = self.page.locator('#noteMain h1')
        heading.wait_for(state='visible')
        if not heading.inner_text().startswith(self.nickname + '님의 받은 편지함'):
            raise StopRun('쪽지함에서 본인 계정을 확인하지 못했습니다.', 'NOTES_READ')
        self.report['phase'] = '출석 보상 쪽지 목록 주소 확인'
        list_urls = set()
        for option in self.page.locator('select option').filter(has_text=re.compile(r'^\s*50\s*$')).all():
            try:
                list_urls.add(note_list_url(option.get_attribute('value'), self.page.url))
            except StopRun:
                continue
        if len(list_urls) != 1:
            raise StopRun('쪽지함의 50개 목록 주소를 하나로 확인하지 못했습니다.', 'NOTES_READ')
        list_url = list_urls.pop()
        self.report['phase'] = '출석 보상 쪽지 목록 연결'
        self.goto(list_url)
        self.report['phase'] = '출석 보상 쪽지 목록 계정 확인'
        heading.wait_for(state='visible')
        if not heading.inner_text().startswith(self.nickname + '님의 받은 편지함'):
            raise StopRun('쪽지 목록에서 본인 계정을 확인하지 못했습니다.', 'NOTES_READ')
        self.report['phase'] = '출석 보상 쪽지 목록 표 확인'
        self.page.get_by_role('table').wait_for(state='visible')
        self.report['phase'] = '출석 보상 쪽지 대상 확인'
        today = datetime.now(ZoneInfo('Asia/Seoul')).strftime('%m-%d')
        targets = []
        already_read = 0
        for row in self.page.get_by_role('table').locator('tr.read, tr.unread').all():
            link = row.locator('td.title a')
            if link.count() != 1:
                continue
            note_id = attendance_note_id(link.inner_text(), row.locator('td.nickname').inner_text(),
                                         row.locator('td.date').inner_text(), link.get_attribute('href'), today)
            if note_id:
                if 'unread' in (row.get_attribute('class') or '').split():
                    targets.append(note_id)
                else:
                    already_read += 1
        self.report['notes_already_read'] = already_read
        if self.check_only:
            self.report['notes'] = f'점검 모드: 오늘 출석 쪽지 {len(targets)}통 안읽음; 읽음 처리 안 함'
            return
        self.report['notes_read'] = 0
        for note_id in targets:
            self.report['phase'] = '출석 보상 쪽지 열기'
            link = self.page.locator('td.title a[href="javascript:viewNote(' + note_id + ');"]')
            try:
                link.click(timeout=15000)
            except Exception as exc:
                # A navigation timeout can follow a successfully submitted read.
                # Never click twice: verify persisted row state instead.
                if type(exc).__name__ != 'TimeoutError':
                    raise
                self.report['note_open_navigation_timeout'] = True
            # The list's persisted read state is the completion evidence; a
            # detail page's optional back-to-list control is not required.
            self.report['phase'] = '출석 보상 쪽지 읽음 확인'
            self.goto(list_url)
            read_row = self.page.get_by_role('table').locator('tr.read').filter(
                has=self.page.locator('a[href="javascript:viewNote(' + note_id + ');"]'))
            read_row.wait_for(state='visible')
            self.report['notes_read'] += 1
            self.report['notes'] = f"오늘 출석 보상 쪽지 {self.report['notes_read']}통 읽음 확인 완료"
        if not targets:
            self.report['notes'] = f'오늘 출석 보상 쪽지 {already_read}통 이미 읽음; 새 안읽은 보상 쪽지 없음'

    def counts(self):
        return parse_counts(self.page.locator("#imarbleBoard .info1").inner_text())

    def logs(self, minimum_rows=0):
        self.report['phase'] = '보상 내역 버튼'
        self.page.locator("#logListObj").click()
        popup = self.page.locator("#poplog")
        self.report['phase'] = '보상 내역 팝업 표시'
        popup.locator(".pop").wait_for(state="visible")
        # The footer is populated with the rows. Never use the initial empty
        # DOM as a zero baseline while the site's request is still loading.
        self.report['phase'] = '보상 내역 합계 읽기'
        self.wait(lambda: "획득 포인트" in popup.locator(".totalReward").inner_text(), 20)
        self.report['phase'] = '보상 내역 행 읽기'
        self.wait(lambda: popup.locator("ul.list li").count() >= minimum_rows, 20)
        rows = popup.locator("ul.list li").all_inner_texts()
        if not all(re.search(r"\d{4}-\d{2}-\d{2}", row) for row in rows):
            raise StopRun("보상 내역 형식이 바뀌었습니다.", "HISTORY_MISMATCH")
        self.report['phase'] = '보상 내역 닫기'
        popup.locator("button.btn-close-pop").click()
        self.report['phase'] = '보상 내역 닫힘 확인'
        popup.locator(".pop").wait_for(state="hidden")
        self.report['phase'] = '보상 내역 형식 확인'
        return parse_log_rows(rows)

    def roll(self, paid=False):
        self.report["phase"] = "추가 주사위 구매 전 잔여 횟수 확인" if paid else "무료 주사위 사용 전 잔여 횟수 확인"
        before = self.counts()
        if paid and (before[0] != 0 or before[1] <= 0):
            raise StopRun("유료 주사위 실행 전 잔여 횟수가 맞지 않습니다.", "PURCHASE_UNCERTAIN")
        self.pending_purchase = paid
        reserved_before = self.budget.reserved
        self.report["phase"] = "추가 주사위 구매 및 사용 결과 확인" if paid else "무료 주사위 클릭 및 사용 결과 확인"
        self.page.locator("#imarbleBoard .rollingDice").click()
        wanted = (before[0], before[1] - 1) if paid else (before[0] - 1, before[1])
        self.report['roll_counts_before'] = list(before)
        self.report['roll_counts_expected'] = list(wanted)
        def result_confirmed():
            current = self.counts()
            self.report['roll_counts_last_seen'] = list(current)
            return current == wanted
        self.wait(result_confirmed, 40)
        self.report["phase"] = "추가 주사위 보상 팝업 표시" if paid else "무료 주사위 보상 팝업 표시"
        self.page.locator("#popreward .pop").wait_for(state="visible", timeout=45000)
        self.guard()
        if paid and self.budget.reserved - reserved_before != 100:
            raise StopRun("유료 주사위 구매 확인 기록이 일치하지 않습니다.", "PURCHASE_UNCERTAIN")
        # Observe completed reward popup before another click.
        self.page.locator("#popreward .titleInfo").filter(has_text="보상 지급").wait_for()
        self.report["phase"] = "주사위 보상 팝업 닫기"
        self.page.locator("#popreward .pop-background").click(position={"x": 5, "y": 5})
        self.page.locator("#popreward .pop").wait_for(state="hidden")
        self.pending_purchase = False
        key = "paid_rolls" if paid else "free_rolls"
        self.report[key] += 1
        if paid:
            self.budget.confirmed += 100

    def record_day_totals(self, rows, today):
        # A separate daily reconciliation can recover a prior failed report;
        # it is never confused with this invocation's zero-delta result.
        today_rows = {row for row in rows if today in row}
        self.report['marble_history_today'] = sorted(today_rows)
        reward, purchases, _ = delta_logs(set(), today_rows)
        self.report['marble_day_net'] = {**reward.as_dict(), 'ini': reward.ini - purchases * 100}
        self.report['marble_day_gross_ini'] = reward.ini
        self.report['marble_day_purchase_cost'] = purchases * 100

    def marble(self):
        now = datetime.now(ZoneInfo("Asia/Seoul"))
        self.report['phase'] = '마블 정기 정보 갱신 시간 확인'
        # Published restriction applies only to marble, in Korean local time.
        # 03:50 is inclusive; play may resume at 11:00 on the first day.
        if now.day == 1 and 230 <= now.hour * 60 + now.minute < 660:
            # Monthly reset window: not a failure. Attendance and notes still
            # run; daily_schedule.py keeps the cycle pending and reruns at the
            # first hourly slot at/after 11:00 so marble happens the same day.
            resume = now.replace(hour=11, minute=0, second=0, microsecond=0)
            self.report['marble_deferred_until'] = resume.isoformat(timespec='seconds')
            self.report['purchase_cost'] = 0
            self.report['marble'] = '매월 1일 정기 정보 갱신(03:50~11:00)으로 11:00 이후로 연기'
            return
        self.report["phase"] = "마블 페이지 연결"
        self.goto(BASE + "/imarble/")
        if self.page.get_by_role("button", name="로그인", exact=True).count():
            raise StopRun("마블 페이지에서 로그인 상태가 확인되지 않습니다.",
                          "SESSION_EXPIRED" if self.login_verified else "AUTH_REQUIRED")
        self.report["phase"] = "마블 잔여 주사위 횟수 읽기"
        self.page.locator("#imarbleBoard .rollingDice").wait_for()
        free, paid = self.counts()
        if self.check_only:
            # Read-only, dated reward records for diagnosing settlement failures.
            # Do not collect account details or any private messages.
            self.record_day_totals(self.logs(), now.strftime('%Y-%m-%d'))
            self.report["marble"] = f"점검 모드: 무료 {free}회·추가 {paid}회 남음; 실행 안 함"
            return
        before = self.logs()
        primary_error = None
        primary_phase = None
        try:
            for _ in range(free):
                self.roll()
            # Verify readable history BEFORE any purchase, even on first day.
            self.logs(minimum_rows=len(before) + self.report["free_rolls"])
            if self.paid_enabled:
                for _ in range(paid):
                    self.roll(paid=True)
            self.report["marble"] = "완료"
        except Exception as exc:
            primary_error = exc
            primary_phase = self.report.get('phase')
            self.report['marble'] = '일부 처리 후 중단; 아래 사용 횟수 확인'
            raise
        finally:
            # Reconcile partial successes even if a later operation fails.
            # Do not issue any further purchase after an ambiguous response.
            self.pending_purchase = False
            saved_error = self.dialog_stop
            self.dialog_stop = None
            try:
                after = self.logs(minimum_rows=len(before) + self.report["free_rolls"]
                                  + 2 * self.report["paid_rolls"])
                self.report['marble_history_today'] = sorted(
                    row for row in after if now.strftime('%Y-%m-%d') in row)
                self.report['phase'] = '마블 구매 기록 대조'
                if not before.issubset(after):
                    raise StopRun('기존 보상 기록이 사라져 정산할 수 없습니다.', 'HISTORY_MISMATCH')
                purchases = sum('주사위 구매' in row for row in after - before)
                if purchases * 100 > self.budget.reserved:
                    raise StopRun("외부 구매 기록이 섞여 이번 실행 손익을 확정할 수 없습니다.", "HISTORY_MISMATCH")
                if self.report["marble"] == "완료" and purchases * 100 != self.budget.confirmed:
                    raise StopRun("구매 기록과 사용 결과가 일치하지 않습니다.", "PURCHASE_UNCERTAIN")
                self.report["purchase_cost"] = purchases * 100
                self.report['phase'] = '마블 보상 기록 합산'
                reward, _, _ = delta_logs(before, after)
                self.report["marble_net"] = {**reward.as_dict(), "ini": reward.ini - purchases * 100}
                self.report["marble_gross_ini"] = reward.ini
                self.record_day_totals(after, now.strftime('%Y-%m-%d'))
            except Exception:
                if primary_error is None:
                    raise
                self.report['settlement_error'] = '추가 오류로 실제 보상·구매비 정산도 완료하지 못했습니다. 인벤 보상 내역을 직접 확인하세요.'
            finally:
                self.report['purchase_reserved'] = self.budget.reserved
                if primary_phase:
                    self.report['phase'] = primary_phase
                self.dialog_stop = saved_error

    def complete_daily_tasks(self):
        try:
            self.marble()
        except StopRun as exc:
            # A reward-history parsing error does not prevent reading an
            # already-issued attendance note. Preserve the original error.
            if exc.code not in ('HISTORY_MISMATCH', 'SITE_MAINTENANCE'):
                raise
            if exc.code == 'SITE_MAINTENANCE':
                self.report['marble'] = '인벤 점검 중: 이번 실행 건너뜀; 다음 예약에서 재확인'
            original_phase = self.report.get('phase')
            original_dialog_stop = self.dialog_stop
            if exc.code == 'SITE_MAINTENANCE':
                self.dialog_stop = None
            try:
                self.read_attendance_notes()
            except Exception as notes_exc:
                notes_phase = self.report.get('phase', '출석 보상 쪽지 확인')
                notes_reason = str(notes_exc) if isinstance(notes_exc, StopRun) else ('화면 항목 대기 시간 초과' if type(notes_exc).__name__ == 'TimeoutError' else '쪽지 화면 처리 오류')
                self.report['notes_error'] = {'phase': notes_phase, 'reason': notes_reason}
                self.report['notes'] = notes_phase + '에서 중단: ' + notes_reason
            finally:
                self.report['phase'] = original_phase
                self.dialog_stop = original_dialog_stop
            raise
        self.read_attendance_notes()


def record_error(report, exc):
    if report.get('login_request_submitted') and report.get('login') == '시작 전':
        report['login'] = '로그인 요청 제출 완료; 본인 계정 확인 전'
    code = getattr(exc, 'code', None)
    phase = report.get('phase', '')
    if code in (None, 'TIMEOUT'):
        if phase == '로그인 요청 및 인증 결과 확인':
            code = 'AUTH_FAILED'
        elif phase == '로그인한 계정과 닉네임 확인':
            code = 'ACCOUNT_CHECK'
        elif phase.startswith('출석 보상 쪽지'):
            code = 'NOTES_READ'
        elif phase == '실행용 브라우저 시작':
            code = 'BROWSER_SETUP'
        elif code is None:
            code = 'TIMEOUT' if type(exc).__name__ == 'TimeoutError' else 'UI_CHANGED'
    # All StopRun messages are curated local strings; no raw browser exceptions.
    failure(report, code, str(exc) if isinstance(exc, StopRun) else None,
            type(exc).__name__)


def log_failure(report):
    """Curated code and phase only; the Actions log is public."""
    problem = report.get('failure')
    if problem:
        retry = '중단' if problem['code'] in TERMINAL_CODES else '가능'
        print(f"[중단 원인] {problem['code']} | 단계: {report.get('phase')} | 예약 재시도: {retry}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--free-only', action='store_true')
    args = parser.parse_args()
    report = base_report()
    report['check_only'] = args.check_only
    browser = context = bot = None
    try:
        report['phase'] = '실행용 브라우저 시작'
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(locale='ko-KR', timezone_id='Asia/Seoul')
                page = context.new_page()
                page.set_default_timeout(20000)
                bot = Bot(page, os.getenv('INVEN_NICKNAME', '활강'), args.check_only, not args.free_only)
                report = bot.report
                bot.login()
                bot.attend()
                bot.complete_daily_tasks()
                if not args.check_only:
                    bot.capture_experience_after()
                bot.guard()
                if report.get('marble_deferred_until'):
                    report['status'] = 'deferred'
                    report['phase'] = '출석·쪽지 처리 완료; 마블은 11:00 이후로 연기'
                else:
                    report['status'] = 'check_passed' if args.check_only else 'completed'
                    report['phase'] = '전체 처리 및 손익 확인 완료'
            except Exception as exc:
                record_error(report, bot.classify(exc) if bot else exc)
            finally:
                if bot:
                    if not args.check_only and 'experience_after' not in report:
                        try:
                            bot.capture_experience_after()
                        except Exception:
                            report['experience_progress_status'] = '실행 후 경험치 확인 중 오류; 통계에서 제외'
                    report['purchase_reserved'] = bot.budget.reserved
                for resource in (context, browser):
                    if resource:
                        try:
                            resource.close()
                        except Exception:
                            # A browser-close failure cannot overwrite an earlier
                            # purchase or login error or discard a successful result.
                            report['cleanup_warning'] = '브라우저 종료 확인 실패; 보상 결과는 위 내용 기준'
    except Exception as exc:
        if report.get('failure') is None:
            record_error(report, exc)
    log_failure(report)
    publish(report)
    return 0 if report['status'] in ('completed', 'check_passed', 'deferred') else 1


if __name__ == '__main__':
    raise SystemExit(main())
