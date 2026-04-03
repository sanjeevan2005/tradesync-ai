"""
TradeSync AI — LangGraph Pipeline Orchestrator

Five-node graph that processes trade documents end-to-end:
  ingest_and_extract → classify_hs_codes → validate_compliance
                                              ├─ compliant → push_to_ledger → END
                                              └─ non-compliant → self_heal_email → END
"""

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph

import config
from email_client import format_approval_email, format_follow_up_email, send_reply
from mock_llm import mock_compliance, mock_extract, mock_hs_classify
from models import (
    BookingPayload,
    ComplianceResult,
    ExtractedShipmentData,
    TradeState,
)
from tools_and_rag import build_faiss_index, classify_hs_code, get_rules_as_text

logger = logging.getLogger(__name__)

# ── Constants ──────────────────────────────────────────────────────────────────
_HS_LOW_CONFIDENCE_THRESHOLD = 0.3
_MAX_FOLLOW_UPS = 3
_API_TIMEOUT = 5
_EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_PATTERN = re.compile(r"\+?\d[\d\s()\-]{7,}\d")
_CONTACT_PHONE_PATTERN = re.compile(
    r"\bcontact\b[^\n\r+]{0,48}(\+?\d[\d\s()\-]{7,}\d)",
    re.IGNORECASE,
)
_OVERWEIGHT_ISSUE_PATTERN = re.compile(
    r"(gross\s+weight|overweight|exceed(?:s|ed|ing)?)",
    re.IGNORECASE,
)
_CONTAINER_WEIGHT_LIMITS_KG = {
    "20FT_DRY": 28000.0,
    "40FT_DRY": 30480.0,
    "40FT_HC_DRY": 30480.0,
    "20FT_REEFER": 27000.0,
    "40FT_REEFER": 30480.0,
}
_NON_DELIVERABLE_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "tradesync.local",
}

# ── Shared LLM instance ────────────────────────────────────────────────────────
_llm: Optional[ChatOpenAI] = None
_llm_ready = False
_vectorstore = None
_vectorstore_ready = False

# ── FAISS index (built once, reused) ───────────────────────────────────────────

# ── Booking reference counter (per-day) ────────────────────────────────────────
def _generate_booking_reference() -> str:
    """Generate a collision-resistant booking reference for API payloads."""
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:8].upper()
    return "TS-%s-%s" % (today, suffix)


def generate_invoice_id() -> str:
    """Generate a unique invoice identifier for individual PDF tracking.

    Format: INV-YYYYMMDD-XXXXXX (6-char uppercase hex suffix).
    """
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return "INV-%s-%s" % (today, suffix)


def _get_llm() -> Optional[ChatOpenAI]:
    """Create the shared ChatOpenAI client lazily on first use."""
    global _llm, _llm_ready
    if not _llm_ready:
        if config.OPENAI_API_KEY_CONFIGURED:
            _llm = ChatOpenAI(
                model="gpt-4o",
                temperature=0,
                api_key=config.OPENAI_API_KEY,
            )
        else:
            _llm = None
        _llm_ready = True
    return _llm


def _get_vectorstore() -> Any:
    """Build or load the shared FAISS vector store lazily on first use."""
    global _vectorstore, _vectorstore_ready
    if not _vectorstore_ready:
        _vectorstore = build_faiss_index()
        _vectorstore_ready = True
    return _vectorstore


def _normalize_phone(raw_phone: str) -> str:
    """Collapse extra whitespace in phone numbers recovered from invoice text."""
    return " ".join(raw_phone.strip().split())


def _normalize_sender_email(raw_value: str) -> str:
    """Extract a normalized mailbox from a sender field."""
    text = str(raw_value or "").strip()
    if not text:
        return ""
    matches = _EMAIL_PATTERN.findall(text)
    if matches:
        return matches[-1].strip().lower()
    return text.lower()


