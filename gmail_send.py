"""Send the rendered daily report through Gmail API using an OAuth refresh token."""
from __future__ import annotations

import argparse
import base64
import os
import sys
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote


TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPE = "https://www.googleapis.com/auth/gmail.send"


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Required environment variable is missing: {name}")
    return value


def access_token() -> str:
    import requests
    response = requests.post(
        TOKEN_URL,
        data={
            "client_id": required("GMAIL_CLIENT_ID"),
            "client_secret": required("GMAIL_CLIENT_SECRET"),
            "refresh_token": required("GMAIL_REFRESH_TOKEN"),
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"Google OAuth token refresh failed ({response.status_code}): {response.text[:500]}")
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("Google OAuth response did not include an access token.")
    return token


def build_message(to: str, subject: str, plain_text: str, html_text: str, image_path: Path, image_only: bool = False) -> str:
    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(plain_text, charset="utf-8")
    if image_path.exists() and image_only:
        message.add_attachment(
            image_path.read_bytes(),
            maintype="image",
            subtype="png",
            filename=image_path.name,
        )
    elif not image_only:
        message.add_alternative(html_text, subtype="html", charset="utf-8")
        if image_path.exists():
            html_part = message.get_payload()[-1]
            html_part.add_related(
                image_path.read_bytes(),
                maintype="image",
                subtype="png",
                cid="<daily-report>",
                filename="daily-report.png",
                disposition="inline",
            )
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    return raw


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", default="mail-preview/daily-report.txt")
    parser.add_argument("--html", default="mail-preview/daily-report.html")
    parser.add_argument("--image", default="mail-preview/daily-report.png")
    parser.add_argument("--image-only", action="store_true")
    parser.add_argument("--subject", default="인벤 · WoW · PoE 일일 자동화 보고")
    args = parser.parse_args()

    recipient = required("GMAIL_TO")
    raw = build_message(
        recipient,
        args.subject,
        Path(args.text).read_text(encoding="utf-8"),
        Path(args.html).read_text(encoding="utf-8"),
        Path(args.image),
        image_only=args.image_only,
    )
    import requests
    response = requests.post(
        SEND_URL,
        headers={"Authorization": f"Bearer {access_token()}"},
        json={"raw": raw},
        timeout=30,
    )
    if not response.ok:
        raise RuntimeError(f"Gmail send failed ({response.status_code}): {response.text[:500]}")
    result = response.json()
    print(f"GMAIL_SENT message_id={result.get('id', '')} thread_id={result.get('threadId', '')}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"메일 발송 실패: {exc}", file=sys.stderr)
        raise
