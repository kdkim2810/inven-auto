"""Persistent Windows browser profile pilot for HappyDaenak.

The first login is completed manually in the visible browser. No CAPTCHA or
Google security challenge is automated or bypassed.
"""
import argparse
import os
from pathlib import Path
import sys
import time

from playwright.sync_api import sync_playwright
import happy

ORIGIN = happy.ORIGIN
PROFILE_DIR = Path(os.environ.get(
    "HAPPY_PROFILE_DIR",
    str(Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "HappyDaenak" / "ChromeProfile")
)).expanduser().resolve()


def launch(p):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    return p.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE_DIR),
        headless=False,
        locale="en-US",
        timezone_id="Asia/Seoul",
    )


def setup(wait_seconds):
    print("Chrome 창에서 해피대낙에 접속해 Google 로그인을 직접 완료하세요.")
    print("로그인 완료가 감지되면 브라우저를 닫고 프로필을 보존합니다.")
    print(f"프로필 경로: {PROFILE_DIR}")
    with sync_playwright() as p:
        context = launch(p)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(ORIGIN + "/login/", wait_until="domcontentloaded")
        deadline = time.monotonic() + wait_seconds
        try:
            while time.monotonic() < deadline:
                if happy.is_signed_in(page):
                    print("로그인 확인 완료. 지속형 브라우저 프로필에 저장됐습니다.")
                    return 0
                page.wait_for_timeout(1000)
            print("시간 초과: 로그인 확인이 완료되지 않았습니다.", file=sys.stderr)
            return 2
        finally:
            context.close()


def check(account):
    if not account:
        print("HAPPY_GOOGLE_EMAIL secret이 설정되지 않았습니다.", file=sys.stderr)
        return 2
    if not PROFILE_DIR.exists():
        print("지속형 Chrome 프로필이 없습니다. 먼저 mode=setup을 실행하세요.", file=sys.stderr)
        return 2

    with sync_playwright() as p:
        context = launch(p)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            first = happy.balance(page, account)
            print(f"첫 실행 로그인 확인 및 잔액 조회 성공: {first:,}P")
        finally:
            context.close()

        # Reopen the exact same on-disk profile to prove persistence across restarts.
        context = launch(p)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            second = happy.balance(page, account)
            if second != first:
                print("재실행 후 잔액이 달라졌습니다. 수동 확인이 필요합니다.", file=sys.stderr)
                return 1
            print(f"브라우저 재실행 후 세션 복원 성공: {second:,}P")
            print("검증만 수행했습니다. 후기 등록이나 포인트 사용은 하지 않았습니다.")
            return 0
        finally:
            context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--wait-seconds", type=int, default=600)
    args = parser.parse_args()
    if args.setup == args.check:
        parser.error("Choose exactly one of --setup or --check")
    if args.setup:
        return setup(max(60, args.wait_seconds))
    return check(os.getenv("HAPPY_GOOGLE_EMAIL", "").strip())


if __name__ == "__main__":
    raise SystemExit(main())
