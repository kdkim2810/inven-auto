from __future__ import annotations

import base64
import tempfile
import unittest
from email import message_from_bytes
from email.policy import default
from pathlib import Path

from gmail_send import build_message


class GmailMimeTests(unittest.TestCase):
    def test_html_is_alternative_to_plain_text_and_png_is_inline(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "daily-report.png"
            image_path.write_bytes(b"fake-png-bytes")
            raw = build_message(
                "recipient@example.com",
                "HTML report test",
                "Plain-text fallback",
                "<html><body><h1 style='color:#4ade80'>HTML report</h1><img src='cid:daily-report'></body></html>",
                image_path,
            )
            decoded = base64.urlsafe_b64decode(raw.encode("ascii"))
            message = message_from_bytes(decoded, policy=default)

        self.assertTrue(message.is_multipart())
        self.assertEqual(message.get_content_type(), "multipart/alternative")
        parts = list(message.iter_parts())
        self.assertEqual(parts[0].get_content_type(), "text/plain")
        self.assertIn("Plain-text fallback", parts[0].get_content())
        html_related = parts[1]
        self.assertEqual(html_related.get_content_type(), "multipart/related")
        related_parts = list(html_related.iter_parts())
        self.assertEqual(related_parts[0].get_content_type(), "text/html")
        self.assertIn("color:#4ade80", related_parts[0].get_content())
        self.assertEqual(related_parts[1].get_content_type(), "image/png")
        self.assertEqual(related_parts[1]["Content-ID"], "<daily-report>")
        self.assertEqual(related_parts[1].get_content_disposition(), "inline")


if __name__ == "__main__":
    unittest.main()
