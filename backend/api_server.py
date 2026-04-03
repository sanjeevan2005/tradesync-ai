"""FastAPI backend for TradeSync dashboard and portal workflows.

Run locally from backend folder:
    uvicorn api_server:app --port 8001
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
import auth

logger = logging.getLogger(__name__)

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from graph_orchestrator import generate_invoice_id, run_pipeline
import thread_store
from tools_and_rag import extract_pdf_text

app = FastAPI(title="TradeSync API Server", version="2.0.0")


class _SilentUI:
    """No-op UI adapter for portal-triggered pipeline runs."""

    def log_event(self, *_args, **_kwargs) -> None:
        return None

    def add_email(self, *_args, **_kwargs) -> None:
        return None

    def update_email_status(self, *_args, **_kwargs) -> None:
        return None

    def show_payload(self, *_args, **_kwargs) -> None:
        return None


class LoginRequest(BaseModel):
    username: str
    password: str
    role: str


class PortalUser(BaseModel):
    username: str
    role: str
    sender_email: str
    display_name: str
    user_id: Optional[str] = None


_UPLOAD_DIR = Path(__file__).resolve().parent / "temp" / "portal_uploads"
_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

@app.on_event("startup")
def startup_event():
    # Initialize DB and create demo users if they don't exist
    auth.init_db()

    # Pre-warm thread store so first dashboard request is fast.
    try:
        thread_store.list_threads(limit=1, offset=0)
    except Exception:
        pass
    
    # Check if demo user exists, if not create
    if not auth.get_user_by_email("client.demo@example.com"):
        auth.create_user("client.demo@example.com", "client123", "Client Demo", "client")
    if not auth.get_user_by_email("alpha.exports@example.com"):
        auth.create_user("alpha.exports@example.com", "client123", "Alpha Exports", "client")
    if not auth.get_user_by_email("logistics.ops@tradesync.local"):
        auth.create_user("logistics.ops@tradesync.local", "logistics123", "TradeSync Logistics", "logistics")

import os

# CORS configuration: localhost for dev + production domains from env var
_BASE_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5500",
    "http://127.0.0.1:5500",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
]
_PROD_ORIGINS = os.getenv("ALLOWED_ORIGINS", "").split(",") if os.getenv("ALLOWED_ORIGINS") else []
_ALL_ORIGINS = _BASE_ORIGINS + [o.strip() for o in _PROD_ORIGINS if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALL_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _normalize_role(role: str) -> str:
    value = (role or "").strip().lower()
    return value


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def _serialize_thread_for_role(thread: Dict[str, Any], user: PortalUser) -> Dict[str, Any]:
    """Return thread payload tailored to caller role."""
    base = dict(thread)
    if user.role != "logistics":
        # Client view excludes internal history payload fields for non-owned threads.
        base.pop("latest_pdf_text", None)
        base.pop("latest_body_text", None)
    return base


def _build_customer_aggregate(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    aggregate: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "sender_email": "",
            "thread_count": 0,
            "completed_count": 0,
            "follow_up_count": 0,
            "rejected_count": 0,
            "last_updated_at": "",
        }
    )

    for row in rows:
        sender_email = _normalize_email(str(row.get("sender_email", "") or ""))
        if not sender_email:
            sender_email = "unknown"

        item = aggregate[sender_email]
        item["sender_email"] = sender_email
        item["thread_count"] += 1

        status = str(row.get("latest_processing_status", "") or "")
        if status == "COMPLETED":
            item["completed_count"] += 1
        elif status == "FOLLOW_UP_SENT":
            item["follow_up_count"] += 1
        elif status == "REJECTED":
            item["rejected_count"] += 1

        updated_at = str(row.get("updated_at", "") or "")
        if updated_at > item["last_updated_at"]:
            item["last_updated_at"] = updated_at

    return sorted(
        aggregate.values(),
        key=lambda value: (value["last_updated_at"], value["sender_email"]),
        reverse=True,
    )


def _resolve_current_user(authorization: Optional[str]) -> PortalUser:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid Authorization header")

    token = parts[1].strip()
    try:
        payload = auth.decode_access_token(token)
        email = payload.get("email")
        if not email:
            raise HTTPException(status_code=401, detail="Invalid token payload")
            
        user_row = auth.get_user_by_email(email)
        if not user_row:
            raise HTTPException(status_code=401, detail="User not found")
            
        return PortalUser(
            username=email,
            role=user_row["role"],
            sender_email=user_row["email"],
            display_name=user_row["display_name"],
            user_id=str(user_row["user_id"])
        )
    except Exception as e:
        raise HTTPException(status_code=401, detail="Invalid or expired token")


def get_current_user(authorization: Optional[str] = Header(default=None)) -> PortalUser:
    return _resolve_current_user(authorization)


def get_logistics_user(user: PortalUser = Depends(get_current_user)) -> PortalUser:
    if user.role != "logistics":
        raise HTTPException(status_code=403, detail="Logistics role required")
    return user


def _assert_thread_access(thread: Dict[str, Any], user: PortalUser) -> None:
    if user.role == "logistics":
        return
    if _normalize_email(thread.get("sender_email", "")) != _normalize_email(user.sender_email):
        raise HTTPException(status_code=403, detail="Forbidden for this user")


def _build_portal_message_id() -> str:
    return "<portal-%s@tradesync.local>" % uuid.uuid4()


async def _process_portal_file(
    user: PortalUser,
    subject: str,
    body: str,
    file_name: str,
    file_bytes: bytes,
    shipment_type: str = "Import",
) -> Dict[str, Any]:
    """Process one uploaded PDF as an independent request."""
    safe_name = (Path(file_name or "invoice.pdf").name or "invoice.pdf").replace(" ", "_")
    upload_id = uuid.uuid4().hex
    target_path = _UPLOAD_DIR / f"{upload_id}_{safe_name}"
    invoice_id = generate_invoice_id()

    await asyncio.to_thread(target_path.write_bytes, file_bytes)
    pdf_text = await asyncio.to_thread(extract_pdf_text, str(target_path))
    effective_text = (pdf_text or "").strip() or (body or "").strip()

    message_id = _build_portal_message_id()
    thread_subject = subject or ("Portal Request - %s" % safe_name)

    thread_record = thread_store.register_incoming_message(
        sender_email=user.sender_email,
        subject=thread_subject,
        message_id=message_id,
        in_reply_to=None,
        body_text=(body or ""),
        effective_text=effective_text,
        invoice_id=invoice_id,
        source_filename=safe_name,
    )

    # Store shipment_type on the thread
    from thread_store import _connect, _LOCK
    with _LOCK:
        with _connect() as connection:
            connection.execute(
                "UPDATE threads SET shipment_type = ? WHERE thread_id = ?",
                (shipment_type, thread_record["thread_id"]),
            )

    ui = _SilentUI()
    result = await asyncio.to_thread(
        run_pipeline,
        effective_text,
        user.sender_email,
        message_id,
        ui,
        False,
        None,
        "ingest_and_extract",
        invoice_id,
        safe_name,
    )

    updated = thread_store.update_thread_after_pipeline(
        thread_id=thread_record["thread_id"],
        result=result,
        effective_text=effective_text,
    )

    return {
        "thread_id": thread_record["thread_id"],
        "invoice_id": invoice_id,
        "message_id": message_id,
        "file_name": safe_name,
        "processing_status": result.get("processing_status", "ERROR"),
        "updated_at": (updated or {}).get("updated_at", ""),
    }


@app.get("/health")
def health_root() -> Dict[str, str]:
    """Health check for container orchestration (Railway, Docker)."""
    return {"status": "ok"}


@app.get("/api/v1/health")
def health() -> Dict[str, str]:
    """Simple API health endpoint."""
    return {"status": "healthy"}


@app.post("/api/v1/auth/login")
def login(payload: LoginRequest) -> Dict[str, Any]:
    """Portal login for client/logistics accounts."""
    username = (payload.username or "").strip().lower()
    role = _normalize_role(payload.role)
    
    # We use username field as email login
    user_row = auth.get_user_by_email(username)

    if not user_row:
        # Auto-register: first time this email is seen, create the account
        display_name = username.split("@")[0].replace(".", " ").title()
        user_row = auth.create_user(username, payload.password, display_name, role)
    else:
        if not auth.verify_password(payload.password, user_row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        if _normalize_role(user_row["role"]) != role:
            raise HTTPException(status_code=401, detail="Role mismatch")

    token = auth.create_access_token({"email": user_row["email"], "role": user_row["role"]})
    
    user = PortalUser(
        username=user_row["email"],
        role=user_row["role"],
        sender_email=user_row["email"],
        display_name=user_row["display_name"],
        user_id=str(user_row["user_id"])
    )

    return {
        "token": token,
        "user": user.model_dump(),
    }

class RegisterRequest(BaseModel):
    email: str
    password: str
    display_name: str
    role: str = "client"

@app.post("/api/v1/auth/register")
def register(payload: RegisterRequest) -> Dict[str, Any]:
    """Register a new portal user."""
    email = payload.email.strip().lower()
    existing = auth.get_user_by_email(email)
    if existing:
        raise HTTPException(status_code=400, detail="User already exists")
        
    user_row = auth.create_user(email, payload.password, payload.display_name, payload.role)
    token = auth.create_access_token({"email": user_row["email"], "role": user_row["role"]})
    
    user = PortalUser(
        username=user_row["email"],
        role=user_row["role"],
        sender_email=user_row["email"],
        display_name=user_row["display_name"],
        user_id=str(user_row["user_id"])
    )

    return {
        "token": token,
        "user": user.model_dump()
    }


@app.get("/api/v1/auth/me")
def auth_me(user: PortalUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Return caller profile for portal session restoration."""
    return {"user": user.model_dump()}


