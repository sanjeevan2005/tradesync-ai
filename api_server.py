"""FastAPI backend for TradeSync dashboard and portal workflows.

Run locally from backend folder:
    uvicorn api_server:app --port 8001
"""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional
import auth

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
    
    # Check if demo user exists, if not create
    if not auth.get_user_by_email("client.demo@example.com"):
        auth.create_user("client.demo@example.com", "client123", "Client Demo", "client")
    if not auth.get_user_by_email("alpha.exports@example.com"):
        auth.create_user("alpha.exports@example.com", "client123", "Alpha Exports", "client")
    if not auth.get_user_by_email("logistics.ops@tradesync.local"):
        auth.create_user("logistics.ops@tradesync.local", "logistics123", "TradeSync Logistics", "logistics")

# Local hackathon setup: allow frontend on localhost dev ports.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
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

    tasks = [
        asyncio.create_task(_process_portal_file(user, subject, body, name, data))
        for name, data in pdf_files
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    created: List[Dict[str, Any]] = []
    failures: List[Dict[str, str]] = []
    for item in results:
        if isinstance(item, Exception):
            failures.append({"error": str(item)})
            continue
        created.append(item)

    return {
        "submitted": len(pdf_files),
        "created": created,
        "failures": failures,
    }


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
