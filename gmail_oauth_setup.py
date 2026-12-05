"""One-time local OAuth authorization for Gmail daily-report sending.

Run on the user's Windows PC after setting GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET.
The refresh token is printed once; store it only in GitHub Actions Secrets.
"""
from __future__ import annotations

import getpass
import os
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def main() -> None:
    client_id = os.environ.get("GMAIL_CLIENT_ID", "").strip() or input("Google OAuth Client ID: ").strip()
    client_secret = os.environ.get("GMAIL_CLIENT_SECRET", "").strip() or getpass.getpass("Google OAuth Client Secret (입력값 비표시): ").strip()
    if not client_id or not client_secret:
        raise SystemExit("Client ID와 Client Secret이 모두 필요합니다.")

    config = {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }
    flow = InstalledAppFlow.from_client_config(config, SCOPES)
    credentials = flow.run_local_server(
        host="localhost",
        port=0,
        access_type="offline",
        prompt="consent",
        authorization_prompt_message="브라우저에서 Google 계정을 선택하고 Gmail 발송 권한을 승인하세요.",
        success_message="Gmail 발송 권한 승인이 완료됐습니다. 이 창을 닫아도 됩니다.",
    )
    if not credentials.refresh_token:
        raise SystemExit(
            "Refresh token was not returned. Revoke this app's access in Google Account "
            "security settings, then run this script again with prompt=consent."
        )
    print("\n인증 완료. 아래 refresh token을 GitHub Actions Secret GMAIL_REFRESH_TOKEN에 저장하세요.")
    print(credentials.refresh_token)
    print("\n보안 주의: 토큰을 채팅, 저장소 파일, Issue, 로그에 올리지 마세요.")


if __name__ == "__main__":
    main()
