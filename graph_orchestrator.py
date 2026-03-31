"""
TradeSync AI — LangGraph Pipeline Orchestrator

Five-node graph that processes trade documents end-to-end:
  ingest_and_extract → classify_hs_codes → validate_compliance
                                              ├─ compliant → push_to_ledger → END
                                              └─ non-compliant → self_heal_email → END
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict

import httpx
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph

import config
from email_client import format_follow_up_email, send_reply
from models import (
    BookingPayload,
    ComplianceResult,
    ExtractedShipmentData,
    TradeState,
)
from terminal_ui import TerminalUI
from tools_and_rag import build_faiss_index, classify_hs_code, get_rules_as_text

logger = logging.getLogger(__name__)

# ── Shared LLM instance ────────────────────────────────────────────────────────
llm = ChatOpenAI(
    model="gpt-4o",
    temperature=0,
    api_key=config.OPENAI_API_KEY,
)

# ── FAISS index (built once, reused) ───────────────────────────────────────────
_vectorstore = build_faiss_index()

# ── Booking reference counter (per-day) ────────────────────────────────────────
_booking_counter: int = 0


# ═══════════════════════════════════════════════════════════════════════════════
# Node 1 — Extract structured data from raw PDF text
# ═══════════════════════════════════════════════════════════════════════════════
def ingest_and_extract(state: TradeState) -> dict:
    """Parse PDF text into ExtractedShipmentData using GPT-4o."""
    ui = state.get("_ui")
    try:
        pdf_text = state["pdf_text"]
        structured_llm = llm.with_structured_output(ExtractedShipmentData)

        result: ExtractedShipmentData = structured_llm.invoke(
            "You are a customs document extraction specialist. "
            "Extract ALL shipping data from this commercial invoice text. "
            "Be thorough — extract every field you can find, even if some are missing.\n\n"
            f"--- INVOICE TEXT ---\n{pdf_text}"
        )

        data = result.model_dump()
        n_items = len(data.get("line_items", []))

        if ui:
            ui.log_event(
                f"Ripping PDF... extracted {n_items} line items",
                agent="EXTRACT",
                level="success",
            )
        return {"extracted_data": data}

    except Exception as exc:
        logger.exception("ingest_and_extract failed")
        if ui:
            ui.log_event(f"Extraction failed: {exc}", agent="EXTRACT", level="error")
        return {"extracted_data": {}, "processing_status": "ERROR"}


# ═══════════════════════════════════════════════════════════════════════════════
# Node 2 — Enrich line items with FAISS-matched HS codes
# ═══════════════════════════════════════════════════════════════════════════════
def classify_hs_codes(state: TradeState) -> dict:
    """Match each line item's description against the HS code vector store."""
    ui = state.get("_ui")
    try:
        data: Dict[str, Any] = state["extracted_data"]
        line_items = data.get("line_items", [])

        for item in line_items:
            description = item.get("description", "")
            matched_code, matched_desc, confidence = classify_hs_code(
                description, _vectorstore
            )

            item["hs_code_matched"] = matched_code
            item["hs_code_confidence"] = round(float(confidence), 4)

            # Log mismatch between invoice HS code and FAISS result
            invoice_code = item.get("hs_code")
            if invoice_code and invoice_code != matched_code:
                if ui:
                    ui.log_event(
                        f"HS mismatch for '{description}': "
                        f"invoice={invoice_code}, FAISS={matched_code}",
                        agent="HS_CLASSIFY",
                        level="warning",
                    )

            if ui:
                ui.log_event(
                    f"'{description}' → {matched_code} (confidence: {confidence:.2f})",
                    agent="HS_CLASSIFY",
                    level="info",
                )

        enriched = {**data, "line_items": line_items}
        return {"hs_enriched_data": enriched}

    except Exception as exc:
        logger.exception("classify_hs_codes failed")
        if ui:
            ui.log_event(f"HS classification failed: {exc}", agent="HS_CLASSIFY", level="error")
        return {"hs_enriched_data": state.get("extracted_data", {}), "processing_status": "ERROR"}


