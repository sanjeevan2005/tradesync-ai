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

    def __init__(
        self,
        messages: dict[str, EmailMessage],
        search_results: dict[tuple[str, ...], list[str]] | None = None,
    ) -> None:
        self.messages = messages
        self.search_results = search_results or {}
        self.uid_fetch_calls: list[str] = []
        self.uid_store_calls: list[tuple[str, tuple[object, ...]]] = []
        self.capabilities = (b"IMAP4rev1", b"X-GM-EXT-1")

    def login(self, *_args, **_kwargs) -> tuple[str, list[bytes]]:
        return ("OK", [b""])

    def select(self, *_args, **_kwargs) -> tuple[str, list[bytes]]:
        return ("OK", [b""])

    def uid(self, command: str, *args: object) -> tuple[str, list[object]]:
        lowered = command.lower()
        if lowered == "search":
            criteria = tuple(str(arg) for arg in args[1:])
            if self.search_results:
                matched_uids = self.search_results.get(criteria, [])
                joined = " ".join(matched_uids).encode("utf-8")
                return ("OK", [joined])
            joined = " ".join(self.messages).encode("utf-8")
            return ("OK", [joined])
        if lowered == "fetch":
            raw_uid = args[0]
            uid = raw_uid.decode("utf-8") if isinstance(raw_uid, bytes) else str(raw_uid)
            self.uid_fetch_calls.append(uid)
            return ("OK", [(b"RFC822", self.messages[uid].as_bytes())])
        if lowered == "store":
            self.uid_store_calls.append((command, args))
            return ("OK", [b""])
        raise AssertionError("Unexpected IMAP UID command: %s" % command)

    def logout(self) -> tuple[str, list[bytes]]:
        return ("BYE", [b""])


