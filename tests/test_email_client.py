"""Tests for IMAP/email helper behavior."""

from __future__ import annotations

import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

import email_client


class _FakeIMAP:
    """Small IMAP stub for poll/ack unit tests."""

    def __init__(self, messages: dict[str, EmailMessage]) -> None:
        self.messages = messages
        self.uid_store_calls: list[tuple[str, tuple[object, ...]]] = []

    def login(self, *_args, **_kwargs) -> tuple[str, list[bytes]]:
        return ("OK", [b""])

    def select(self, *_args, **_kwargs) -> tuple[str, list[bytes]]:
        return ("OK", [b""])

    def uid(self, command: str, *args: object) -> tuple[str, list[object]]:
        lowered = command.lower()
        if lowered == "search":
            joined = " ".join(self.messages).encode("utf-8")
            return ("OK", [joined])
        if lowered == "fetch":
            raw_uid = args[0]
            uid = raw_uid.decode("utf-8") if isinstance(raw_uid, bytes) else str(raw_uid)
            return ("OK", [(b"RFC822", self.messages[uid].as_bytes())])
        if lowered == "store":
            self.uid_store_calls.append((command, args))
            return ("OK", [b""])
        raise AssertionError("Unexpected IMAP UID command: %s" % command)

    def logout(self) -> tuple[str, list[bytes]]:
        return ("BYE", [b""])


class EmailClientHelperTestCase(unittest.TestCase):
    """Verify attachment safety, HTML fallback, and deferred IMAP ack."""

    def test_extract_body_falls_back_to_html(self) -> None:
        """HTML-only replies should still produce readable body text."""
        msg = EmailMessage()
        msg["Subject"] = "Reply"
        msg.add_alternative(
            "<div>The HS code is <b>100630</b><br>Please proceed.</div>",
            subtype="html",
        )

        body = email_client._extract_body(msg)

        self.assertIn("The HS code is 100630", body)
        self.assertIn("Please proceed.", body)

    def test_pdf_attachments_are_sanitized_and_unique(self) -> None:
        """Attachment paths should stay inside temp and not collide."""
        msg = EmailMessage()
        msg["Message-ID"] = "<safe-files@example.com>"
        msg.set_content("See attached.")
        msg.add_attachment(
            b"first-pdf",
            maintype="application",
            subtype="pdf",
            filename="../invoice.pdf",
        )
        msg.add_attachment(
            b"second-pdf",
            maintype="application",
            subtype="pdf",
            filename="..\\invoice.pdf",
        )

        temp_root = Path(__file__).resolve().parents[1] / "logs"
        temp_root.mkdir(exist_ok=True)
        temp_dir = Path(tempfile.mkdtemp(prefix="email-client-test-", dir=temp_root))
        with mock.patch.object(email_client, "_TEMP_DIR", str(temp_dir)):
            with mock.patch("builtins.open", mock.mock_open()) as mocked_open:
                saved = email_client._save_pdf_attachments(
                    msg,
                    message_id=msg["Message-ID"],
                )

        self.assertEqual(mocked_open.call_count, 2)

        self.assertEqual(len(saved), 2)
        self.assertNotEqual(saved[0], saved[1])
        for path in saved:
            self.assertTrue(path.endswith(".pdf"))
            self.assertNotIn("..", path)
            self.assertIn("invoice_", path)

    def test_poll_inbox_defers_ack_until_explicit_mark_seen(self) -> None:
        """Polling should not acknowledge IMAP mail before processing finishes."""
        msg = EmailMessage()
        msg["From"] = "demo@example.com"
        msg["Subject"] = "Invoice"
        msg["Message-ID"] = "<mail-1@example.com>"
        msg.set_content("Body only")
        fake_imap = _FakeIMAP({"101": msg})

        with mock.patch("email_client.imaplib.IMAP4_SSL", return_value=fake_imap):
            emails = email_client.poll_inbox()
            self.assertEqual(len(emails), 1)
            self.assertEqual(emails[0].imap_uid, "101")
            self.assertEqual(fake_imap.uid_store_calls, [])

            acknowledged = email_client.mark_email_seen("101")

        self.assertTrue(acknowledged)
        self.assertEqual(len(fake_imap.uid_store_calls), 1)


if __name__ == "__main__":
    unittest.main()
