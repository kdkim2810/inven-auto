"""Run locally: the user signs in; only an encrypted target-site session is saved."""
from getpass import getpass
from pathlib import Path
import json

from happy import ORIGIN, balance, key


def main():
    from playwright.sync_api import sync_playwright
    account = input('Google email (same as HAPPY_GOOGLE_EMAIL): ').strip()
    password = getpass('Password used in HAPPY_GOOGLE_PASSWORD (encryption only): ')
    if not account or not password:
        raise SystemExit('Account and encryption password are required.')
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(timezone_id='Asia/Seoul')
        page = context.new_page()
        page.goto(ORIGIN + '/login/')
        print('Sign in yourself in the opened window. Do not disable 2FA or solve blocks by changing security settings.')
        print('If Google rejects this browser, stop and close this tool. No bypass is provided.')
        input('After the site shows you are signed in, press Enter here: ')
        try:
            balance(page, account)
        except Exception:
            browser.close()
            raise SystemExit('Target-site login/account verification failed. No session was exported.') from None
        state = context.storage_state()
        state['origins'] = [s for s in state['origins'] if s['origin'] == ORIGIN]
        state['cookies'] = [s for s in state['cookies'] if s['domain'].lstrip('.') in
                            ('www.xn--b20bo9bgx6cnga.com', 'xn--b20bo9bgx6cnga.com')]
        browser.close()
    payload = key(password, account).encrypt(json.dumps({'storage': state}).encode())
    folder = Path('.private')
    folder.mkdir(mode=0o700, exist_ok=True)
    output = folder / 'session-seed.txt'
    output.write_bytes(payload)
    output.chmod(0o600)
    print('Encrypted session saved to .private/session-seed.txt')
    print('Put its contents directly into HAPPY_SESSION_ENCRYPTED in both GitHub repositories.')
    print('Never send the file or its contents in chat. Only the owner should access it.')


if __name__ == '__main__':
    main()