class EmailClientHelperTestCase(unittest.TestCase):
    """Verify attachment safety, HTML fallback, and deferred IMAP ack."""

    def setUp(self) -> None:
        email_client._IGNORED_IMAP_UIDS.clear()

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

    def test_quote_imap_string_escapes_search_values(self) -> None:
        """IMAP SEARCH values with spaces or quotes should be safely quoted."""
        self.assertEqual(
            email_client._quote_imap_string('in:inbox "commercial invoice"'),
            '"in:inbox \\"commercial invoice\\""',
        )

    def test_resolve_sender_address_prefers_reply_to(self) -> None:
        """Reply-To should win over From for follow-up delivery."""
        msg = EmailMessage()
        msg["From"] = "Claude <no-reply@email.claude.com>"
        msg["Reply-To"] = "real.sender@example.com"

        self.assertEqual(email_client._resolve_sender_address(msg), "real.sender@example.com")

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
            self.assertEqual(emails[0].sender, "demo@example.com")
            self.assertEqual(fake_imap.uid_store_calls, [])

            acknowledged = email_client.mark_email_seen("101")

        self.assertTrue(acknowledged)
        self.assertEqual(len(fake_imap.uid_store_calls), 1)

    def test_poll_inbox_fetches_only_gmail_candidate_uids(self) -> None:
        """Gmail raw search should keep irrelevant unread mail out of the fetch loop."""
        invoice_msg = EmailMessage()
        invoice_msg["From"] = "shipper@example.com"
        invoice_msg["Subject"] = "Invoice RT/EXP/0347"
        invoice_msg["Message-ID"] = "<mail-2@example.com>"
        invoice_msg.set_content("Commercial invoice attached.")

        newsletter_msg = EmailMessage()
        newsletter_msg["From"] = "news@example.com"
        newsletter_msg["Subject"] = "Weekend update"
        newsletter_msg["Message-ID"] = "<mail-3@example.com>"
        newsletter_msg.set_content("Nothing trade related here.")

        fake_imap = _FakeIMAP(
            {"101": newsletter_msg, "202": invoice_msg},
            search_results={
                (
                    "X-GM-RAW",
                    email_client._quote_imap_string(email_client._build_gmail_raw_query()),
                ): ["202"],
                ("UNSEEN", "HEADER", "In-Reply-To", email_client._quote_imap_string("<")): [],
                ("UNSEEN", "HEADER", "References", email_client._quote_imap_string("<")): [],
            },
        )

        with mock.patch("email_client.imaplib.IMAP4_SSL", return_value=fake_imap):
            emails = email_client.poll_inbox()

        self.assertEqual([incoming.imap_uid for incoming in emails], ["202"])
        self.assertEqual(emails[0].sender, "shipper@example.com")
        self.assertEqual(fake_imap.uid_fetch_calls, ["202"])

    def test_poll_inbox_keeps_unread_replies_in_candidate_search(self) -> None:
        """Unread replies should still be considered even without invoice keywords."""
        reply_msg = EmailMessage()
        reply_msg["From"] = "shipper@example.com"
        reply_msg["Subject"] = "Re: Clarification"
        reply_msg["Message-ID"] = "<mail-4@example.com>"
        reply_msg["In-Reply-To"] = "<tradesync-outbound@example.com>"
        reply_msg.set_content("Yes, please proceed.")

        fake_imap = _FakeIMAP(
            {"303": reply_msg},
            search_results={
                (
                    "X-GM-RAW",
                    email_client._quote_imap_string(email_client._build_gmail_raw_query()),
                ): [],
                ("UNSEEN", "HEADER", "In-Reply-To", email_client._quote_imap_string("<")): ["303"],
                ("UNSEEN", "HEADER", "References", email_client._quote_imap_string("<")): [],
            },
        )

        with mock.patch("email_client.imaplib.IMAP4_SSL", return_value=fake_imap):
            emails = email_client.poll_inbox()

        self.assertEqual(len(emails), 1)
        self.assertEqual(emails[0].imap_uid, "303")
        self.assertEqual(emails[0].sender, "shipper@example.com")
        self.assertEqual(fake_imap.uid_fetch_calls, ["303"])

    def test_poll_inbox_falls_back_to_recent_unseen_when_targeted_search_is_empty(self) -> None:
        """Recent unread mail should still be checked client-side when Gmail search misses."""
        invoice_msg = EmailMessage()
        invoice_msg["From"] = "shipper@example.com"
        invoice_msg["Subject"] = "FW: docs"
        invoice_msg["Message-ID"] = "<mail-5@example.com>"
        invoice_msg.set_content("Please find the commercial invoice attached.")

        newsletter_msg = EmailMessage()
        newsletter_msg["From"] = "news@example.com"
        newsletter_msg["Subject"] = "Weekend update"
        newsletter_msg["Message-ID"] = "<mail-6@example.com>"
        newsletter_msg.set_content("Nothing trade related here.")

        fake_imap = _FakeIMAP(
            {"101": newsletter_msg, "202": invoice_msg},
            search_results={
                (
                    "X-GM-RAW",
                    email_client._quote_imap_string(email_client._build_gmail_raw_query()),
                ): [],
                ("UNSEEN", "HEADER", "In-Reply-To", email_client._quote_imap_string("<")): [],
                ("UNSEEN", "HEADER", "References", email_client._quote_imap_string("<")): [],
                ("UNSEEN",): ["101", "202"],
            },
        )

        with mock.patch("email_client.imaplib.IMAP4_SSL", return_value=fake_imap):
            emails = email_client.poll_inbox()

        self.assertEqual([incoming.imap_uid for incoming in emails], ["202"])
        self.assertEqual(emails[0].sender, "shipper@example.com")
        self.assertEqual(fake_imap.uid_fetch_calls, ["101", "202"])

    def test_send_reply_refuses_non_replyable_recipient(self) -> None:
        """Known no-reply mailboxes should be rejected before SMTP send."""
        with mock.patch("email_client.smtplib.SMTP") as mocked_smtp:
            outbound = email_client.send_reply(
                to="Claude <no-reply@email.claude.com>",
                subject="Test",
                body="Hello",
            )

        self.assertIsNone(outbound)
        mocked_smtp.assert_not_called()

    def test_format_approval_email_includes_booking_and_hs_summary(self) -> None:
        """Approval confirmations should include booking ref and HS details."""
        body = email_client.format_approval_email(
            booking_reference="TS-20260403-ABC12345",
            dpworld_message="Booking received and queued for terminal processing",
            dpworld_reference="DPW-123456",
            cargo_lines=[
                {
                    "description": "Basmati rice",
                    "hs_code": "100630",
                    "hs_code_matched": "100630",
                    "hs_code_confidence": 0.97,
                }
            ],
        )

        self.assertIn("Booking Reference: TS-20260403-ABC12345", body)
        self.assertIn("DP World Reference: DPW-123456", body)
        self.assertIn("Basmati rice", body)
        self.assertIn("HS (declared): 100630", body)
        self.assertIn("HS (matched): 100630", body)


if __name__ == "__main__":
    unittest.main()
