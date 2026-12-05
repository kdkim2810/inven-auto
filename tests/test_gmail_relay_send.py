import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import requests

import gmail_relay_send


class GmailRelaySenderTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "report.txt").write_text("daily report", encoding="utf-8")
        (self.root / "report.html").write_text('<img src="cid:daily-report">', encoding="utf-8")
        (self.root / "report.png").write_bytes(b"fake-png")
        self.args = argparse.Namespace(
            text=str(self.root / "report.txt"),
            html=str(self.root / "report.html"),
            image=str(self.root / "report.png"),
            image_only=False,
            subject="daily",
        )
        self.env = patch.dict(os.environ, {
            "GMAIL_TO": "test@example.com",
            "GMAIL_RELAY_TOKEN": "test-token",
            "GMAIL_RELAY_URL": "https://relay.example/exec",
            "GMAIL_REPORT_ID": "2026-12-04:initial",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_payload_carries_stable_idempotency_key_and_inline_image(self):
        payload = gmail_relay_send.build_payload(self.args)
        self.assertEqual(payload["idempotency_key"], "2026-12-04:initial")
        self.assertEqual(payload["report_id"], "2026-12-04:initial")
        self.assertEqual(payload["to"], "test@example.com")
        self.assertTrue(payload["image_base64"])
        self.assertIn("cid:daily-report", payload["html"])

    @patch("gmail_relay_send.requests.post")
    def test_duplicate_response_is_successful_delivery_ack(self, post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "ok": True, "duplicate": True, "idempotency_key": "2026-12-04:initial"
        }
        post.return_value = response
        result = gmail_relay_send.send_payload(gmail_relay_send.build_payload(self.args))
        self.assertTrue(result["duplicate"])
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs["timeout"], (15.0, 120.0))
        self.assertTrue(post.call_args.kwargs["allow_redirects"])

    @patch("gmail_relay_send.requests.post", side_effect=requests.Timeout("read timed out"))
    def test_transport_timeout_is_ambiguous_and_never_retried_in_process(self, post):
        payload = gmail_relay_send.build_payload(self.args)
        with self.assertRaisesRegex(RuntimeError, "GMAIL_DELIVERY_UNKNOWN"):
            gmail_relay_send.send_payload(payload)
        post.assert_called_once()

    def test_fallback_id_is_deterministic_when_explicit_id_is_absent(self):
        with patch.dict(os.environ, {"GMAIL_TO": "test@example.com", "GMAIL_RELAY_TOKEN": "test-token"}, clear=True):
            first = gmail_relay_send.build_payload(self.args)["idempotency_key"]
            second = gmail_relay_send.build_payload(self.args)["idempotency_key"]
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("sha256-"))

    @patch("gmail_relay_send.requests.post")
    def test_relay_rejection_is_not_reported_as_success(self, post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "ok": False, "delivery_unknown": True, "error": "previous_attempt_unknown"
        }
        post.return_value = response
        with self.assertRaisesRegex(RuntimeError, "GMAIL_RELAY_UNKNOWN"):
            gmail_relay_send.send_payload(gmail_relay_send.build_payload(self.args))


if __name__ == "__main__":
    unittest.main()