# ═══════════════════════════════════════════════════════════════════════════════
# Node 3 — Validate enriched data against customs rulebook
# ═══════════════════════════════════════════════════════════════════════════════
def validate_compliance(state: TradeState) -> dict:
    """Check enriched shipment data against DP World Jebel Ali customs rules."""
    ui = state.get("_ui")
    try:
        enriched_data = state["hs_enriched_data"]
        rules_text = get_rules_as_text()

        structured_llm = llm.with_structured_output(ComplianceResult)

        n_rules = rules_text.count("\n")
        if ui:
            ui.log_event(
                f"Checking {n_rules} rules...",
                agent="COMPLIANCE",
                level="info",
            )

        result: ComplianceResult = structured_llm.invoke(
            "You are a customs compliance officer at DP World Jebel Ali port.\n"
            "Check the following shipment data against EVERY rule below.\n"
            "Flag ALL violations — do not skip any rule.\n\n"
            "IMPORTANT GUIDELINES — read carefully before checking:\n"
            "1. DOCUMENTS: Only flag a document as missing if it is NOT listed in "
            "the documents_mentioned array. If the invoice lists a document by name "
            "(e.g., 'Bill of Lading', 'Packing List', 'Certificate of Origin'), "
            "treat it as PRESENT. You are validating invoice data, not checking "
            "whether physical copies are attached.\n"
            "2. HS CODES: The shipment data contains both the shipper's declared "
            "'hs_code' and a system-matched 'hs_code_matched' with a confidence "
            "score. If the shipper provided a valid 6-digit HS code, accept it as "
            "correct — the matched code is advisory only. Do NOT flag HS code "
            "mismatches or low confidence as violations. Only flag if hs_code is "
            "completely missing or not a valid 6-digit number.\n"
            "3. SPECIAL PERMITS: Only flag if the cargo is clearly a restricted or "
            "controlled item (alcohol, firearms, chemicals, pharmaceuticals). "
            "Ordinary goods like textiles, rice, or steel do not need special permits.\n"
            "4. Only flag issues that are GENUINE violations of the customs rules "
            "provided. If all required fields are present and values are within "
            "limits, set is_compliant=True and issues=[].\n\n"
            f"--- SHIPMENT DATA ---\n{json.dumps(enriched_data, indent=2)}\n\n"
            f"--- CUSTOMS RULES ---\n{rules_text}"
        )

        status = "COMPLIANT" if result.is_compliant else "NON_COMPLIANT"
        level = "success" if result.is_compliant else "warning"
        if ui:
            ui.log_event(
                f"Result: {status} — {len(result.issues)} issue(s) found",
                agent="COMPLIANCE",
                level=level,
            )

        return {
            "is_compliant": result.is_compliant,
            "missing_info_requests": result.issues,
            "processing_status": status,
        }

    except Exception as exc:
        logger.exception("validate_compliance failed")
        if ui:
            ui.log_event(f"Compliance check failed: {exc}", agent="COMPLIANCE", level="error")
        return {"is_compliant": False, "missing_info_requests": [], "processing_status": "ERROR"}


# ═══════════════════════════════════════════════════════════════════════════════
# Node 4 — Send follow-up email when compliance fails
# ═══════════════════════════════════════════════════════════════════════════════
def self_heal_email(state: TradeState) -> dict:
    """Format issues and email the sender asking for corrections."""
    ui = state.get("_ui")
    try:
        issues = state.get("missing_info_requests", [])
        sender = state.get("sender_email", "")
        message_id = state.get("message_id", "")

        body = format_follow_up_email(issues)
        demo = state.get("demo_mode", False)
        count = state.get("follow_up_count", 0) + 1

        if demo:
            if ui:
                ui.log_event(
                    f"[DEMO] Would send follow-up to {sender} (attempt #{count}) — skipping SMTP",
                    agent="SELF_HEAL",
                    level="warning",
                )
        else:
            send_reply(
                to=sender,
                subject="Re: Shipment Documentation — Action Required",
                body=body,
                in_reply_to=message_id,
                references=message_id,
            )
            if ui:
                ui.log_event(
                    f"Follow-up email sent to {sender} (attempt #{count})",
                    agent="SELF_HEAL",
                    level="info",
                )

        return {
            "follow_up_count": count,
            "processing_status": "FOLLOW_UP_SENT",
        }

    except Exception as exc:
        logger.exception("self_heal_email failed")
        if ui:
            ui.log_event(f"Email send failed: {exc}", agent="SELF_HEAL", level="error")
        return {
            "follow_up_count": state.get("follow_up_count", 0),
            "processing_status": "ERROR",
        }


