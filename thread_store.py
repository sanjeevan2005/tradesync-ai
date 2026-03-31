"""Persistent message-thread tracking for reply-aware processing."""

from __future__ import annotations

import copy
import json
import logging
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_BASE_DIR = Path(__file__).resolve().parent
_STORE_PATH = _BASE_DIR / "logs" / "thread_store.json"
_LOCK = threading.Lock()


def _utc_now() -> str:
    """Return an ISO 8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


def _empty_store() -> Dict[str, Any]:
    """Return the default store structure."""
    return {"threads": {}, "message_index": {}}


def _normalize_message_id(message_id: Optional[str]) -> str:
    """Normalize Message-ID values so lookups stay consistent."""
    return (message_id or "").strip()


def _merge_references(existing: str, *message_ids: Optional[str]) -> str:
    """Merge message IDs into a de-duplicated References chain."""
    ordered = []
    seen = set()

    for candidate in (existing, *message_ids):
        for part in str(candidate or "").split():
            normalized = _normalize_message_id(part)
            if normalized and normalized not in seen:
                ordered.append(normalized)
                seen.add(normalized)

    return " ".join(ordered)


def _load_store() -> Dict[str, Any]:
    """Load the thread store from disk, falling back safely when missing."""
    _STORE_PATH.parent.mkdir(exist_ok=True)
    if not _STORE_PATH.exists():
        return _empty_store()

    try:
        data = json.loads(_STORE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to read thread store %s: %s", _STORE_PATH, exc)
        return _empty_store()

    threads = data.get("threads", {})
    message_index = data.get("message_index", {})
    if not isinstance(threads, dict) or not isinstance(message_index, dict):
        return _empty_store()

    return {"threads": threads, "message_index": message_index}


def _save_store(store: Dict[str, Any]) -> None:
    """Persist the thread store to disk."""
    _STORE_PATH.parent.mkdir(exist_ok=True)
    _STORE_PATH.write_text(
        json.dumps(store, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _base_thread(thread_id: str, sender_email: str, subject: str) -> Dict[str, Any]:
    """Create a new thread record."""
    now = _utc_now()
    return {
        "thread_id": thread_id,
        "sender_email": sender_email,
        "subject": subject,
        "follow_up_count": 0,
        "latest_processing_status": "NEW",
        "latest_pdf_text": "",
        "latest_body_text": "",
        "latest_extracted_data": {},
        "latest_hs_enriched_data": {},
        "latest_message_id": "",
        "latest_incoming_message_id": "",
        "last_follow_up_message_id": "",
        "last_in_reply_to": "",
        "thread_references": "",
        "latest_missing_info_requests": [],
        "latest_final_payload": {},
        "history": [],
        "created_at": now,
        "updated_at": now,
    }


def _append_history(
    thread: Dict[str, Any],
    event_type: str,
    message_id: str,
    payload: Optional[Dict[str, Any]] = None,
) -> None:
    """Keep a small rolling history for each thread."""
    history = thread.setdefault("history", [])
    history.append(
        {
            "type": event_type,
            "message_id": message_id,
            "timestamp": _utc_now(),
            "payload": payload or {},
        }
    )
    if len(history) > 20:
        del history[:-20]


def get_thread_for_message(message_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Resolve a Message-ID to the stored thread record."""
    normalized = _normalize_message_id(message_id)
    if not normalized:
        return None

    with _LOCK:
        store = _load_store()
        thread_id = store["message_index"].get(normalized)
        if not thread_id:
            return None

        thread = store["threads"].get(thread_id)
        if not isinstance(thread, dict):
            return None

        return copy.deepcopy(thread)


def register_incoming_message(
    sender_email: str,
    subject: str,
    message_id: str,
    in_reply_to: Optional[str],
    body_text: str,
    effective_text: str,
) -> Dict[str, Any]:
    """Create or update a thread record for an incoming message."""
    normalized_message_id = _normalize_message_id(message_id)
    normalized_reply_to = _normalize_message_id(in_reply_to)

    with _LOCK:
        store = _load_store()
        thread_id = ""

        if normalized_reply_to:
            thread_id = store["message_index"].get(normalized_reply_to, "")
        if not thread_id and normalized_message_id:
            thread_id = store["message_index"].get(normalized_message_id, "")

        if thread_id:
            thread = store["threads"].get(thread_id) or _base_thread(
                thread_id,
                sender_email,
                subject,
            )
        else:
            thread_id = str(uuid.uuid4())
            thread = _base_thread(thread_id, sender_email, subject)

        thread["sender_email"] = sender_email or thread.get("sender_email", "")
        thread["subject"] = subject or thread.get("subject", "")
        thread["latest_body_text"] = body_text or ""
        thread["latest_pdf_text"] = effective_text or thread.get("latest_pdf_text", "")
        thread["last_in_reply_to"] = normalized_reply_to
        thread["thread_references"] = _merge_references(
            thread.get("thread_references", ""),
            normalized_reply_to,
            normalized_message_id,
        )
        thread["updated_at"] = _utc_now()

        if normalized_message_id:
            thread["latest_message_id"] = normalized_message_id
            thread["latest_incoming_message_id"] = normalized_message_id
            store["message_index"][normalized_message_id] = thread_id

        _append_history(
            thread,
            "incoming",
            normalized_message_id,
            {
                "in_reply_to": normalized_reply_to,
                "body_preview": (body_text or "").strip()[:160],
            },
        )

        store["threads"][thread_id] = thread
        _save_store(store)
        return copy.deepcopy(thread)


def update_thread_after_pipeline(
    thread_id: str,
    result: Dict[str, Any],
    effective_text: str,
) -> Optional[Dict[str, Any]]:
    """Persist the latest pipeline outcome for a thread."""
    if not thread_id:
        return None

    with _LOCK:
        store = _load_store()
        thread = store["threads"].get(thread_id)
        if not isinstance(thread, dict):
            return None

        processing_status = result.get(
            "processing_status",
            thread.get("latest_processing_status"),
        )
        follow_up_count = result.get(
            "follow_up_count",
            thread.get("follow_up_count", 0),
        )
        outbound_message_id = _normalize_message_id(result.get("thread_reference_id"))

        thread["latest_pdf_text"] = effective_text or thread.get("latest_pdf_text", "")
        thread["follow_up_count"] = int(follow_up_count or 0)
        thread["latest_processing_status"] = processing_status
        thread["latest_extracted_data"] = result.get("extracted_data", {}) or {}
        thread["latest_hs_enriched_data"] = result.get("hs_enriched_data", {}) or {}
        thread["latest_missing_info_requests"] = list(
            result.get("missing_info_requests", [])
        )
        thread["latest_final_payload"] = result.get("final_payload", {}) or {}
        thread["thread_references"] = _merge_references(
            thread.get("thread_references", ""),
            result.get("thread_references"),
            outbound_message_id,
        )
        thread["updated_at"] = _utc_now()

        if outbound_message_id:
            thread["last_follow_up_message_id"] = outbound_message_id
            thread["latest_message_id"] = outbound_message_id
            store["message_index"][outbound_message_id] = thread_id

        _append_history(
            thread,
            "pipeline_result",
            outbound_message_id or thread.get("latest_incoming_message_id", ""),
            {
                "processing_status": processing_status,
                "follow_up_count": thread["follow_up_count"],
                "issue_count": len(thread["latest_missing_info_requests"]),
                "has_final_payload": bool(thread["latest_final_payload"]),
            },
        )

        store["threads"][thread_id] = thread
        _save_store(store)
        return copy.deepcopy(thread)
