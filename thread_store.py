"""Persistent message-thread tracking for reply-aware processing."""

from __future__ import annotations

import copy
import json
import logging
import threading
import uuid
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

# Postgres replacements
import psycopg2
from psycopg2.pool import SimpleConnectionPool
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

_BASE_DIR = Path(__file__).resolve().parent
_LOG_DIR = _BASE_DIR / "logs"
_DB_PATH = _LOG_DIR / "tradesync_threads.db"
_LEGACY_STORE_PATH = _LOG_DIR / "thread_store.json"
_LOCK = threading.Lock()
_MAX_HISTORY_ITEMS = 20


def _utc_now() -> str:
    """Return an ISO 8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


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


def _encode_json(value: Any) -> str:
    """Serialize Python values for SQLite storage."""
    return json.dumps(value, sort_keys=True)


def _decode_json(value: Optional[str], default: Any) -> Any:
    """Deserialize SQLite JSON text with a safe default."""
    if not value:
        return copy.deepcopy(default)

    try:
        return json.loads(value)
    except Exception:
        logger.warning("Failed to decode JSON value from thread store.")
        return copy.deepcopy(default)


def _base_thread(thread_id: str, sender_email: str, subject: str) -> Dict[str, Any]:
    """Create a new thread record."""
    now = _utc_now()
    return {
        "thread_id": thread_id,
        "sender_email": sender_email,
        "subject": subject,
        "invoice_id": "",
        "source_filename": "",
        "shipment_type": "Import",
        "follow_up_count": 0,
        "latest_processing_status": "NEW",
        "latest_pdf_text": "",
        "latest_body_text": "",
        "latest_extracted_data": {},
        "latest_hs_enriched_data": {},
        "latest_message_id": "",
        "latest_incoming_message_id": "",
        "last_follow_up_message_id": "",
        "last_approval_message_id": "",
        "last_dpworld_reference": "",
        "last_approved_at": "",
        "last_in_reply_to": "",
        "thread_references": "",
        "latest_missing_info_requests": [],
        "latest_final_payload": {},
        "history": [],
        "created_at": now,
        "updated_at": now,
    }


_pool = None

def _get_pool():
    global _pool
    if _pool is None:
        url = os.environ.get("DATABASE_URL")
        _pool = SimpleConnectionPool(1, 5, url)
    return _pool

class DBCursorWrapper:
    def __init__(self, cursor):
        self.cursor = cursor
    def fetchone(self):
        return self.cursor.fetchone()
    def fetchall(self):
        return self.cursor.fetchall()
    def __iter__(self):
        return iter(self.cursor)

class DBConnectionWrapper:
    def __init__(self, pool):
        self.pool = pool
        self.conn = pool.getconn()
    
    def execute(self, query, params=()):
        cursor = self.conn.cursor(cursor_factory=RealDictCursor)
        # convert sqlite ? placeholders to postgres %s
        query = query.replace('?', '%s')
        cursor.execute(query, params)
        self.conn.commit()
        return DBCursorWrapper(cursor)
    
    def executescript(self, script):
        with self.conn.cursor() as cursor:
            cursor.execute(script)
        self.conn.commit()

    def close(self):
        pass # Handle in __exit__

    def __enter__(self):
        return self
        
    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.conn.rollback()
        else:
            self.conn.commit()
        self.pool.putconn(self.conn)

_schema_initialized = False

def _connect() -> DBConnectionWrapper:
    """Open the PostgreSQL wrapper and ensure the schema exists."""
    global _schema_initialized
    wrapper = DBConnectionWrapper(_get_pool())
    if not _schema_initialized:
        _initialize_schema(wrapper)
        _migrate_legacy_json_if_needed(wrapper)
        _schema_initialized = True
    return wrapper


def _initialize_schema(connection) -> None:
    """Create the PostgreSQL schema used for thread persistence."""
    statements = [
        """CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS threads (
            thread_id TEXT PRIMARY KEY,
            owner_user_id UUID,
            sender_email TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL DEFAULT '',
            follow_up_count INTEGER NOT NULL DEFAULT 0,
            latest_processing_status TEXT NOT NULL DEFAULT 'NEW',
            latest_pdf_text TEXT NOT NULL DEFAULT '',
            latest_body_text TEXT NOT NULL DEFAULT '',
            latest_extracted_data TEXT NOT NULL DEFAULT '{}',
            latest_hs_enriched_data TEXT NOT NULL DEFAULT '{}',
            latest_message_id TEXT NOT NULL DEFAULT '',
            latest_incoming_message_id TEXT NOT NULL DEFAULT '',
            last_follow_up_message_id TEXT NOT NULL DEFAULT '',
            last_approval_message_id TEXT NOT NULL DEFAULT '',
            last_dpworld_reference TEXT NOT NULL DEFAULT '',
            last_approved_at TEXT NOT NULL DEFAULT '',
            last_in_reply_to TEXT NOT NULL DEFAULT '',
            thread_references TEXT NOT NULL DEFAULT '',
            latest_missing_info_requests TEXT NOT NULL DEFAULT '[]',
            latest_final_payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS message_index (
            message_id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
            direction TEXT NOT NULL DEFAULT 'incoming',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_message_index_thread_id ON message_index(thread_id)",
        """CREATE TABLE IF NOT EXISTS thread_events (
            event_id SERIAL PRIMARY KEY,
            thread_id TEXT NOT NULL REFERENCES threads(thread_id) ON DELETE CASCADE,
            event_type TEXT NOT NULL,
            message_id TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_thread_events_thread_id_event_id ON thread_events(thread_id, event_id DESC)",
    ]
    for stmt in statements:
        connection.execute(stmt)

    # Backfill columns for existing databases created before approval metadata.
    _ensure_threads_column(
        connection,
        "last_approval_message_id",
        "TEXT NOT NULL DEFAULT ''",
    )
    _ensure_threads_column(
        connection,
        "last_dpworld_reference",
        "TEXT NOT NULL DEFAULT ''",
    )
    _ensure_threads_column(
        connection,
        "last_approved_at",
        "TEXT NOT NULL DEFAULT ''",
    )
    _ensure_threads_column(
        connection,
        "invoice_id",
        "TEXT NOT NULL DEFAULT ''",
    )
    _ensure_threads_column(
        connection,
        "source_filename",
        "TEXT NOT NULL DEFAULT ''",
    )
    _ensure_threads_column(
        connection,
        "shipment_type",
        "TEXT NOT NULL DEFAULT 'Import'",
    )


def _ensure_threads_column(
    connection: sqlite3.Connection,
    column_name: str,
    column_definition: str,
) -> None:
    """Add missing columns to the threads table for forward-compatible migrations."""
    columns = {
        row["column_name"]
        for row in connection.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'threads'").fetchall()
    }
    if column_name in columns:
        return
    connection.execute(
        "ALTER TABLE threads ADD COLUMN %s %s" % (column_name, column_definition)
    )


def _get_meta(connection: sqlite3.Connection, key: str) -> str:
    """Read a metadata value from the store."""
    row = connection.execute(
        "SELECT value FROM app_meta WHERE key = ?",
        (key,),
    ).fetchone()
    return str(row["value"]) if row else ""


def _set_meta(connection: sqlite3.Connection, key: str, value: str) -> None:
    """Write a metadata value to the store."""
    connection.execute(
        """
        INSERT INTO app_meta(key, value)
        VALUES(?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


def _migrate_legacy_json_if_needed(connection: sqlite3.Connection) -> None:
    """Import the legacy JSON store into SQLite on first use."""
    if _get_meta(connection, "legacy_json_migrated_at"):
        return

    if not _LEGACY_STORE_PATH.exists():
        _set_meta(connection, "legacy_json_migrated_at", _utc_now())
        return

    existing_rows = connection.execute(
        "SELECT COUNT(*) AS count FROM threads"
    ).fetchone()
    if existing_rows and int(existing_rows["count"]) > 0:
        _set_meta(connection, "legacy_json_migrated_at", _utc_now())
        return

    try:
        payload = json.loads(_LEGACY_STORE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to migrate legacy thread store %s: %s", _LEGACY_STORE_PATH, exc)
        _set_meta(connection, "legacy_json_migrated_at", _utc_now())
        return

    threads = payload.get("threads", {})
    message_index = payload.get("message_index", {})
    if not isinstance(threads, dict) or not isinstance(message_index, dict):
        _set_meta(connection, "legacy_json_migrated_at", _utc_now())
        return

    for raw_thread_id, raw_thread in threads.items():
        if not isinstance(raw_thread, dict):
            continue

        thread_id = str(raw_thread_id)
        thread = _base_thread(
            thread_id,
            str(raw_thread.get("sender_email", "")),
            str(raw_thread.get("subject", "")),
        )
        thread.update(raw_thread)
        _write_thread(connection, thread)

        for event in raw_thread.get("history", []) or []:
            if not isinstance(event, dict):
                continue
            connection.execute(
                """
                INSERT INTO thread_events(
                    thread_id,
                    event_type,
                    message_id,
                    payload_json,
                    created_at
                )
                VALUES(?, ?, ?, ?, ?)
                """,
                (
                    thread_id,
                    str(event.get("type", "")),
                    _normalize_message_id(event.get("message_id")),
                    _encode_json(event.get("payload", {}) or {}),
                    str(event.get("timestamp", _utc_now())),
                ),
            )

    for raw_message_id, raw_thread_id in message_index.items():
        normalized_message_id = _normalize_message_id(raw_message_id)
        if not normalized_message_id:
            continue
        connection.execute(
            """
            INSERT INTO message_index(message_id, thread_id, direction, created_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(message_id) DO UPDATE SET
                thread_id = excluded.thread_id,
                direction = excluded.direction
            """,
            (
                normalized_message_id,
                str(raw_thread_id),
                "legacy",
                _utc_now(),
            ),
        )

    _set_meta(connection, "legacy_json_migrated_at", _utc_now())
    logger.info("Migrated legacy JSON thread store into %s", _DB_PATH)


def _write_thread(connection: sqlite3.Connection, thread: Dict[str, Any]) -> None:
    """Insert or update a thread snapshot."""
    connection.execute(
        """
        INSERT INTO threads(
            thread_id,
            owner_user_id,
            sender_email,
            subject,
            invoice_id,
            source_filename,
            shipment_type,
            follow_up_count,
            latest_processing_status,
            latest_pdf_text,
            latest_body_text,
            latest_extracted_data,
            latest_hs_enriched_data,
            latest_message_id,
            latest_incoming_message_id,
            last_follow_up_message_id,
            last_approval_message_id,
            last_dpworld_reference,
            last_approved_at,
            last_in_reply_to,
            thread_references,
            latest_missing_info_requests,
            latest_final_payload,
            created_at,
            updated_at
        )
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(thread_id) DO UPDATE SET
            owner_user_id = excluded.owner_user_id,
            sender_email = excluded.sender_email,
            subject = excluded.subject,
            invoice_id = excluded.invoice_id,
            source_filename = excluded.source_filename,
            shipment_type = excluded.shipment_type,
            follow_up_count = excluded.follow_up_count,
            latest_processing_status = excluded.latest_processing_status,
            latest_pdf_text = excluded.latest_pdf_text,
            latest_body_text = excluded.latest_body_text,
            latest_extracted_data = excluded.latest_extracted_data,
            latest_hs_enriched_data = excluded.latest_hs_enriched_data,
            latest_message_id = excluded.latest_message_id,
            latest_incoming_message_id = excluded.latest_incoming_message_id,
            last_follow_up_message_id = excluded.last_follow_up_message_id,
            last_approval_message_id = excluded.last_approval_message_id,
            last_dpworld_reference = excluded.last_dpworld_reference,
            last_approved_at = excluded.last_approved_at,
            last_in_reply_to = excluded.last_in_reply_to,
            thread_references = excluded.thread_references,
            latest_missing_info_requests = excluded.latest_missing_info_requests,
            latest_final_payload = excluded.latest_final_payload,
            updated_at = excluded.updated_at
        """,
        (
            thread["thread_id"],
            thread.get("owner_user_id"),
            thread.get("sender_email", ""),
            thread.get("subject", ""),
            thread.get("invoice_id", ""),
            thread.get("source_filename", ""),
            thread.get("shipment_type", "Import"),
            int(thread.get("follow_up_count", 0) or 0),
            thread.get("latest_processing_status", "NEW"),
            thread.get("latest_pdf_text", ""),
            thread.get("latest_body_text", ""),
            _encode_json(thread.get("latest_extracted_data", {}) or {}),
            _encode_json(thread.get("latest_hs_enriched_data", {}) or {}),
            thread.get("latest_message_id", ""),
            thread.get("latest_incoming_message_id", ""),
            thread.get("last_follow_up_message_id", ""),
            thread.get("last_approval_message_id", ""),
            thread.get("last_dpworld_reference", ""),
            thread.get("last_approved_at", ""),
            thread.get("last_in_reply_to", ""),
            thread.get("thread_references", ""),
            _encode_json(thread.get("latest_missing_info_requests", []) or []),
            _encode_json(thread.get("latest_final_payload", {}) or {}),
            thread.get("created_at", _utc_now()),
            thread.get("updated_at", _utc_now()),
        ),
    )


def _store_message_mapping(
    connection: sqlite3.Connection,
    message_id: str,
    thread_id: str,
    direction: str,
) -> None:
    """Upsert a Message-ID to thread mapping."""
    normalized_message_id = _normalize_message_id(message_id)
    if not normalized_message_id:
        return

    connection.execute(
        """
        INSERT INTO message_index(message_id, thread_id, direction, created_at)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(message_id) DO UPDATE SET
            thread_id = excluded.thread_id,
            direction = excluded.direction
        """,
        (
            normalized_message_id,
            thread_id,
            direction,
            _utc_now(),
        ),
    )


def _append_history(
    connection: sqlite3.Connection,
    thread_id: str,
    event_type: str,
    message_id: str,
    payload: Optional[Dict[str, Any]] = None,
) -> None:
    """Append an immutable audit event to the thread history."""
    connection.execute(
        """
        INSERT INTO thread_events(thread_id, event_type, message_id, payload_json, created_at)
        VALUES(?, ?, ?, ?, ?)
        """,
        (
            thread_id,
            event_type,
            _normalize_message_id(message_id),
            _encode_json(payload or {}),
            _utc_now(),
        ),
    )


def _find_thread_id_for_message(
    connection: sqlite3.Connection,
    message_id: Optional[str],
) -> str:
    """Resolve a message id to a thread id."""
    normalized_message_id = _normalize_message_id(message_id)
    if not normalized_message_id:
        return ""

    row = connection.execute(
        "SELECT thread_id FROM message_index WHERE message_id = ?",
        (normalized_message_id,),
    ).fetchone()
    return str(row["thread_id"]) if row else ""


def _load_thread(
    connection: sqlite3.Connection,
    thread_id: str,
) -> Optional[Dict[str, Any]]:
    """Load a thread snapshot plus recent audit history."""
    row = connection.execute(
        "SELECT * FROM threads WHERE thread_id = ?",
        (thread_id,),
    ).fetchone()
    if not row:
        return None

    history_rows = connection.execute(
        """
        SELECT event_type, message_id, payload_json, created_at
        FROM thread_events
        WHERE thread_id = ?
        ORDER BY event_id DESC
        LIMIT ?
        """,
        (thread_id, _MAX_HISTORY_ITEMS),
    ).fetchall()

    history = []
    for item in reversed(history_rows):
        history.append(
            {
                "type": item["event_type"],
                "message_id": item["message_id"],
                "timestamp": item["created_at"],
                "payload": _decode_json(item["payload_json"], {}),
            }
        )

    return {
        "thread_id": row["thread_id"],
        "sender_email": row["sender_email"],
        "subject": row["subject"],
        "invoice_id": row["invoice_id"] if "invoice_id" in row.keys() else "",
        "source_filename": row["source_filename"] if "source_filename" in row.keys() else "",
        "shipment_type": row["shipment_type"] if "shipment_type" in row.keys() else "Import",
        "follow_up_count": int(row["follow_up_count"]),
        "latest_processing_status": row["latest_processing_status"],
        "latest_pdf_text": row["latest_pdf_text"],
        "latest_body_text": row["latest_body_text"],
        "latest_extracted_data": _decode_json(row["latest_extracted_data"], {}),
        "latest_hs_enriched_data": _decode_json(row["latest_hs_enriched_data"], {}),
        "latest_message_id": row["latest_message_id"],
        "latest_incoming_message_id": row["latest_incoming_message_id"],
        "last_follow_up_message_id": row["last_follow_up_message_id"],
        "last_approval_message_id": row["last_approval_message_id"],
        "last_dpworld_reference": row["last_dpworld_reference"],
        "last_approved_at": row["last_approved_at"],
        "last_in_reply_to": row["last_in_reply_to"],
        "thread_references": row["thread_references"],
        "latest_missing_info_requests": _decode_json(
            row["latest_missing_info_requests"],
            [],
        ),
        "latest_final_payload": _decode_json(row["latest_final_payload"], {}),
        "history": history,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_thread_for_message(message_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Resolve a Message-ID to the stored thread record."""
    normalized_message_id = _normalize_message_id(message_id)
    if not normalized_message_id:
        return None

    with _LOCK:
        with _connect() as connection:
            thread_id = _find_thread_id_for_message(connection, normalized_message_id)
            if not thread_id:
                return None
            return _load_thread(connection, thread_id)


def register_incoming_message(
    sender_email: str,
    subject: str,
    message_id: str,
    in_reply_to: Optional[str],
    body_text: str,
    effective_text: str,
    invoice_id: str = "",
    source_filename: str = "",
) -> Dict[str, Any]:
    """Create or update a thread record for an incoming message."""
    normalized_message_id = _normalize_message_id(message_id)
    normalized_reply_to = _normalize_message_id(in_reply_to)

    with _LOCK:
        with _connect() as connection:
            thread_id = _find_thread_id_for_message(connection, normalized_reply_to)
            if not thread_id and normalized_message_id:
                thread_id = _find_thread_id_for_message(connection, normalized_message_id)

            if thread_id:
                thread = _load_thread(connection, thread_id) or _base_thread(
                    thread_id,
                    sender_email,
                    subject,
                )
            else:
                thread_id = str(uuid.uuid4())
                thread = _base_thread(thread_id, sender_email, subject)

            import auth
            user_rec = auth.get_user_by_email(sender_email)
            if user_rec:
                thread["owner_user_id"] = str(user_rec["user_id"])

            thread["sender_email"] = sender_email or thread.get("sender_email", "")
            thread["subject"] = subject or thread.get("subject", "")
            thread["latest_body_text"] = body_text or ""
            thread["latest_pdf_text"] = effective_text or thread.get("latest_pdf_text", "")
            thread["last_in_reply_to"] = normalized_reply_to
            if invoice_id:
                thread["invoice_id"] = invoice_id
            if source_filename:
                thread["source_filename"] = source_filename
            thread["thread_references"] = _merge_references(
                thread.get("thread_references", ""),
                normalized_reply_to,
                normalized_message_id,
            )
            thread["updated_at"] = _utc_now()

            if normalized_message_id:
                thread["latest_message_id"] = normalized_message_id
                thread["latest_incoming_message_id"] = normalized_message_id

            _write_thread(connection, thread)

            if normalized_message_id:
                _store_message_mapping(
                    connection,
                    normalized_message_id,
                    thread_id,
                    direction="incoming",
                )

            _append_history(
                connection,
                thread_id,
                "incoming",
                normalized_message_id,
                {
                    "in_reply_to": normalized_reply_to,
                    "body_preview": (body_text or "").strip()[:160],
                },
            )
            return _load_thread(connection, thread_id) or copy.deepcopy(thread)


def update_thread_after_pipeline(
    thread_id: str,
    result: Dict[str, Any],
    effective_text: str,
) -> Optional[Dict[str, Any]]:
    """Persist the latest pipeline outcome for a thread."""
    if not thread_id:
        return None

    with _LOCK:
        with _connect() as connection:
            thread = _load_thread(connection, thread_id)
            if not thread:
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
            approval_message_id = _normalize_message_id(
                result.get("approval_confirmation_message_id")
            )
            approval_dpworld_reference = str(
                result.get("approval_dpworld_reference")
                or thread.get("last_dpworld_reference", "")
                or ""
            )
            approval_sent_at = str(
                result.get("approval_confirmation_sent_at")
                or thread.get("last_approved_at", "")
                or ""
            )

            thread["latest_pdf_text"] = effective_text or thread.get("latest_pdf_text", "")
            thread["follow_up_count"] = int(follow_up_count or 0)
            thread["latest_processing_status"] = processing_status
            thread["latest_extracted_data"] = result.get(
                "extracted_data",
                thread.get("latest_extracted_data", {}),
            ) or {}
            thread["latest_hs_enriched_data"] = result.get(
                "hs_enriched_data",
                thread.get("latest_hs_enriched_data", {}),
            ) or {}
            thread["latest_missing_info_requests"] = list(
                result.get(
                    "missing_info_requests",
                    thread.get("latest_missing_info_requests", []),
                )
            )
            thread["latest_final_payload"] = result.get(
                "final_payload",
                thread.get("latest_final_payload", {}),
            ) or {}
            thread["thread_references"] = _merge_references(
                thread.get("thread_references", ""),
                result.get("thread_references"),
                outbound_message_id,
                approval_message_id,
            )
            thread["updated_at"] = _utc_now()

            if approval_dpworld_reference:
                thread["last_dpworld_reference"] = approval_dpworld_reference
            if approval_sent_at:
                thread["last_approved_at"] = approval_sent_at

            if processing_status == "FOLLOW_UP_SENT" and outbound_message_id:
                thread["last_follow_up_message_id"] = outbound_message_id

            approval_outbound_message_id = approval_message_id or (
                outbound_message_id if processing_status == "COMPLETED" else ""
            )
            if approval_outbound_message_id:
                thread["last_approval_message_id"] = approval_outbound_message_id
                thread["latest_message_id"] = approval_outbound_message_id
                _store_message_mapping(
                    connection,
                    approval_outbound_message_id,
                    thread_id,
                    direction="outbound_approval",
                )
                _append_history(
                    connection,
                    thread_id,
                    "approval_email_sent",
                    approval_outbound_message_id,
                    {
                        "dpworld_reference": thread.get("last_dpworld_reference", ""),
                        "approved_at": thread.get("last_approved_at", ""),
                    },
                )

            if processing_status != "COMPLETED" and outbound_message_id:
                thread["latest_message_id"] = outbound_message_id
                _store_message_mapping(
                    connection,
                    outbound_message_id,
                    thread_id,
                    direction="outbound",
                )

            _write_thread(connection, thread)
            _append_history(
                connection,
                thread_id,
                "pipeline_result",
                outbound_message_id or thread.get("latest_incoming_message_id", ""),
                {
                    "processing_status": processing_status,
                    "follow_up_count": thread["follow_up_count"],
                    "issue_count": len(thread["latest_missing_info_requests"]),
                    "has_final_payload": bool(thread["latest_final_payload"]),
                    "approval_message_id": thread.get("last_approval_message_id", ""),
                    "dpworld_reference": thread.get("last_dpworld_reference", ""),
                },
            )
            return _load_thread(connection, thread_id)


def get_thread_by_id(thread_id: str) -> Optional[Dict[str, Any]]:
    """Load a thread snapshot by its thread_id."""
    if not thread_id:
        return None

    with _LOCK:
        with _connect() as connection:
            return _load_thread(connection, thread_id)

def get_threads_by_ids(
    thread_ids: list[str],
    include_history: bool = True,
    include_text: bool = True,
) -> list[Dict[str, Any]]:
    """Load multiple thread snapshots efficiently."""
    if not thread_ids:
        return []

    from collections import defaultdict

    with _LOCK:
        with _connect() as connection:
            placeholders = ",".join(["?"] * len(thread_ids))

            # 1. Fetch threads
            if include_text:
                thread_query = f"SELECT * FROM threads WHERE thread_id IN ({placeholders})"
            else:
                thread_query = f"""
                    SELECT
                        thread_id,
                        sender_email,
                        subject,
                        owner_user_id,
                        invoice_id,
                        source_filename,
                        shipment_type,
                        follow_up_count,
                        latest_processing_status,
                        latest_extracted_data,
                        latest_hs_enriched_data,
                        latest_message_id,
                        latest_incoming_message_id,
                        last_follow_up_message_id,
                        last_approval_message_id,
                        last_dpworld_reference,
                        last_approved_at,
                        last_in_reply_to,
                        thread_references,
                        latest_missing_info_requests,
                        latest_final_payload,
                        created_at,
                        updated_at
                    FROM threads
                    WHERE thread_id IN ({placeholders})
                """

            rows = connection.execute(thread_query, tuple(thread_ids)).fetchall()
            history_by_thread = defaultdict(list)

            if include_history:
                # Load only the latest N events per thread to avoid large event scans.
                history_rows = connection.execute(
                    f"""
                    SELECT thread_id, event_type, message_id, payload_json, created_at
                    FROM (
                        SELECT
                            thread_id,
                            event_type,
                            message_id,
                            payload_json,
                            created_at,
                            ROW_NUMBER() OVER (PARTITION BY thread_id ORDER BY event_id DESC) AS row_num
                        FROM thread_events
                        WHERE thread_id IN ({placeholders})
                    ) ranked_events
                    WHERE row_num <= ?
                    ORDER BY thread_id ASC, row_num DESC
                    """,
                    tuple(thread_ids) + (_MAX_HISTORY_ITEMS,),
                ).fetchall()

                for item in history_rows:
                    history_by_thread[item["thread_id"]].append({
                        "type": item["event_type"],
                        "message_id": item["message_id"],
                        "timestamp": item["created_at"],
                        "payload": _decode_json(item["payload_json"], {}),
                    })

            results = []
            for row in rows:
                tid = row["thread_id"]
                history_list = history_by_thread[tid] if include_history else []
                results.append({
                    "thread_id": row["thread_id"],
                    "sender_email": row["sender_email"],
                    "subject": row["subject"],
                    "invoice_id": row["invoice_id"] if "invoice_id" in row.keys() else "",
                    "source_filename": row["source_filename"] if "source_filename" in row.keys() else "",
                    "shipment_type": row["shipment_type"] if "shipment_type" in row.keys() else "Import",
                    "follow_up_count": int(row["follow_up_count"]),
                    "latest_processing_status": row["latest_processing_status"],
                    "latest_pdf_text": row["latest_pdf_text"] if "latest_pdf_text" in row.keys() else "",
                    "latest_body_text": row["latest_body_text"] if "latest_body_text" in row.keys() else "",
                    "latest_extracted_data": _decode_json(row["latest_extracted_data"], {}),
                    "latest_hs_enriched_data": _decode_json(row["latest_hs_enriched_data"], {}),
                    "latest_message_id": row["latest_message_id"],
                    "latest_incoming_message_id": row["latest_incoming_message_id"],
                    "last_follow_up_message_id": row["last_follow_up_message_id"],
                    "last_approval_message_id": row["last_approval_message_id"],
                    "last_dpworld_reference": row["last_dpworld_reference"],
                    "last_approved_at": row["last_approved_at"],
                    "last_in_reply_to": row["last_in_reply_to"],
                    "thread_references": row["thread_references"],
                    "latest_missing_info_requests": _decode_json(row["latest_missing_info_requests"], []),
                    "latest_final_payload": _decode_json(row["latest_final_payload"], {}),
                    "history": history_list,
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                })

            # Sort results exactly as requested in thread_ids
            tid_map = {t["thread_id"]: t for t in results}
            return [tid_map[tid] for tid in thread_ids if tid in tid_map]


def list_threads(
    limit: int = 50,
    offset: int = 0,
    status: Optional[str] = None,
    sender_email: Optional[str] = None,
) -> list[Dict[str, Any]]:
    """Return thread summaries ordered by most recently updated."""
    safe_limit = max(1, min(int(limit or 50), 500))
    safe_offset = max(0, int(offset or 0))

    where = []
    params: list[Any] = []
    if status:
        where.append("latest_processing_status = ?")
        params.append(str(status))
    if sender_email:
        where.append("LOWER(sender_email) LIKE ?")
        params.append("%%%s%%" % str(sender_email).lower())

    where_sql = "WHERE %s" % " AND ".join(where) if where else ""
    query = (
        "SELECT thread_id, sender_email, subject, invoice_id, source_filename, shipment_type, "
        "latest_processing_status, "
        "follow_up_count, latest_incoming_message_id, latest_message_id, "
        "last_approval_message_id, last_dpworld_reference, last_approved_at, "
        "updated_at, created_at "
        "FROM threads %s ORDER BY updated_at DESC LIMIT ? OFFSET ?" % where_sql
    )

    with _LOCK:
        with _connect() as connection:
            rows = connection.execute(query, [*params, safe_limit, safe_offset]).fetchall()

    results: list[Dict[str, Any]] = []
    for row in rows:
        results.append(
            {
                "thread_id": row["thread_id"],
                "sender_email": row["sender_email"],
                "subject": row["subject"],
                "invoice_id": row["invoice_id"] if "invoice_id" in row.keys() else "",
                "source_filename": row["source_filename"] if "source_filename" in row.keys() else "",
                "shipment_type": row["shipment_type"] if "shipment_type" in row.keys() else "Import",
                "latest_processing_status": row["latest_processing_status"],
                "follow_up_count": int(row["follow_up_count"]),
                "latest_incoming_message_id": row["latest_incoming_message_id"],
                "latest_message_id": row["latest_message_id"],
                "last_approval_message_id": row["last_approval_message_id"],
                "last_dpworld_reference": row["last_dpworld_reference"],
                "last_approved_at": row["last_approved_at"],
                "updated_at": row["updated_at"],
                "created_at": row["created_at"],
                "owner_user_id": row.get("owner_user_id"),
            }
        )
    return results


def count_threads(
    status: Optional[str] = None,
    sender_email: Optional[str] = None,
) -> int:
    """Count threads with optional status/sender filtering."""
    where = []
    params: list[Any] = []
    if status:
        where.append("latest_processing_status = ?")
        params.append(str(status))
    if sender_email:
        where.append("LOWER(sender_email) LIKE ?")
        params.append("%%%s%%" % str(sender_email).lower())

    where_sql = "WHERE %s" % " AND ".join(where) if where else ""
    query = "SELECT COUNT(*) AS total FROM threads %s" % where_sql

    with _LOCK:
        with _connect() as connection:
            row = connection.execute(query, params).fetchone()
    return int(row["total"]) if row else 0


def get_thread_events(thread_id: str, limit: int = 100) -> list[Dict[str, Any]]:
    """Return recent events for a thread in reverse chronological order."""
    if not thread_id:
        return []
    safe_limit = max(1, min(int(limit or 100), 1000))

    with _LOCK:
        with _connect() as connection:
            rows = connection.execute(
                """
                SELECT event_type, message_id, payload_json, created_at
                FROM thread_events
                WHERE thread_id = ?
                ORDER BY event_id DESC
                LIMIT ?
                """,
                (thread_id, safe_limit),
            ).fetchall()

    events: list[Dict[str, Any]] = []
    for row in rows:
        events.append(
            {
                "type": row["event_type"],
                "message_id": row["message_id"],
                "timestamp": row["created_at"],
                "payload": _decode_json(row["payload_json"], {}),
            }
        )
    return events


def get_thread_events_batch(
    thread_ids: list[str],
    limit_per_thread: int = 20,
) -> Dict[str, list[Dict[str, Any]]]:
    """Return recent events for multiple threads with a single query."""
    if not thread_ids:
        return {}

    safe_limit = max(1, min(int(limit_per_thread or 20), 200))
    placeholders = ",".join(["?"] * len(thread_ids))

    with _LOCK:
        with _connect() as connection:
            rows = connection.execute(
                f"""
                SELECT thread_id, event_type, message_id, payload_json, created_at
                FROM (
                    SELECT
                        thread_id,
                        event_type,
                        message_id,
                        payload_json,
                        created_at,
                        ROW_NUMBER() OVER (PARTITION BY thread_id ORDER BY event_id DESC) AS row_num
                    FROM thread_events
                    WHERE thread_id IN ({placeholders})
                ) ranked_events
                WHERE row_num <= ?
                ORDER BY created_at DESC
                """,
                tuple(thread_ids) + (safe_limit,),
            ).fetchall()

    events_by_thread: Dict[str, list[Dict[str, Any]]] = {thread_id: [] for thread_id in thread_ids}
    for row in rows:
        events_by_thread.setdefault(row["thread_id"], []).append(
            {
                "type": row["event_type"],
                "message_id": row["message_id"],
                "timestamp": row["created_at"],
                "payload": _decode_json(row["payload_json"], {}),
            }
        )
    return events_by_thread