# ═══════════════════════════════════════════════════════════════════════════════
# Node 5 — Build payload and POST to DP World mock API
# ═══════════════════════════════════════════════════════════════════════════════
def push_to_ledger(state: TradeState) -> dict:
    """Construct BookingPayload and push to the DP World Cargoes API."""
    global _booking_counter
    ui = state.get("_ui")
    try:
        enriched = state["hs_enriched_data"]

        _booking_counter += 1
        today = datetime.now(timezone.utc).strftime("%Y%m%d")
        booking_ref = f"TS-{today}-{_booking_counter:03d}"
        audit_id = str(uuid.uuid4())
        clearance_ts = datetime.now(timezone.utc).isoformat()

        payload = BookingPayload(
            booking_reference=booking_ref,
            shipper=enriched.get("shipper", {}),
            consignee=enriched.get("consignee", {}),
            cargo_lines=enriched.get("line_items", []),
            container_type=enriched.get("container_type", "DRY"),
            container_size=enriched.get("container_size", "40FT"),
            documents_verified=enriched.get("documents_mentioned", []),
            compliance_status="CLEARED",
            clearance_timestamp=clearance_ts,
            tradesync_audit_id=audit_id,
        )

        payload_dict = payload.model_dump()

        if ui:
            ui.log_event(
                f"Payload sent to DP World API — ref: {booking_ref}",
                agent="PUSH",
                level="success",
            )
            ui.show_payload(payload_dict)

        # POST to mock API
        with httpx.Client(timeout=10) as client:
            resp = client.post(config.MOCK_API_URL, json=payload_dict)
            resp.raise_for_status()
            if ui:
                ui.log_event(
                    f"API response: {resp.status_code} — {resp.json().get('message', '')}",
                    agent="PUSH",
                    level="success",
                )

        return {"final_payload": payload_dict, "processing_status": "COMPLETED"}

    except Exception as exc:
        logger.exception("push_to_ledger failed")
        if ui:
            ui.log_event(f"API push failed: {exc}", agent="PUSH", level="error")
        return {"final_payload": {}, "processing_status": "ERROR"}


# ═══════════════════════════════════════════════════════════════════════════════
# Conditional routing after compliance check
# ═══════════════════════════════════════════════════════════════════════════════
def _route_after_compliance(state: TradeState) -> str:
    """Branch to push_to_ledger if compliant, else self_heal_email."""
    if state.get("is_compliant"):
        return "push_to_ledger"
    return "self_heal_email"


# ═══════════════════════════════════════════════════════════════════════════════
# Graph assembly
# ═══════════════════════════════════════════════════════════════════════════════
def _build_graph() -> StateGraph:
    graph = StateGraph(TradeState)

    # Add nodes
    graph.add_node("ingest_and_extract", ingest_and_extract)
    graph.add_node("classify_hs_codes", classify_hs_codes)
    graph.add_node("validate_compliance", validate_compliance)
    graph.add_node("self_heal_email", self_heal_email)
    graph.add_node("push_to_ledger", push_to_ledger)

    # Set entry point
    graph.set_entry_point("ingest_and_extract")

    # Edges
    graph.add_edge("ingest_and_extract", "classify_hs_codes")
    graph.add_edge("classify_hs_codes", "validate_compliance")
    graph.add_conditional_edges(
        "validate_compliance",
        _route_after_compliance,
        {
            "push_to_ledger": "push_to_ledger",
            "self_heal_email": "self_heal_email",
        },
    )
    graph.add_edge("self_heal_email", END)
    graph.add_edge("push_to_ledger", END)

    return graph


# Compile once at module level
pipeline = _build_graph().compile()


# ═══════════════════════════════════════════════════════════════════════════════
# Public entry point
# ═══════════════════════════════════════════════════════════════════════════════
def run_pipeline(
    pdf_text: str,
    sender_email: str,
    message_id: str,
    terminal_ui: TerminalUI,
    demo_mode: bool = False,
) -> TradeState:
    """Run the full TradeSync pipeline and return the final state.

    Args:
        demo_mode: When True, self_heal_email logs instead of sending SMTP.
    """
    initial_state: TradeState = {
        "raw_email_body": "",
        "sender_email": sender_email,
        "message_id": message_id,
        "pdf_text": pdf_text,
        "extracted_data": {},
        "hs_enriched_data": {},
        "is_compliant": False,
        "missing_info_requests": [],
        "follow_up_count": 0,
        "final_payload": {},
        "processing_status": "STARTED",
        "demo_mode": demo_mode,
        "_ui": terminal_ui,
    }

    terminal_ui.log_event("Pipeline started", agent="EXTRACT", level="info")

    result = pipeline.invoke(initial_state)
    return result
