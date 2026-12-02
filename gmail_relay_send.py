"""Send the rendered daily report through a private Google Apps Script relay."""
from __future__ import annotations
import argparse, base64, os
from pathlib import Path
import requests

def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Required environment variable is missing: {name}")
    return value

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", default="mail-preview/daily-report.txt")
    parser.add_argument("--html", default="mail-preview/daily-report.html")
    parser.add_argument("--image", default="mail-preview/daily-report.png")
    parser.add_argument("--image-only", action="store_true")
    parser.add_argument("--subject", default="인벤 · WoW · PoE 일일 자동화 보고")
    args = parser.parse_args()
    image = Path(args.image)
    payload = {
        "token": required("GMAIL_RELAY_TOKEN"),
        "to": required("GMAIL_TO"),
        "subject": args.subject,
        "text": Path(args.text).read_text(encoding="utf-8"),
        # Backward-compatible aliases for older deployed relay revisions.
        "body": Path(args.text).read_text(encoding="utf-8"),
        "textBody": Path(args.text).read_text(encoding="utf-8"),
        "message": Path(args.text).read_text(encoding="utf-8"),
        "recipient": required("GMAIL_TO"),
        "email": required("GMAIL_TO"),
        "toEmail": required("GMAIL_TO"),
        "html": "" if args.image_only else Path(args.html).read_text(encoding="utf-8"),
        "image_base64": base64.b64encode(image.read_bytes()).decode("ascii") if image.exists() else "",
    }
    response = requests.post(required("GMAIL_RELAY_URL"), json=payload, timeout=60)
    response.raise_for_status()
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Apps Script relay returned a non-JSON response; check deployment access settings") from exc
    if not result.get("ok"):
        raise RuntimeError(f"Apps Script Gmail relay failed: {result.get('error', 'unknown error')}")
    print("GMAIL_RELAY_SENT")
if __name__ == "__main__":
    main()