def _is_non_deliverable_sender(raw_value: str) -> bool:
    """Return True for placeholder/demo mailbox domains used in local UI flows."""
    sender = _normalize_sender_email(raw_value)
    if "@" not in sender:
        return True
    domain = sender.split("@", 1)[1].lower()
    return domain in _NON_DELIVERABLE_DOMAINS


def _apply_extraction_backfills(
    extracted_data: Dict[str, Any],
    pdf_text: str,
) -> tuple[Dict[str, Any], list[str]]:
    """Backfill common fields missed by LLM extraction using invoice-text heuristics."""
    data = dict(extracted_data or {})
    recovered_fields: list[str] = []
    source_text = pdf_text or ""
    all_emails = _EMAIL_PATTERN.findall(source_text)
    all_phones = [_normalize_phone(item) for item in _PHONE_PATTERN.findall(source_text)]
    contact_phone_match = _CONTACT_PHONE_PATTERN.search(source_text)
    contact_phone = (
        _normalize_phone(contact_phone_match.group(1))
        if contact_phone_match
        else ""
    )

    shipper = data.get("shipper") or {}
    consignee = data.get("consignee") or {}

    if shipper:
        if not shipper.get("contact_email") and all_emails:
            shipper["contact_email"] = all_emails[-1]
            recovered_fields.append("shipper.contact_email")
        if not shipper.get("contact_phone") and all_phones:
            shipper["contact_phone"] = all_phones[-1]
            recovered_fields.append("shipper.contact_phone")

    if consignee and not consignee.get("contact_phone"):
        if contact_phone:
            consignee["contact_phone"] = contact_phone
            recovered_fields.append("consignee.contact_phone")
        elif len(all_phones) >= 2:
            consignee["contact_phone"] = all_phones[0]
            recovered_fields.append("consignee.contact_phone")

    shipper_country = str(shipper.get("country") or "").strip()
    line_items = list(data.get("line_items", []))
    for index, item in enumerate(line_items):
        if not item.get("country_of_origin") and shipper_country:
            item["country_of_origin"] = shipper_country
            recovered_fields.append(f"line_items[{index}].country_of_origin")

    data["shipper"] = shipper
    data["consignee"] = consignee
    data["line_items"] = line_items
    return data, recovered_fields


def _filter_compliance_issues(
    enriched_data: Dict[str, Any],
    issues: list[str],
) -> list[str]:
    """Remove only the narrow demo-safe false positives from model output."""
    filtered: list[str] = []
    shipper = enriched_data.get("shipper", {}) or {}
    consignee = enriched_data.get("consignee", {}) or {}
    line_items = list(enriched_data.get("line_items", []))
    shipper_identified = bool(shipper.get("company_name") and shipper.get("address"))
    consignee_identified = bool(
        consignee.get("company_name") and consignee.get("address")
    )
    origin_is_known = all(
        item.get("country_of_origin") or shipper.get("country")
        for item in line_items
    )

    container_size = str(enriched_data.get("container_size") or "").strip().upper()
    container_type = str(enriched_data.get("container_type") or "").strip().upper()
    container_key = f"{container_size}_{container_type}" if container_size and container_type else ""
    max_weight_kg = _CONTAINER_WEIGHT_LIMITS_KG.get(container_key)
    overweight_detected = False
    if max_weight_kg is not None:
        for item in line_items:
            raw_gross_weight = item.get("gross_weight_kg")
            try:
                gross_weight = float(raw_gross_weight)
            except (TypeError, ValueError):
                continue
            if gross_weight > max_weight_kg:
                overweight_detected = True
                break

    for issue in issues or []:
        lowered = str(issue).lower()

        if "contact email" in lowered:
            continue
        if "contact phone" in lowered:
            if "shipper" in lowered and shipper_identified:
                continue
            if "consignee" in lowered and consignee_identified:
                continue
        if "country of origin" in lowered and origin_is_known:
            continue
        if max_weight_kg is not None and _OVERWEIGHT_ISSUE_PATTERN.search(issue):
            if not overweight_detected:
                continue

        filtered.append(issue)

    return filtered


