"""Tests for the SQLite-backed thread persistence layer."""

from __future__ import annotations

import json
import sqlite3
import unittest
import uuid
from pathlib import Path

import thread_store


class ThreadStoreTestCase(unittest.TestCase):
    """Isolate thread-store tests in a temporary SQLite database."""

    def setUp(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        self._temp_path = repo_root / "temp" / f"thread-store-test-{uuid.uuid4().hex}"
        self._temp_path.mkdir(parents=True, exist_ok=True)

        self._original_log_dir = thread_store._LOG_DIR
        self._original_db_path = thread_store._DB_PATH
        self._original_legacy_path = thread_store._LEGACY_STORE_PATH

        thread_store._LOG_DIR = self._temp_path
        thread_store._DB_PATH = self._temp_path / "test_threads.db"
        thread_store._LEGACY_STORE_PATH = self._temp_path / "legacy_store.json"
        self.addCleanup(self._restore_paths)

    def _restore_paths(self) -> None:
        thread_store._LOG_DIR = self._original_log_dir
        thread_store._DB_PATH = self._original_db_path
        thread_store._LEGACY_STORE_PATH = self._original_legacy_path

    def test_legacy_json_migrates_to_sqlite_on_lookup(self) -> None:
        """A legacy JSON store should import into SQLite on first access."""
        legacy_payload = {
            "threads": {
                "legacy-thread": {
                    "thread_id": "legacy-thread",
                    "sender_email": "legacy@example.com",
                    "subject": "Legacy Subject",
                    "follow_up_count": 1,
                    "latest_processing_status": "FOLLOW_UP_SENT",
                    "latest_pdf_text": "legacy invoice text",
                    "latest_body_text": "",
                    "latest_extracted_data": {"line_items": [{"description": "Legacy cargo"}]},
                    "latest_hs_enriched_data": {"line_items": [{"hs_code_matched": "100630"}]},
                    "latest_message_id": "<legacy-follow-up@local>",
                    "latest_incoming_message_id": "<legacy-incoming@local>",
                    "last_follow_up_message_id": "<legacy-follow-up@local>",
                    "last_in_reply_to": "",
                    "thread_references": "<legacy-incoming@local> <legacy-follow-up@local>",
                    "latest_missing_info_requests": ["Need HS code"],
                    "latest_final_payload": {},
                    "history": [
                        {
                            "type": "incoming",
                            "message_id": "<legacy-incoming@local>",
                            "timestamp": "2026-04-01T00:00:00+00:00",
                            "payload": {"body_preview": ""},
                        },
                        {
                            "type": "pipeline_result",
                            "message_id": "<legacy-follow-up@local>",
                            "timestamp": "2026-04-01T00:01:00+00:00",
                            "payload": {"processing_status": "FOLLOW_UP_SENT"},
                        },
                    ],
                    "created_at": "2026-04-01T00:00:00+00:00",
                    "updated_at": "2026-04-01T00:01:00+00:00",
                }
            },
            "message_index": {
                "<legacy-incoming@local>": "legacy-thread",
                "<legacy-follow-up@local>": "legacy-thread",
            },
        }
        thread_store._LEGACY_STORE_PATH.write_text(
            json.dumps(legacy_payload),
            encoding="utf-8",
        )

        thread = thread_store.get_thread_for_message("<legacy-follow-up@local>")

        self.assertIsNotNone(thread)
        self.assertEqual(thread["thread_id"], "legacy-thread")
        self.assertEqual(thread["follow_up_count"], 1)
        self.assertEqual(thread["latest_processing_status"], "FOLLOW_UP_SENT")
        self.assertEqual(len(thread["history"]), 2)
        self.assertTrue(thread_store._DB_PATH.exists())

        connection = sqlite3.connect(thread_store._DB_PATH)
        try:
            thread_count = connection.execute("SELECT COUNT(*) FROM threads").fetchone()[0]
            message_count = connection.execute("SELECT COUNT(*) FROM message_index").fetchone()[0]
            event_count = connection.execute("SELECT COUNT(*) FROM thread_events").fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(thread_count, 1)
        self.assertEqual(message_count, 2)
        self.assertEqual(event_count, 2)

    def test_register_and_update_roundtrip_keeps_audit_history(self) -> None:
        """Incoming and outbound message ids should resolve to the same thread."""
        thread = thread_store.register_incoming_message(
            sender_email="roundtrip@example.com",
            subject="Roundtrip test",
            message_id="<incoming@local>",
            in_reply_to=None,
            body_text="",
            effective_text="invoice body",
        )

        result = {
            "processing_status": "FOLLOW_UP_SENT",
            "follow_up_count": 1,
            "extracted_data": {"line_items": [{"description": "Basmati rice"}]},
            "hs_enriched_data": {"line_items": [{"hs_code_matched": "100630"}]},
            "missing_info_requests": ["Please provide the HS code."],
            "final_payload": {},
            "thread_reference_id": "<follow-up@local>",
            "thread_references": "<incoming@local> <follow-up@local>",
        }

        saved = thread_store.update_thread_after_pipeline(
            thread_id=thread["thread_id"],
            result=result,
            effective_text="invoice body",
        )
        resolved = thread_store.get_thread_for_message("<follow-up@local>")

        self.assertIsNotNone(saved)
        self.assertIsNotNone(resolved)
        self.assertEqual(saved["thread_id"], thread["thread_id"])
        self.assertEqual(resolved["thread_id"], thread["thread_id"])
        self.assertEqual(resolved["follow_up_count"], 1)
        self.assertEqual(resolved["last_follow_up_message_id"], "<follow-up@local>")
        self.assertEqual(resolved["latest_processing_status"], "FOLLOW_UP_SENT")
        self.assertEqual(len(resolved["history"]), 2)

    def test_completed_result_persists_approval_metadata(self) -> None:
        """Completed outcomes should retain approval message and DP World reference."""
        thread = thread_store.register_incoming_message(
            sender_email="approved@example.com",
            subject="Approved shipment",
            message_id="<approved-incoming@local>",
            in_reply_to=None,
            body_text="",
            effective_text="invoice body",
        )

        result = {
            "processing_status": "COMPLETED",
            "final_payload": {"booking_reference": "TS-20260403-AAA111BB"},
            "thread_reference_id": "<approved-outbound@local>",
            "thread_references": "<approved-incoming@local> <approved-outbound@local>",
            "approval_confirmation_message_id": "<approved-outbound@local>",
            "approval_confirmation_sent_at": "2026-04-03T12:30:00+00:00",
            "approval_dpworld_reference": "DPW-987654",
        }

        saved = thread_store.update_thread_after_pipeline(
            thread_id=thread["thread_id"],
            result=result,
            effective_text="invoice body",
        )
        resolved = thread_store.get_thread_for_message("<approved-outbound@local>")

        self.assertIsNotNone(saved)
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved["latest_processing_status"], "COMPLETED")
        self.assertEqual(resolved["last_approval_message_id"], "<approved-outbound@local>")
        self.assertEqual(resolved["last_dpworld_reference"], "DPW-987654")
        self.assertEqual(resolved["last_approved_at"], "2026-04-03T12:30:00+00:00")
        self.assertEqual(resolved["latest_final_payload"], {"booking_reference": "TS-20260403-AAA111BB"})


if __name__ == "__main__":
    unittest.main()
