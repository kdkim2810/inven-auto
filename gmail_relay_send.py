"""Send the rendered daily report through a private Google Apps Script relay.

The report ID is stable across hourly delivery retries. The relay must persist this
ID before returning so a lost ContentService response cannot cause a duplicate email.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path

import requests


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Required environment variable is missing: {name}")
    return value


def build_payload(args) -> dict:
    text = Path(args.text).read_text(encoding="utf-8")
    html = "" if args.image_only else Path(args.html).read_text(encoding="utf-8")
    image = Path(args.image)
    image_base64 = base64.b64encode(image.read_bytes()).decode("ascii") if image.is_file() else ""
    recipient = required("GMAIL_TO")
    subject = args.subject

    # Explicit report IDs come from daily_schedule.py (cycle + notice type), so
    # hourly retries and GitHub reruns share the same idempotency key.
    report_id = os.getenv("GMAIL_REPORT_ID", "").strip()
    if not report_id:
        digest = hashlib.sha256()
        for part in (recipient, subject, text, html, image_base64):
            digest.update(part.encode("utf-8"))
            digest.update(b"\\0")
        report_id = "sha256-" + digest.hexdigest()

    return {
        "token": required("GMAIL_RELAY_TOKEN"),
        "to": recipient,
        "subject": subject,
        "text": text,
        # Backward-compatible aliases for older deployed relay revisions.
        "body": text,
        "textBody": text,
        "message": text,
        "recipient": recipient,
        "email": recipient,
        "toEmail": recipient,
        "html": html,
        "image_base64": image_base64,
        "idempotency_key": report_id,
        "report_id": report_id,
    }


def send_payload(payload: dict) -> dict:
    url = required("GMAIL_RELAY_URL")
    connect_timeout = float(os.getenv("GMAIL_RELAY_CONNECT_TIMEOUT", "15"))
    read_timeout = float(os.getenv("GMAIL_RELAY_READ_TIMEOUT", "120"))
    if connect_timeout <= 0 or read_timeout <= 0:
        raise RuntimeError("GMAIL_RELAY_*_TIMEOUT values must be positive")

    try:
        response = requests.post(
            url,
            json=payload,
            timeout=(connect_timeout, read_timeout),
            allow_redirects=True,
        )
    except requests.RequestException as exc:
        # A timeout after POST is ambiguous: Gmail may already have accepted
        # the message. Never retry here with a new ID; the next scheduled
        # attempt must reuse this report ID and the relay's idempotency ledger.
        raise RuntimeError(
            "GMAIL_DELIVERY_UNKNOWN: relay transport failed after request start; "
            f"report_id={payload['idempotency_key']}. Do not create a new report ID. "
            "The next retry is safe only after the idempotent relay is deployed."
        ) from exc

    try:
        response.raise_for_status()
    except requests.HTTPError as exc:
        raise RuntimeError(
            f"GMAIL_RELAY_HTTP_ERROR: status={response.status_code}; "
            f"report_id={payload['idempotency_key']}; response={response.text[:500]!r}"
        ) from exc

    try:
        result = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "GMAIL_DELIVERY_UNKNOWN: relay returned non-JSON after POST; "
            f"report_id={payload['idempotency_key']}. Delivery must be reconciled by "
            "retrying the same ID against an idempotent relay."
        ) from exc

    if not isinstance(result, dict):
        raise RuntimeError("GMAIL_RELAY_PROTOCOL_ERROR: response must be a JSON object")
    if result.get("ok") is not True:
        state = "unknown" if result.get("delivery_unknown") else "rejected"
        raise RuntimeError(
            f"GMAIL_RELAY_{state.upper()}: {result.get('error', 'unknown error')}; "
            f"report_id={payload['idempotency_key']}"
        )
    if result.get("idempotency_key") and result["idempotency_key"] != payload["idempotency_key"]:
        raise RuntimeError("GMAIL_RELAY_PROTOCOL_ERROR: idempotency key mismatch")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--text", default="mail-preview/daily-report.txt")
    parser.add_argument("--html", default="mail-preview/daily-report.html")
    parser.add_argument("--image", default="mail-preview/daily-report.png")
    parser.add_argument("--image-only", action="store_true")
    parser.add_argument("--subject", default="인벤 · WoW · PoE 일일 자동화 보고")
    args = parser.parse_args()

    payload = build_payload(args)
    result = send_payload(payload)
    delivery = "duplicate already sent" if result.get("duplicate") else "sent"
    print(f"GMAIL_RELAY_{delivery.upper()} report_id={payload['idempotency_key']}")


if __name__ == "__main__":
    main()