# ═══════════════════════════════════════════════════════════════════════════════
# Structured output helper with retry + JSON fallback
# ═══════════════════════════════════════════════════════════════════════════════
def _invoke_structured(llm_instance: ChatOpenAI, schema_cls: type, prompt: str, ui: Any = None, agent: str = "EXTRACT") -> Any:
    """Call with_structured_output, retry once, then try raw JSON parse."""
    if llm_instance is None:
        raise RuntimeError("ChatOpenAI client is unavailable.")
    structured_llm = llm_instance.with_structured_output(schema_cls)

    # Attempt 1
    try:
        return structured_llm.invoke(prompt)
    except Exception as first_err:
        if ui:
            ui.log_event(
                "Structured output failed, retrying...",
                agent=agent,
                level="warning",
            )
        logger.warning("Structured output attempt 1 failed: %s", first_err)

    # Attempt 2 — retry
    try:
        return structured_llm.invoke(prompt)
    except Exception as second_err:
        if ui:
            ui.log_event(
                "Retry failed, trying raw JSON parse...",
                agent=agent,
                level="warning",
            )
        logger.warning("Structured output attempt 2 failed: %s", second_err)

    # Attempt 3 — raw invoke + manual JSON parse
    try:
        raw = llm_instance.invoke(prompt)
        text = raw.content if hasattr(raw, "content") else str(raw)
        # Strip markdown fences if present
        text = text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else text[3:]
            if text.endswith("```"):
                text = text[:-3]
        data = json.loads(text)
        return schema_cls(**data)
    except Exception as third_err:
        logger.error("All 3 structured output attempts failed: %s", third_err)
        raise


# ═══════════════════════════════════════════════════════════════════════════════
# Node 1 — Extract structured data from raw PDF text
# ═══════════════════════════════════════════════════════════════════════════════
def _inv_prefix(state: TradeState) -> str:
    """Return a log prefix with the invoice ID if available."""
    inv_id = state.get("invoice_id", "")
    return "[%s] " % inv_id if inv_id else ""


def ingest_and_extract(state: TradeState) -> dict:
    """Parse PDF text into ExtractedShipmentData using GPT-4o."""
    ui = state.get("_ui")
    prefix = _inv_prefix(state)
    try:
        pdf_text = state["pdf_text"]
        if not config.OPENAI_API_KEY_CONFIGURED:
            if ui:
                ui.log_event(
                    "%sOPENAI_API_KEY missing - using mock extraction" % prefix,
                    agent="EXTRACT",
                    level="warning",
                )
            result = mock_extract(pdf_text)
            data, recovered_fields = _apply_extraction_backfills(
                result.model_dump(),
                pdf_text,
            )
            n_items = len(data.get("line_items", []))

            if ui and recovered_fields:
                ui.log_event(
                    "%sRecovered fields from invoice text: %s"
                    % (prefix, ", ".join(recovered_fields)),
                    agent="EXTRACT",
                    level="info",
                )
            if ui:
                ui.log_event(
                    "%sRipping PDF... extracted %d line items" % (prefix, n_items),
                    agent="EXTRACT",
                    level="success",
                )
            return {"extracted_data": data}
        prompt = (
            "You are a customs document extraction specialist. "
            "Extract ALL shipping data from this commercial invoice text. "
            "Be thorough — extract every field you can find, even if some are missing.\n\n"
            "--- INVOICE TEXT ---\n" + pdf_text
        )

        result = _invoke_structured(_get_llm(), ExtractedShipmentData, prompt, ui, "EXTRACT")
        data, recovered_fields = _apply_extraction_backfills(
            result.model_dump(),
            pdf_text,
        )
        n_items = len(data.get("line_items", []))

        if ui and recovered_fields:
            ui.log_event(
                "%sRecovered fields from invoice text: %s"
                % (prefix, ", ".join(recovered_fields)),
                agent="EXTRACT",
                level="info",
            )
        if ui:
            ui.log_event(
                "%sRipping PDF... extracted %d line items" % (prefix, n_items),
                agent="EXTRACT",
                level="success",
            )
        return {"extracted_data": data}

    except Exception as exc:
        logger.exception("ingest_and_extract failed")
        if ui:
            ui.log_event("%sExtraction failed: %s" % (prefix, exc), agent="EXTRACT", level="error")
        return {"extracted_data": {}, "processing_status": "ERROR"}