@app.get("/api/v1/portal/threads")
def portal_list_threads(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    status: Optional[str] = Query(default=None),
    user: PortalUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """List threads with role-aware visibility."""
    sender_filter = None if user.role == "logistics" else user.sender_email
    items = thread_store.list_threads(
        limit=limit,
        offset=offset,
        status=status,
        sender_email=sender_filter,
    )
    total = thread_store.count_threads(status=status, sender_email=sender_filter)

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/v1/portal/threads/{thread_id}")
def portal_get_thread(thread_id: str, user: PortalUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Return thread details for portal views."""
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    _assert_thread_access(thread, user)
    return _serialize_thread_for_role(thread, user)


@app.get("/api/v1/portal/threads/{thread_id}/events")
def portal_get_events(
    thread_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
    user: PortalUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Return timeline events for one thread."""
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")

    _assert_thread_access(thread, user)
    events = thread_store.get_thread_events(thread_id, limit=limit)
    return {"thread_id": thread_id, "events": events}


@app.get("/api/v1/portal/customers")
def portal_customers(_user: PortalUser = Depends(get_logistics_user)) -> Dict[str, Any]:
    """Return customer aggregates for logistics operations view."""
    rows = thread_store.list_threads(limit=5000, offset=0)
    return {"items": _build_customer_aggregate(rows)}


@app.post("/api/v1/portal/requests")
async def portal_new_request(
    subject: str = Form(default=""),
    body: str = Form(default=""),
    shipment_type: str = Form(default="Import"),
    files: List[UploadFile] = File(default_factory=list),
    user: PortalUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Create one request per uploaded PDF and process them asynchronously."""
    if user.role != "client":
        raise HTTPException(status_code=403, detail="Only client role can submit requests")

    if not files:
        raise HTTPException(status_code=400, detail="Attach at least one PDF file")

    pdf_files: List[tuple[str, bytes]] = []
    for upload in files:
        name = upload.filename or "invoice.pdf"
        if not name.lower().endswith(".pdf"):
            continue
        data = await upload.read()
        if not data:
            continue
        pdf_files.append((name, data))

    if not pdf_files:
        raise HTTPException(status_code=400, detail="No valid PDF attachments found")

    # Fire-and-forget: launch processing in the background so the HTTP
    # response returns immediately instead of timing out on long pipelines.
    async def _safe_process(name: str, data: bytes) -> None:
        try:
            await _process_portal_file(user, subject, body, name, data, shipment_type)
            logger.info("Background processing completed for %s", name)
        except Exception:
            logger.exception("Background processing FAILED for %s", name)

    for name, data in pdf_files:
        asyncio.create_task(_safe_process(name, data))

    return {
        "submitted": len(pdf_files),
        "created": [{"file_name": name} for name, _ in pdf_files],
        "failures": [],
        "message": "Files accepted and processing in background",
    }


# ---------------------------------------------------------------------------
# Shipment action endpoints for the new frontend
# ---------------------------------------------------------------------------

class ActionRequest(BaseModel):
    notes: str = ""


def _map_status_to_frontend(backend_status: str) -> str:
    """Map backend processing status to frontend display status."""
    mapping = {
        "NEW": "Received",
        "COMPLIANT": "Processing",
        "NON_COMPLIANT": "Clarification",
        "FOLLOW_UP_SENT": "Clarification",
        "COMPLETED": "Approved",
        "REJECTED": "Rejected",
        "ERROR": "Rejected",
    }
    return mapping.get(backend_status, "Received")


def _compute_risk_level(thread: Dict[str, Any]) -> str:
    """Compute risk level from thread data."""
    missing = thread.get("latest_missing_info_requests") or []
    if isinstance(missing, str):
        try:
            import json
            missing = json.loads(missing)
        except Exception:
            missing = []
    follow_ups = int(thread.get("follow_up_count", 0) or 0)
    status = thread.get("latest_processing_status", "")

    if follow_ups >= 2 or len(missing) >= 3 or status == "REJECTED":
        return "High"
    if len(missing) >= 1 or follow_ups >= 1 or status in ("NON_COMPLIANT", "FOLLOW_UP_SENT"):
        return "Medium"
    return "Low"


def _extract_corridor(thread: Dict[str, Any]) -> str:
    """Extract trade corridor from extracted data."""
    extracted = thread.get("latest_extracted_data") or {}
    if isinstance(extracted, str):
        try:
            import json
            extracted = json.loads(extracted)
        except Exception:
            extracted = {}

    # Try to build corridor from shipper/consignee data
    if isinstance(extracted, dict):
        shipper = extracted.get("shipper") or {}
        consignee = extracted.get("consignee") or {}
        origin_code = ""
        dest_code = ""
        if isinstance(shipper, dict):
            origin_code = shipper.get("country_code", "")
        if isinstance(consignee, dict):
            dest_code = consignee.get("country_code", "")
        if origin_code and dest_code:
            return f"{origin_code} → {dest_code}"
    return ""


def _extract_value(thread: Dict[str, Any]) -> Optional[float]:
    """Extract declared value from extracted/enriched data."""
    for key in ("latest_hs_enriched_data", "latest_extracted_data"):
        data = thread.get(key) or {}
        if isinstance(data, str):
            try:
                import json
                data = json.loads(data)
            except Exception:
                continue
        if isinstance(data, dict):
            line_items = data.get("line_items") or []
            if isinstance(line_items, list):
                total = 0.0
                for item in line_items:
                    if isinstance(item, dict):
                        val = item.get("declared_value")
                        if val is not None:
                            try:
                                total += float(val)
                            except (ValueError, TypeError):
                                pass
                if total > 0:
                    return total
    return None


def _extract_data_flat(thread: Dict[str, Any]) -> Dict[str, str]:
    """Flatten extracted data into key-value pairs for frontend display."""
    data = thread.get("latest_hs_enriched_data") or thread.get("latest_extracted_data") or {}
    if isinstance(data, str):
        try:
            import json
            data = json.loads(data)
        except Exception:
            return {}
    if not isinstance(data, dict):
        return {}

    flat: Dict[str, str] = {}
    shipper = data.get("shipper") or {}
    consignee = data.get("consignee") or {}
    if isinstance(shipper, dict) and shipper.get("company_name"):
        flat["Shipper"] = shipper["company_name"]
        if shipper.get("country"):
            flat["Origin"] = shipper["country"]
    if isinstance(consignee, dict) and consignee.get("company_name"):
        flat["Consignee"] = consignee["company_name"]
        if consignee.get("country"):
            flat["Destination"] = consignee["country"]

    line_items = data.get("line_items") or []
    if isinstance(line_items, list) and line_items:
        first = line_items[0] if isinstance(line_items[0], dict) else {}
        if first.get("hs_code"):
            flat["HS Code"] = str(first["hs_code"])
        if first.get("gross_weight_kg"):
            flat["Weight"] = f"{first['gross_weight_kg']} kg"
        if first.get("declared_value"):
            currency = first.get("currency", "USD")
            flat["Declared Value"] = f"{currency} {first['declared_value']}"
        if first.get("description"):
            flat["Items"] = first["description"]

    if data.get("container_type"):
        flat["Container"] = f"{data.get('container_size', '')} {data['container_type']}".strip()
    if data.get("invoice_number"):
        flat["Invoice No."] = data["invoice_number"]

    return flat


def _thread_to_shipment(thread: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a backend thread to the frontend ShipmentRequest shape."""
    backend_status = thread.get("latest_processing_status", "NEW")
    missing = thread.get("latest_missing_info_requests") or []
    if isinstance(missing, str):
        try:
            import json
            missing = json.loads(missing)
        except Exception:
            missing = []

    # Build timeline from history
    history = thread.get("history") or []
    timeline = []
    ai_messages = []
    for event in history:
        if isinstance(event, dict):
            time_str = event.get("timestamp", "")
            etype = event.get("type", "")
            payload = event.get("payload") or {}
            if etype == "incoming":
                timeline.append({"time": time_str, "event": "Invoice received"})
            elif etype == "pipeline_result":
                ps = payload.get("processing_status", "")
                if ps == "COMPLETED":
                    timeline.append({"time": time_str, "event": "Pre-clearance approved"})
                    ai_messages.append("All fields validated. Shipment approved.")
                elif ps in ("NON_COMPLIANT", "FOLLOW_UP_SENT"):
                    issue_count = payload.get("issue_count", 0)
                    timeline.append({"time": time_str, "event": f"Clarification requested ({issue_count} issues)"})
                    ai_messages.append(f"Compliance check found {issue_count} issue(s). Follow-up sent.")
                elif ps == "REJECTED":
                    timeline.append({"time": time_str, "event": "Shipment rejected"})
                    ai_messages.append("Shipment rejected after maximum follow-up attempts.")
                elif ps == "COMPLIANT":
                    timeline.append({"time": time_str, "event": "AI extraction and validation completed"})
                    ai_messages.append("All fields validated. No issues found.")
                else:
                    timeline.append({"time": time_str, "event": f"Processing: {ps}"})
            elif etype == "approval_email_sent":
                timeline.append({"time": time_str, "event": "Approval email sent to client"})

    if not timeline:
        timeline.append({"time": thread.get("created_at", ""), "event": "Request submitted"})
    if not ai_messages:
        if backend_status == "NEW":
            ai_messages.append("Extraction complete. Awaiting processing.")
        elif backend_status == "COMPLETED":
            ai_messages.append("All fields validated. Shipment approved.")

    return {
        "id": thread.get("invoice_id") or thread.get("thread_id", ""),
        "threadId": thread.get("thread_id", ""),
        "smeEmail": thread.get("sender_email", ""),
        "type": thread.get("shipment_type") or "Import",
        "date": (thread.get("created_at") or "")[:10],
        "status": _map_status_to_frontend(backend_status),
        "lastUpdated": thread.get("updated_at", ""),
        "riskLevel": _compute_risk_level(thread),
        "description": thread.get("subject", ""),
        "extractedData": _extract_data_flat(thread),
        "timeline": timeline,
        "aiMessages": ai_messages,
        "validationFlags": [str(m) for m in missing] if isinstance(missing, list) else [],
        "value": _extract_value(thread),
        "corridor": _extract_corridor(thread),
    }


def _thread_to_shipment_summary(thread: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a backend thread into a lightweight shipment row payload."""
    backend_status = thread.get("latest_processing_status", "NEW")
    missing = thread.get("latest_missing_info_requests") or []
    if isinstance(missing, str):
        try:
            import json
            missing = json.loads(missing)
        except Exception:
            missing = []

    return {
        "id": thread.get("invoice_id") or thread.get("thread_id", ""),
        "threadId": thread.get("thread_id", ""),
        "smeEmail": thread.get("sender_email", ""),
        "type": thread.get("shipment_type") or "Import",
        "date": (thread.get("created_at") or "")[:10],
        "status": _map_status_to_frontend(backend_status),
        "lastUpdated": thread.get("updated_at", ""),
        "riskLevel": _compute_risk_level(thread),
        "description": thread.get("subject", ""),
        "extractedData": {},
        "timeline": [{"time": thread.get("created_at", ""), "event": "Request submitted"}],
        "aiMessages": [],
        "validationFlags": [str(m) for m in missing] if isinstance(missing, list) else [],
        "value": _extract_value(thread),
        "corridor": _extract_corridor(thread),
    }


@app.get("/api/v1/portal/shipments")
def portal_list_shipments(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    status: Optional[str] = Query(default=None),
    type: Optional[str] = Query(default=None, alias="shipment_type"),
    search: Optional[str] = Query(default=None),
    user: PortalUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """List shipments in frontend-compatible format with filtering."""
    sender_filter = None if user.role == "logistics" else user.sender_email

    # Map frontend status to backend status for filtering
    status_map_reverse = {
        "Received": "NEW",
        "Processing": "COMPLIANT",
        "Clarification": None,  # multiple backend statuses
        "Approved": "COMPLETED",
        "Rejected": "REJECTED",
    }

    backend_status = None
    if status and status != "all":
        backend_status = status_map_reverse.get(status)

    requires_post_filter = bool((type and type != "all") or search)

    # For Clarification/type/search we still need local filtering; for the default view,
    # use server pagination directly to minimize startup latency.
    if status == "Clarification":
        items_raw = thread_store.list_threads(limit=500, offset=0, sender_email=sender_filter)
        items_raw = [t for t in items_raw if t.get("latest_processing_status") in ("NON_COMPLIANT", "FOLLOW_UP_SENT")]
    elif requires_post_filter:
        fetch_limit = min(max(limit + offset, 50) * 2, 500)
        items_raw = thread_store.list_threads(
            limit=fetch_limit,
            offset=0,
            status=backend_status,
            sender_email=sender_filter,
        )
    else:
        items_raw = thread_store.list_threads(
            limit=limit,
            offset=offset,
            status=backend_status,
            sender_email=sender_filter,
        )

    # Convert to shipment format with full thread data for detail fields
    shipments = []
    thread_ids = [item["thread_id"] for item in items_raw]
    full_threads = thread_store.get_threads_by_ids(
        thread_ids,
        include_history=False,
        include_text=False,
    )
    for full_thread in full_threads:
        shipments.append(_thread_to_shipment_summary(full_thread))

    # Apply shipment_type filter
    if type and type != "all":
        shipments = [s for s in shipments if s["type"] == type]

    # Apply search filter
    if search:
        q = search.lower()
        shipments = [
            s for s in shipments
            if q in s["id"].lower()
            or q in s["smeEmail"].lower()
            or q in (s.get("description") or "").lower()
            or q in (s.get("corridor") or "").lower()
        ]

    if status == "Clarification" or requires_post_filter:
        total = len(shipments)
        shipments = shipments[offset:offset + limit]
    else:
        total = thread_store.count_threads(status=backend_status, sender_email=sender_filter)

    return {"items": shipments, "total": total, "limit": limit, "offset": offset}


@app.get("/api/v1/portal/shipments/{thread_id}")
def portal_get_shipment(thread_id: str, user: PortalUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Get a single shipment in frontend-compatible format."""
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Shipment not found")
    _assert_thread_access(thread, user)
    return _thread_to_shipment(thread)


@app.post("/api/v1/portal/shipments/{thread_id}/approve")
def portal_approve_shipment(
    thread_id: str,
    payload: ActionRequest = ActionRequest(),
    user: PortalUser = Depends(get_logistics_user),
) -> Dict[str, Any]:
    """Approve a shipment (logistics only)."""
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Shipment not found")

    # Update thread status to COMPLETED
    from thread_store import _connect, _write_thread, _append_history, _utc_now, _LOCK
    with _LOCK:
        with _connect() as connection:
            thread["latest_processing_status"] = "COMPLETED"
            thread["last_approved_at"] = _utc_now()
            thread["updated_at"] = _utc_now()
            _write_thread(connection, thread)
            _append_history(connection, thread_id, "manual_approval", "", {
                "approved_by": user.sender_email,
                "notes": payload.notes,
            })
    return {"status": "ok", "message": "Shipment approved"}


@app.post("/api/v1/portal/shipments/{thread_id}/reject")
def portal_reject_shipment(
    thread_id: str,
    payload: ActionRequest = ActionRequest(),
    user: PortalUser = Depends(get_logistics_user),
) -> Dict[str, Any]:
    """Reject a shipment (logistics only)."""
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Shipment not found")

    from thread_store import _connect, _write_thread, _append_history, _utc_now, _LOCK
    with _LOCK:
        with _connect() as connection:
            thread["latest_processing_status"] = "REJECTED"
            thread["updated_at"] = _utc_now()
            _write_thread(connection, thread)
            _append_history(connection, thread_id, "manual_rejection", "", {
                "rejected_by": user.sender_email,
                "notes": payload.notes,
            })
    return {"status": "ok", "message": "Shipment rejected"}


@app.post("/api/v1/portal/shipments/{thread_id}/clarify")
def portal_request_clarification(
    thread_id: str,
    payload: ActionRequest = ActionRequest(),
    user: PortalUser = Depends(get_logistics_user),
) -> Dict[str, Any]:
    """Request clarification on a shipment (logistics only)."""
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Shipment not found")

    from thread_store import _connect, _write_thread, _append_history, _utc_now, _LOCK
    with _LOCK:
        with _connect() as connection:
            thread["latest_processing_status"] = "FOLLOW_UP_SENT"
            thread["follow_up_count"] = int(thread.get("follow_up_count", 0) or 0) + 1
            thread["updated_at"] = _utc_now()
            _write_thread(connection, thread)
            _append_history(connection, thread_id, "manual_clarification_request", "", {
                "requested_by": user.sender_email,
                "notes": payload.notes,
            })
    return {"status": "ok", "message": "Clarification requested"}


# ---------------------------------------------------------------------------
# Analytics endpoints for the new frontend
# ---------------------------------------------------------------------------

@app.get("/api/v1/portal/analytics/summary")
def portal_analytics_summary(user: PortalUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Summary stats for dashboard cards."""
    sender_filter = None if user.role == "logistics" else user.sender_email
    all_threads = thread_store.list_threads(limit=500, offset=0, sender_email=sender_filter)

    total = len(all_threads)
    status_counts: Dict[str, int] = defaultdict(int)
    for t in all_threads:
        status_counts[t.get("latest_processing_status", "NEW")] += 1

    # Get value sum from a bounded recent sample to keep dashboard startup fast.
    total_value = 0.0
    sample_ids = [t["thread_id"] for t in all_threads[:100]]
    sample_threads = thread_store.get_threads_by_ids(
        sample_ids,
        include_history=False,
        include_text=False,
    )
    for full in sample_threads:
        val = _extract_value(full)
        if val:
            total_value += val

    approved = status_counts.get("COMPLETED", 0)
    approval_rate = round((approved / total) * 100) if total > 0 else 0

    return {
        "totalShipments": total,
        "totalValue": total_value,
        "approvalRate": approval_rate,
        "approved": approved,
        "rejected": status_counts.get("REJECTED", 0),
        "needsAttention": status_counts.get("NON_COMPLIANT", 0) + status_counts.get("FOLLOW_UP_SENT", 0) + status_counts.get("NEW", 0),
        "highRisk": 0,  # computed later from full data
        "statusCounts": {
            "Received": status_counts.get("NEW", 0),
            "Processing": status_counts.get("COMPLIANT", 0),
            "Clarification": status_counts.get("NON_COMPLIANT", 0) + status_counts.get("FOLLOW_UP_SENT", 0),
            "Approved": approved,
            "Rejected": status_counts.get("REJECTED", 0),
        },
    }


@app.get("/api/v1/portal/analytics/weekly")
def portal_analytics_weekly(user: PortalUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Weekly shipment volume data for charts."""
    sender_filter = None if user.role == "logistics" else user.sender_email
    all_threads = thread_store.list_threads(limit=500, offset=0, sender_email=sender_filter)

    now = datetime.now(timezone.utc)
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    weekly: Dict[str, Dict[str, int]] = {d: {"sent": 0, "approved": 0, "rejected": 0} for d in day_names}

    for t in all_threads:
        created = t.get("created_at", "")
        if not created:
            continue
        try:
            dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
            if (now - dt).days <= 7:
                day_name = day_names[dt.weekday()]
                weekly[day_name]["sent"] += 1
                status = t.get("latest_processing_status", "")
                if status == "COMPLETED":
                    weekly[day_name]["approved"] += 1
                elif status == "REJECTED":
                    weekly[day_name]["rejected"] += 1
        except (ValueError, TypeError):
            continue

    return {"data": [{"day": d, **weekly[d]} for d in day_names]}


@app.get("/api/v1/portal/analytics/monthly")
def portal_analytics_monthly(user: PortalUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Monthly volume trend data for charts."""
    sender_filter = None if user.role == "logistics" else user.sender_email
    all_threads = thread_store.list_threads(limit=500, offset=0, sender_email=sender_filter)

    now = datetime.now(timezone.utc)
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    monthly: Dict[str, int] = {}

    # Last 7 months
    for i in range(6, -1, -1):
        d = now - timedelta(days=i * 30)
        key = month_names[d.month - 1]
        if key not in monthly:
            monthly[key] = 0

    for t in all_threads:
        created = t.get("created_at", "")
        if not created:
            continue
        try:
            dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
            if (now - dt).days <= 210:  # ~7 months
                key = month_names[dt.month - 1]
                monthly[key] = monthly.get(key, 0) + 1
        except (ValueError, TypeError):
            continue

    return {"data": [{"month": k, "volume": v} for k, v in monthly.items()]}


@app.get("/api/v1/portal/analytics/corridors")
def portal_analytics_corridors(user: PortalUser = Depends(get_current_user)) -> Dict[str, Any]:
    """Trade corridor breakdown for charts."""
    sender_filter = None if user.role == "logistics" else user.sender_email
    all_threads = thread_store.list_threads(limit=500, offset=0, sender_email=sender_filter)
    full_threads = thread_store.get_threads_by_ids(
        [t["thread_id"] for t in all_threads],
        include_history=False,
        include_text=False,
    )

    corridors: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"count": 0, "value": 0.0})

    for full in full_threads:
        corridor = _extract_corridor(full)
        if corridor:
            corridors[corridor]["count"] += 1
            val = _extract_value(full)
            if val:
                corridors[corridor]["value"] += val

    sorted_corridors = sorted(corridors.items(), key=lambda x: x[1]["count"], reverse=True)[:10]
    return {"data": [{"corridor": k, "count": v["count"], "value": v["value"]} for k, v in sorted_corridors]}


@app.get("/api/v1/portal/activity")
def portal_activity_logs(
    limit: int = Query(default=50, ge=1, le=200),
    type: Optional[str] = Query(default=None, alias="log_type"),
    user: PortalUser = Depends(get_current_user),
) -> Dict[str, Any]:
    """Activity log timeline from thread events."""
    sender_filter = None if user.role == "logistics" else user.sender_email
    thread_limit = min(200, max(limit * 4, 40))
    all_threads = thread_store.list_threads(limit=thread_limit, offset=0, sender_email=sender_filter)
    thread_ids = [t["thread_id"] for t in all_threads]
    events_by_thread = thread_store.get_thread_events_batch(thread_ids, limit_per_thread=20)

    logs = []
    for t in all_threads:
        events = events_by_thread.get(t["thread_id"], [])
        sender = t.get("sender_email", "")
        thread_id = t.get("thread_id", "")
        invoice_id = t.get("invoice_id", "") or thread_id[:8]

        for event in events:
            etype = event.get("type", "")
            timestamp = event.get("timestamp", "")
            payload = event.get("payload") or {}

            if etype == "incoming":
                logs.append({
                    "time": timestamp,
                    "event": f"Invoice received from {sender} for {invoice_id}",
                    "type": "info",
                })
            elif etype == "pipeline_result":
                ps = payload.get("processing_status", "")
                if ps == "COMPLETED":
                    logs.append({
                        "time": timestamp,
                        "event": f"Shipment {invoice_id} approved",
                        "type": "success",
                    })
                elif ps in ("NON_COMPLIANT", "FOLLOW_UP_SENT"):
                    logs.append({
                        "time": timestamp,
                        "event": f"Clarification requested for {invoice_id}",
                        "type": "warning",
                    })
                elif ps == "REJECTED":
                    logs.append({
                        "time": timestamp,
                        "event": f"Shipment {invoice_id} rejected — incomplete documentation",
                        "type": "warning",
                    })
                else:
                    logs.append({
                        "time": timestamp,
                        "event": f"Processing update for {invoice_id}: {ps}",
                        "type": "info",
                    })
            elif etype == "approval_email_sent":
                logs.append({
                    "time": timestamp,
                    "event": f"Approval email sent for {invoice_id}",
                    "type": "success",
                })
            elif etype in ("manual_approval", "manual_rejection", "manual_clarification_request"):
                action = etype.replace("manual_", "").replace("_", " ").title()
                logs.append({
                    "time": timestamp,
                    "event": f"{action} — {invoice_id}",
                    "type": "success" if "approval" in etype else "warning",
                })

    # Sort by time descending
    logs.sort(key=lambda x: x.get("time", ""), reverse=True)

    # Apply type filter
    if type and type != "all":
        logs = [l for l in logs if l["type"] == type]

    return {"items": logs[:limit]}


# Compatibility endpoints retained for dashboard integrations.
@app.get("/api/v1/threads")
def list_threads(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    status: Optional[str] = Query(default=None),
    sender: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    items = thread_store.list_threads(
        limit=limit,
        offset=offset,
        status=status,
        sender_email=sender,
    )
    total = thread_store.count_threads(status=status, sender_email=sender)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/v1/threads/{thread_id}")
def get_thread(thread_id: str) -> Dict[str, Any]:
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    return thread


@app.get("/api/v1/threads/{thread_id}/events")
def get_thread_events(
    thread_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
) -> Dict[str, Any]:
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    events = thread_store.get_thread_events(thread_id, limit=limit)
    return {"thread_id": thread_id, "events": events}


@app.get("/api/v1/threads/{thread_id}/payload")
def get_thread_payload(thread_id: str) -> Dict[str, Any]:
    thread = thread_store.get_thread_by_id(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    payload = thread.get("latest_final_payload", {}) or {}
    return {
        "thread_id": thread_id,
        "processing_status": thread.get("latest_processing_status", ""),
        "payload": payload,
    }


@app.get("/api/v1/customers")
def list_customers(limit: int = Query(default=5000, ge=1, le=20000)) -> Dict[str, List[Dict[str, Any]]]:
    rows = thread_store.list_threads(limit=limit, offset=0)
    return {"items": _build_customer_aggregate(rows)}


@app.get("/api/v1/customers/{sender_email}/threads")
def list_customer_threads(
    sender_email: str,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> Dict[str, Any]:
    normalized_sender = _normalize_email(sender_email)
    items = thread_store.list_threads(
        limit=limit,
        offset=offset,
        sender_email=normalized_sender,
    )
    filtered = [
        item
        for item in items
        if _normalize_email(str(item.get("sender_email", "") or "")) == normalized_sender
    ]
    total = thread_store.count_threads(sender_email=normalized_sender)
    return {
        "sender_email": normalized_sender,
        "items": filtered,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8001)
