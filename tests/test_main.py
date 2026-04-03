"""Tests for intake handling in the main polling loop."""

from __future__ import annotations

import unittest
import uuid
from pathlib import Path
from unittest import mock

import main
import thread_store
from models import IncomingEmail


class _DummyUI:
    """Minimal UI stub for intake-flow tests."""

    def __init__(self) -> None:
        self.events: list[tuple[str, str, str]] = []

    def log_event(self, message: str, agent: str = "EXTRACT", level: str = "info") -> None:
        self.events.append((agent, level, message))

    def add_email(self, *_args, **_kwargs) -> None:
        return None

    def update_email_status(self, *_args, **_kwargs) -> None:
        return None

    def show_payload(self, *_args, **_kwargs) -> None:
        return None


class MainIntakeTestCase(unittest.TestCase):
    """Verify missing-PDF intake rules and thread continuity."""

    def setUp(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        self._temp_path = repo_root / "temp" / f"main-test-{uuid.uuid4().hex}"
        self._temp_path.mkdir(parents=True, exist_ok=True)

        self._original_log_dir = thread_store._LOG_DIR
        self._original_db_path = thread_store._DB_PATH
        self._original_legacy_path = thread_store._LEGACY_STORE_PATH

        thread_store._LOG_DIR = self._temp_path
        thread_store._DB_PATH = self._temp_path / "test_threads.db"
        thread_store._LEGACY_STORE_PATH = self._temp_path / "legacy_store.json"
        self.addCleanup(self._restore_paths)

        self.ui = _DummyUI()

    def _restore_paths(self) -> None:
        thread_store._LOG_DIR = self._original_log_dir
        thread_store._DB_PATH = self._original_db_path
        thread_store._LEGACY_STORE_PATH = self._original_legacy_path

    def test_missing_pdf_follow_up_is_threaded_and_persisted(self) -> None:
        """Relevant new emails without a PDF should trigger a threaded follow-up."""
        incoming = IncomingEmail(
            sender="shipper@example.com",
            subject="Need shipment booking",
            body="Please process this invoice today.",
            message_id="<incoming-missing-pdf@local>",
            pdf_paths=[],
        )
        thread_record = thread_store.register_incoming_message(
            sender_email=incoming.sender,
            subject=incoming.subject,
            message_id=incoming.message_id,
            in_reply_to=incoming.in_reply_to,
            body_text=incoming.body,
            effective_text="",
        )

        with mock.patch("main.send_reply", return_value="<missing-pdf-follow-up@local>") as mocked_send:
            handled = main._send_missing_pdf_follow_up(incoming, thread_record, self.ui)

        self.assertTrue(handled)
        mocked_send.assert_called_once()
        self.assertEqual(mocked_send.call_args.kwargs["in_reply_to"], incoming.message_id)
        self.assertIn("attach the commercial invoice as a PDF", mocked_send.call_args.kwargs["body"])

        resolved = thread_store.get_thread_for_message("<missing-pdf-follow-up@local>")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved["thread_id"], thread_record["thread_id"])
        self.assertEqual(resolved["latest_processing_status"], "FOLLOW_UP_SENT")
        self.assertEqual(resolved["follow_up_count"], 1)
        self.assertEqual(resolved["last_follow_up_message_id"], "<missing-pdf-follow-up@local>")
        self.assertEqual(resolved["latest_missing_info_requests"], [main._MISSING_PDF_ISSUE])

    def test_body_only_processing_allows_text_only_requests_and_replies(self) -> None:
        """Text-only emails should process when meaningful body text is present."""
        prior_thread = {"thread_id": "known-thread"}

        self.assertTrue(main._should_request_invoice_pdf(None, False, "   "))
        self.assertFalse(main._should_request_invoice_pdf(None, False, "HS code is 100630"))
        self.assertFalse(main._should_request_invoice_pdf(prior_thread, False, "HS code is 100630"))
        self.assertFalse(main._should_request_invoice_pdf(None, True, ""))

        self.assertTrue(main._can_use_body_only_reply(None, False, "HS code is 100630"))
        self.assertFalse(main._can_use_body_only_reply(prior_thread, True, "HS code is 100630"))
        self.assertFalse(main._can_use_body_only_reply(prior_thread, False, "   "))
        self.assertTrue(main._can_use_body_only_reply(prior_thread, False, "HS code is 100630"))

    def test_run_polling_logs_idle_state_when_no_candidates_exist(self) -> None:
        """Polling should surface the idle waiting state in the UI."""
        with mock.patch("email_client.poll_inbox", return_value=[]):
            with mock.patch("main.time.sleep", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    main._run_polling(self.ui)

        messages = [message for _agent, _level, message in self.ui.events]
        self.assertIn("IMAP polling started - checking every 10s", messages)
        self.assertIn(
            "No unread invoice/reply candidates found - waiting for new mail.",
            messages,
        )


if __name__ == "__main__":
    unittest.main()