# ═══════════════════════════════════════════════════════════════════════════════
# Node 2 — Enrich line items with FAISS-matched HS codes
# ═══════════════════════════════════════════════════════════════════════════════
def classify_hs_codes(state: TradeState) -> dict:
    """Match each line item's description against the HS code vector store."""
    ui = state.get("_ui")
    try:
        data = dict(state["extracted_data"])
        line_items = data.get("line_items", [])
        vectorstore = _get_vectorstore()
        use_mock_classifier = vectorstore is None

        if use_mock_classifier and ui:
            ui.log_event(
                "FAISS unavailable - using mock HS classification",
                agent="HS_CLASSIFY",
                level="warning",
            )

        for item in line_items:
            description = item.get("description", "")
            if use_mock_classifier:
                matched_code, matched_desc, confidence = mock_hs_classify(description)
            else:
                matched_code, matched_desc, confidence = classify_hs_code(
                    description, vectorstore
                )

            conf = round(float(confidence), 4)
            item["hs_code_matched"] = matched_code
            item["hs_code_confidence"] = conf

            # Low confidence warning
            if conf < _HS_LOW_CONFIDENCE_THRESHOLD and ui:
                ui.log_event(
                    "Low confidence HS match for '%s' (%.2f) — manual review recommended"
                    % (description, conf),
                    agent="HS_CLASSIFY",
                    level="warning",
                )

            # Log mismatch between invoice HS code and FAISS result
            invoice_code = item.get("hs_code")
            if invoice_code and invoice_code != matched_code and ui:
                ui.log_event(
                    "HS mismatch for '%s': invoice=%s, FAISS=%s"
                    % (description, invoice_code, matched_code),
                    agent="HS_CLASSIFY",
                    level="warning",
                )

            if ui:
                ui.log_event(
                    "'%s' → %s (confidence: %.2f)" % (description, matched_code, conf),
                    agent="HS_CLASSIFY",
                    level="info",
                )

        enriched = {**data, "line_items": line_items}
        return {"hs_enriched_data": enriched}

    except Exception as exc:
        logger.exception("classify_hs_codes failed")
        if ui:
            ui.log_event("HS classification failed: %s" % exc, agent="HS_CLASSIFY", level="error")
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

        n_rules = rules_text.count("\n")
        if ui:
            ui.log_event(
                "Checking %d rules..." % n_rules,
                agent="COMPLIANCE",
                level="info",
            )

        if not config.OPENAI_API_KEY_CONFIGURED:
            if ui:
                ui.log_event(
                    "OPENAI_API_KEY missing - using mock compliance checks",
                    agent="COMPLIANCE",
                    level="warning",
                )
            result = mock_compliance(enriched_data)
            issues = _filter_compliance_issues(enriched_data, list(result.issues))
            is_compliant = not issues

            status = "COMPLIANT" if is_compliant else "NON_COMPLIANT"
            level = "success" if is_compliant else "warning"
            if ui:
                ui.log_event(
                    "Result: %s - %d issue(s) found" % (status, len(issues)),
                    agent="COMPLIANCE",
                    level=level,
                )

            return {
                "is_compliant": is_compliant,
                "missing_info_requests": issues,
                "processing_status": status,
            }

        prompt = (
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
            "correct - the matched code is advisory only. Do NOT flag HS code "
            "mismatches or low confidence as violations. Only flag if hs_code is "
            "completely missing or not a valid 6-digit number.\n"
            "3. SPECIAL PERMITS: Only flag if the cargo is clearly a restricted or "
            "controlled item (alcohol, firearms, chemicals, pharmaceuticals). "
            "Ordinary goods like textiles, rice, or steel do not need special permits.\n"
            "4. CONTACT DETAILS: Contact email addresses are optional for this demo. "
            "Do NOT flag missing shipper or consignee email addresses as violations. "
            "Also do NOT flag missing contact phone numbers when the company name "
            "and address are already present and the invoice still clearly identifies "
            "each party.\n"
            "5. COUNTRY OF ORIGIN: If a single-origin shipment omits "
            "'country_of_origin' but the shipper country clearly indicates the cargo "
            "origin and there is no conflicting evidence, accept the shipper country "
            "as sufficient.\n"
            "6. CONDITIONAL DOCUMENTS: Apply conditional document rules "
            "conservatively. Only require a conditional certificate when the cargo "
            "clearly and unambiguously falls into that category. Packaged dry staple "
            "goods such as bagged basmati rice do not automatically require a "
            "phytosanitary certificate for this demo unless the invoice explicitly "
            "mentions that requirement.\n"
            "7. Only flag issues that are GENUINE violations of the customs rules "
            "provided. If all required fields are present and values are within "
            "limits, set is_compliant=True and issues=[].\n\n"
            "--- SHIPMENT DATA ---\n" + json.dumps(enriched_data, indent=2) + "\n\n"
            "--- CUSTOMS RULES ---\n" + rules_text
        )

        result = _invoke_structured(_get_llm(), ComplianceResult, prompt, ui, "COMPLIANCE")
        issues = _filter_compliance_issues(enriched_data, list(result.issues))
        is_compliant = not issues

        status = "COMPLIANT" if is_compliant else "NON_COMPLIANT"
        level = "success" if is_compliant else "warning"
        if ui:
            ui.log_event(
                "Result: %s - %d issue(s) found" % (status, len(issues)),
                agent="COMPLIANCE",
                level=level,
            )

        return {
            "is_compliant": is_compliant,
            "missing_info_requests": issues,
            "processing_status": status,
        }

    except Exception as exc:
        logger.exception("validate_compliance failed")
        if ui:
            ui.log_event("Compliance check failed: %s" % exc, agent="COMPLIANCE", level="error")
        return {"is_compliant": False, "missing_info_requests": [], "processing_status": "ERROR"}


# ═══════════════════════════════════════════════════════════════════════════════
# Node 4 — Send follow-up email when compliance fails
# ═══════════════════════════════════════════════════════════════════════════════
def self_heal_email(state: TradeState) -> dict:
    """Format issues and email the sender asking for corrections."""
    ui = state.get("_ui")
    try:
        issues = state.get("missing_info_requests", [])
        sender = _normalize_sender_email(state.get("sender_email", ""))
        message_id = state.get("message_id", "")
        references = state.get("thread_references", "") or message_id
        demo = state.get("demo_mode", False)
        virtual_delivery = _is_non_deliverable_sender(sender)
        count = state.get("follow_up_count", 0) + 1

        # Reject if max follow-ups exceeded
        if count > _MAX_FOLLOW_UPS:
            if ui:
                ui.log_event(
                    "Max follow-up attempts reached. Escalating to manual review.",
                    agent="SELF_HEAL",
                    level="error",
                )
            return {
                "follow_up_count": count,
                "processing_status": "REJECTED",
            }

        body = format_follow_up_email(
            issues,
            invoice_id=state.get("invoice_id", ""),
            source_filename=state.get("source_filename", ""),
        )
        follow_up_message_id = ""

        if demo or virtual_delivery:
            follow_up_message_id = "<demo-follow-up-%s@tradesync.local>" % uuid.uuid4()
            if ui:
                ui.log_event(
                    "[%s] Would send follow-up to %s (attempt #%d) - skipping SMTP"
                    % ("DEMO" if demo else "VIRTUAL", sender, count),
                    agent="SELF_HEAL",
                    level="warning",
                )
        else:
            follow_up_subject = "Re: Shipment Documentation - Action Required"
            inv_id = state.get("invoice_id", "")
            if inv_id:
                follow_up_subject = "Re: Shipment Documentation - %s" % inv_id

            follow_up_message_id = send_reply(
                to=sender,
                subject=follow_up_subject,
                body=body,
                in_reply_to=message_id,
                references=references,
            )
            if not follow_up_message_id:
                if ui:
                    ui.log_event(
                        "Follow-up email failed for %s" % sender,
                        agent="SELF_HEAL",
                        level="error",
                    )
                return {
                    "follow_up_count": state.get("follow_up_count", 0),
                    "processing_status": "ERROR",
                }
            if ui:
                ui.log_event(
                    "Follow-up email sent to %s (attempt #%d)" % (sender, count),
                    agent="SELF_HEAL",
                    level="info",
                )

        updated_references = " ".join(
            part for part in [references, follow_up_message_id] if part
        ).strip()

        return {
            "follow_up_count": count,
            "processing_status": "FOLLOW_UP_SENT",
            "thread_reference_id": follow_up_message_id,
            "thread_references": updated_references,
        }

    except Exception as exc:
        logger.exception("self_heal_email failed")
        if ui:
            ui.log_event("Email send failed: %s" % exc, agent="SELF_HEAL", level="error")
        return {
            "follow_up_count": state.get("follow_up_count", 0),
            "processing_status": "ERROR",
        }


# ═══════════════════════════════════════════════════════════════════════════════
# Node 5 — Build payload and POST to DP World mock API
# ═══════════════════════════════════════════════════════════════════════════════
def push_to_ledger(state: TradeState) -> dict:
    """Construct BookingPayload and push to the DP World Cargoes API."""
    ui = state.get("_ui")
    try:
        enriched = state["hs_enriched_data"]

        booking_ref = _generate_booking_reference()
        audit_id = str(uuid.uuid4())
        clearance_ts = datetime.now(timezone.utc).isoformat()

        invoice_id = state.get("invoice_id", "")

        payload = BookingPayload(
            booking_reference=booking_ref,
            invoice_id=invoice_id,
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
                "Payload prepared for DP World API - ref: %s" % booking_ref,
                agent="PUSH",
                level="info",
            )

        # POST to mock API with retry
        resp = _post_with_retry(payload_dict, ui)
        if not resp:
            sender = _normalize_sender_email(state.get("sender_email", ""))
            inbound_message_id = state.get("message_id", "")
            references = state.get("thread_references", "") or inbound_message_id
            demo_mode = state.get("demo_mode", False)
            virtual_delivery = _is_non_deliverable_sender(sender)

            offline_reference = "DPW-OFFLINE-%s" % uuid.uuid4().hex[:8].upper()
            confirmation_message = (
                "Booking accepted locally; DP World mock API is currently unavailable. "
                "The request has been queued for sync."
            )

            approval_message_id = ""
            approval_sent_at = ""
            if sender:
                if demo_mode or virtual_delivery:
                    approval_message_id = "<demo-approval-%s@tradesync.local>" % uuid.uuid4()
                    approval_sent_at = datetime.now(timezone.utc).isoformat()
                    if ui:
                        ui.log_event(
                            "[%s] Mock API offline fallback active for %s"
                            % ("DEMO" if demo_mode else "VIRTUAL", sender),
                            agent="PUSH",
                            level="warning",
                        )
                else:
                    approval_body = format_approval_email(
                        booking_reference=booking_ref,
                        dpworld_message=confirmation_message,
                        dpworld_reference=offline_reference,
                        cargo_lines=payload_dict.get("cargo_lines", []),
                        invoice_id=state.get("invoice_id", ""),
                        source_filename=state.get("source_filename", ""),
                    )
                    approval_subject = "Re: Shipment Approved - Booking %s" % booking_ref
                    if invoice_id:
                        approval_subject = "Re: [%s] Shipment Approved - Booking %s" % (invoice_id, booking_ref)
                    approval_message_id = send_reply(
                        to=sender,
                        subject=approval_subject,
                        body=approval_body,
                        in_reply_to=inbound_message_id,
                        references=references,
                    ) or ""
                    if approval_message_id:
                        approval_sent_at = datetime.now(timezone.utc).isoformat()

            updated_references = " ".join(
                part for part in [references, approval_message_id] if part
            ).strip()

            if ui:
                ui.log_event(
                    "Mock API unavailable; marked booking as locally accepted (%s)"
                    % offline_reference,
                    agent="PUSH",
                    level="warning",
                )
                ui.show_payload(payload_dict)

            return {
                "final_payload": payload_dict,
                "processing_status": "COMPLETED",
                "thread_reference_id": approval_message_id,
                "thread_references": updated_references,
                "approval_confirmation_message_id": approval_message_id,
                "approval_confirmation_sent_at": approval_sent_at,
                "approval_dpworld_reference": offline_reference,
            }

        response_json = resp.json()
        sender = _normalize_sender_email(state.get("sender_email", ""))
        inbound_message_id = state.get("message_id", "")
        references = state.get("thread_references", "") or inbound_message_id
        demo_mode = state.get("demo_mode", False)
        virtual_delivery = _is_non_deliverable_sender(sender)

        approval_message_id = ""
        approval_sent_at = ""
        dpworld_reference = str(response_json.get("dpworld_reference", "") or "").strip()
        confirmation_message = str(
            response_json.get("message", "Booking received and queued for terminal processing")
            or ""
        ).strip()

        if sender:
            if demo_mode or virtual_delivery:
                approval_message_id = "<demo-approval-%s@tradesync.local>" % uuid.uuid4()
                approval_sent_at = datetime.now(timezone.utc).isoformat()
                if ui:
                    ui.log_event(
                        "[%s] Would send approval email to %s - skipping SMTP"
                        % ("DEMO" if demo_mode else "VIRTUAL", sender),
                        agent="PUSH",
                        level="info",
                    )
            else:
                approval_body = format_approval_email(
                    booking_reference=booking_ref,
                    dpworld_message=confirmation_message,
                    dpworld_reference=dpworld_reference,
                    cargo_lines=payload_dict.get("cargo_lines", []),
                    invoice_id=state.get("invoice_id", ""),
                    source_filename=state.get("source_filename", ""),
                )
                approval_subject = "Re: Shipment Approved - Booking %s" % booking_ref
                inv_id = state.get("invoice_id", "")
                if inv_id:
                    approval_subject = "Re: [%s] Shipment Approved - Booking %s" % (inv_id, booking_ref)
                approval_message_id = send_reply(
                    to=sender,
                    subject=approval_subject,
                    body=approval_body,
                    in_reply_to=inbound_message_id,
                    references=references,
                ) or ""
                if approval_message_id:
                    approval_sent_at = datetime.now(timezone.utc).isoformat()
                    if ui:
                        ui.log_event(
                            "Approval email sent to %s" % sender,
                            agent="PUSH",
                            level="info",
                        )
                elif ui:
                    ui.log_event(
                        "Booking succeeded but approval email failed for %s" % sender,
                        agent="PUSH",
                        level="warning",
                    )

        updated_references = " ".join(
            part for part in [references, approval_message_id] if part
        ).strip()

        if ui:
            ui.log_event(
                "API response: %d - %s" % (resp.status_code, confirmation_message),
                agent="PUSH",
                level="success",
            )
            ui.show_payload(payload_dict)

        return {
            "final_payload": payload_dict,
            "processing_status": "COMPLETED",
            "thread_reference_id": approval_message_id,
            "thread_references": updated_references,
            "approval_confirmation_message_id": approval_message_id,
            "approval_confirmation_sent_at": approval_sent_at,
            "approval_dpworld_reference": dpworld_reference,
        }

    except Exception as exc:
        logger.exception("push_to_ledger failed")
        if ui:
            ui.log_event("API push failed: %s" % exc, agent="PUSH", level="error")
        return {"final_payload": {}, "processing_status": "ERROR"}


def _post_with_retry(payload_dict: Dict[str, Any], ui: Any = None) -> "Optional[httpx.Response]":
    """POST to mock API with one retry on timeout.

    For hard connection failures (e.g. connection refused), fallback immediately
    so user-facing flows do not wait on a retry that cannot succeed.
    """
    for attempt in range(1, 3):
        try:
            with httpx.Client(timeout=_API_TIMEOUT) as client:
                resp = client.post(config.MOCK_API_URL, json=payload_dict)
                resp.raise_for_status()
                return resp
        except httpx.ConnectError as exc:
            logger.warning("API POST connection failed: %s", exc)
            if ui:
                ui.log_event(
                    "API unreachable, using offline fallback.",
                    agent="PUSH",
                    level="warning",
                )
            return None
        except httpx.TimeoutException as exc:
            if attempt == 1:
                if ui:
                    ui.log_event(
                        "API timeout, retrying...",
                        agent="PUSH",
                        level="warning",
                    )
                logger.warning("API POST attempt 1 failed: %s", exc)
            else:
                logger.error("API POST attempt 2 failed: %s", exc)
                if ui:
                    ui.log_event(
                        "API unreachable after retry: %s" % exc,
                        agent="PUSH",
                        level="error",
                    )
    return None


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
def _build_graph(entry_point: str = "ingest_and_extract") -> StateGraph:
    """Assemble the 5-node LangGraph pipeline with conditional compliance routing."""
    graph = StateGraph(TradeState)

    graph.add_node("ingest_and_extract", ingest_and_extract)
    graph.add_node("classify_hs_codes", classify_hs_codes)
    graph.add_node("validate_compliance", validate_compliance)
    graph.add_node("self_heal_email", self_heal_email)
    graph.add_node("push_to_ledger", push_to_ledger)

    graph.set_entry_point(entry_point)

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


# Compile reusable variants for full runs and reply resumptions.
pipeline = _build_graph("ingest_and_extract").compile()
pipeline_from_classify = _build_graph("classify_hs_codes").compile()
pipeline_from_validate = _build_graph("validate_compliance").compile()


# ═══════════════════════════════════════════════════════════════════════════════
# Public entry point
# ═══════════════════════════════════════════════════════════════════════════════
def run_pipeline(
    pdf_text: str,
    sender_email: str,
    message_id: str,
    terminal_ui: Any,
    demo_mode: bool = False,
    state_overrides: Optional[Dict[str, Any]] = None,
    resume_from: str = "ingest_and_extract",
    invoice_id: str = "",
    source_filename: str = "",
) -> Dict[str, Any]:
    """Run the full TradeSync pipeline and return the final state."""
    initial_state = {
        "raw_email_body": "",
        "sender_email": sender_email,
        "message_id": message_id,
        "invoice_id": invoice_id,
        "source_filename": source_filename,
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

    if state_overrides:
        initial_state.update(state_overrides)

    prefix = "[%s] " % invoice_id if invoice_id else ""
    terminal_ui.log_event("%sPipeline started" % prefix, agent="EXTRACT", level="info")

    selected_pipeline = {
        "ingest_and_extract": pipeline,
        "classify_hs_codes": pipeline_from_classify,
        "validate_compliance": pipeline_from_validate,
    }.get(resume_from, pipeline)

    result = selected_pipeline.invoke(initial_state)
    return result
