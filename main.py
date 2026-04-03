"""
TradeSync AI — Entry Point

Usage:
    python main.py              # Real IMAP polling mode with Rich UI
    python main.py --demo       # Demo mode (sample invoices, no email)
    python main.py --demo --no-ui   # Demo mode with plain print logging
"""

import argparse
import logging
import re
import sys
import time
from pathlib import Path
from typing import Optional

import config
from email_client import format_missing_pdf_email, format_multi_invoice_summary_email, send_reply
from graph_orchestrator import generate_invoice_id, run_pipeline
from reply_parser import apply_reply_corrections
from terminal_ui import TerminalUI
from thread_store import (
    get_thread_by_id,
    get_thread_for_message,
    list_threads,
    register_incoming_message,
    update_thread_after_pipeline,
)
from tools_and_rag import build_faiss_index, extract_pdf_text

logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────
_BASE_DIR = Path(__file__).resolve().parent
_SAMPLE_INVOICES_DIR = _BASE_DIR / "data" / "sample_invoices"
_TERMINAL_PROCESSING_STATUSES = {"COMPLETED", "FOLLOW_UP_SENT", "REJECTED", "ERROR"}
_MISSING_PDF_ISSUE = "Please attach the commercial invoice as a PDF file."
_MESSAGE_ID_PATTERN = re.compile(r"<[^<>]+>")

BANNER = r"""
████████╗██████╗  █████╗ ██████╗ ███████╗███████╗██╗   ██╗███╗   ██╗ ██████╗
╚══██╔══╝██╔══██╗██╔══██╗██╔══██╗██╔════╝██╔════╝╚██╗ ██╔╝████╗  ██║██╔════╝
   ██║   ██████╔╝███████║██║  ██║█████╗  ███████╗ ╚████╔╝ ██╔██╗ ██║██║
   ██║   ██╔══██╗██╔══██║██║  ██║██╔══╝  ╚════██║  ╚██╔╝  ██║╚██╗██║██║
   ██║   ██║  ██║██║  ██║██████╔╝███████╗███████║   ██║   ██║ ╚████║╚██████╗
   ╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝╚═════╝ ╚══════╝╚══════╝   ╚═╝   ╚═╝  ╚═══╝ ╚═════╝
                  Autonomous Pre-Clearance Firewall v1.0
"""


# ═══════════════════════════════════════════════════════════════════════════════
# Plain-text UI for --no-ui mode
# ═══════════════════════════════════════════════════════════════════════════════

class _EmojiPlainUI:
    """Legacy emoji UI kept only as a compatibility fallback for older logs."""

    _ICONS = {
        "EXTRACT": "📄", "HS_CLASSIFY": "🔍", "COMPLIANCE": "⚖️",
        "SELF_HEAL": "📤", "PUSH": "🚀",
    }

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def log_event(self, message: str, agent: str = "EXTRACT", level: str = "info") -> None:
        icon = self._ICONS.get(agent, "ℹ️")
        tag = "[%s]" % level.upper() if level != "info" else ""
        print("  %s [%s] %s %s" % (icon, agent, tag, message))

    def add_email(self, sender: str, subject: str, status: str = "received") -> None:
        print("  📥 [EMAIL] %s — %s (%s)" % (sender, subject, status))

    def update_email_status(self, sender: str, new_status: str) -> None:
        print("  📋 [STATUS] %s → %s" % (sender, new_status))

    def show_payload(self, payload: dict) -> None:
        import json
        print("  📦 [PAYLOAD]")
        text = json.dumps(payload, indent=2, default=str)
        for line in text.split("\n")[:20]:
            print("     %s" % line)
        if text.count("\n") > 20:
            print("     ...")


class PlainUI:
    """ASCII-safe no-UI logger for Windows terminals without emoji support."""

    _ICONS = {
        "EXTRACT": "[EXTRACT]",
        "HS_CLASSIFY": "[HS]",
        "COMPLIANCE": "[RULES]",
        "SELF_HEAL": "[EMAIL]",
        "PUSH": "[PUSH]",
    }

    def log_event(self, message: str, agent: str = "EXTRACT", level: str = "info") -> None:
        icon = self._ICONS.get(agent, "[INFO]")
        tag = "[%s]" % level.upper() if level != "info" else ""
        safe_message = (
            message.replace("\u2192", "->")
            .replace("\u2014", "-")
            .replace("\u2026", "...")
            .replace("\u00b0", " deg ")
        )
        print("  %s [%s] %s %s" % (icon, agent, tag, safe_message))

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def add_email(self, sender: str, subject: str, status: str = "received") -> None:
        print("  [EMAIL] %s - %s (%s)" % (sender, subject, status))

    def update_email_status(self, sender: str, new_status: str) -> None:
        print("  [STATUS] %s -> %s" % (sender, new_status))

    def show_payload(self, payload: dict) -> None:
        import json

        print("  [PAYLOAD]")
        text = json.dumps(payload, indent=2, default=str)
        for line in text.split("\n")[:20]:
            print("     %s" % line)
        if text.count("\n") > 20:
            print("     ...")


def _compose_pipeline_text(previous_text: str, current_text: str, is_reply: bool) -> str:
    """Merge prior invoice context with reply-only corrections."""
    previous = (previous_text or "").strip()
    current = (current_text or "").strip()

    if not is_reply or not previous:
        return current or previous
    if not current:
        return previous
    if current == previous or current in previous:
        return previous

    return previous + "\n\nADDITIONAL EMAIL REPLY CONTEXT:\n" + current


def _get_demo_invoice_paths() -> list[Path]:
    """Return the preferred set of demo invoices.

    When Windows/OneDrive blocks in-place overwrites, generate_invoices.py
    writes `*.generated.pdf` files. Prefer those over the older originals.
    """
    preferred_stems = [
        "invoice_valid",
        "invoice_missing_hs",
        "invoice_overweight",
    ]
    selected: list[Path] = []

    for stem in preferred_stems:
        generated = _SAMPLE_INVOICES_DIR / f"{stem}.generated.pdf"
        original = _SAMPLE_INVOICES_DIR / f"{stem}.pdf"
        if generated.is_file():
            selected.append(generated)
        elif original.is_file():
            selected.append(original)

    if selected:
        return selected

    return sorted(_SAMPLE_INVOICES_DIR.glob("*.pdf"))


def _acknowledge_processed_email(
    incoming,
    ui: "Union[TerminalUI, PlainUI]",
    level: str = "info",
) -> bool:
    """Mark an IMAP email as seen after a terminal handling outcome."""
    from email_client import mark_email_seen

    if not incoming.imap_uid:
        return False

    acknowledged = mark_email_seen(incoming.imap_uid)
    if not acknowledged:
        ui.log_event(
            "Processed email but IMAP acknowledgement failed; it may retry.",
            agent="EXTRACT",
            level="warning",
        )
        return False

    ui.log_event(
        "IMAP acknowledgement recorded for processed email.",
        agent="EXTRACT",
        level=level,
    )
    return True


def _can_use_body_only_reply(
    prior_thread: Optional[dict],
    has_pdf_attachment: bool,
    body_text: str,
) -> bool:
    """Allow body-only processing whenever meaningful text is present."""
    _ = prior_thread  # Kept for backward-compatible call sites.
    return bool(not has_pdf_attachment and body_text.strip())


def _should_request_invoice_pdf(
    prior_thread: Optional[dict],
    has_pdf_attachment: bool,
    body_text: str,
) -> bool:
    """Only request a PDF when both attachment and usable body text are absent."""
    return bool(not prior_thread and not has_pdf_attachment and not body_text.strip())


def _extract_message_ids(raw_value: Optional[str]) -> list[str]:
    """Extract RFC822 Message-IDs from header values like In-Reply-To/References."""
    value = str(raw_value or "")
    matches = _MESSAGE_ID_PATTERN.findall(value)
    if matches:
        return [item.strip() for item in matches if item.strip()]

    normalized = value.strip()
    if normalized.startswith("<") and normalized.endswith(">"):
        return [normalized]
    return []


def _resolve_prior_thread(
    incoming,
    has_pdf_attachment: bool,
    body_text: str,
) -> Optional[dict]:
    """Resolve the prior thread from reply headers with sender-based fallback."""
    candidate_ids: list[str] = []
    candidate_ids.extend(_extract_message_ids(getattr(incoming, "in_reply_to", None)))
    candidate_ids.extend(_extract_message_ids(getattr(incoming, "references", None)))

    seen: set[str] = set()
    for message_id in reversed(candidate_ids):
        if message_id in seen:
            continue
        seen.add(message_id)
        thread = get_thread_for_message(message_id)
        if thread:
            return thread

    # If reply headers are missing, recover by sender when a follow-up is pending.
    if not has_pdf_attachment and body_text.strip():
        sender_matches = list_threads(
            limit=25,
            status="FOLLOW_UP_SENT",
            sender_email=getattr(incoming, "sender", ""),
        )
        for match in sender_matches:
            thread_id = str(match.get("thread_id", "") or "")
            if not thread_id:
                continue
            thread = get_thread_by_id(thread_id)
            if thread:
                return thread

    return None


def _resolve_reply_reference(incoming, prior_thread: Optional[dict]) -> str:
    """Pick the best in-reply-to reference for thread-store linkage."""
    candidate_ids = []
    candidate_ids.extend(_extract_message_ids(getattr(incoming, "in_reply_to", None)))
    candidate_ids.extend(_extract_message_ids(getattr(incoming, "references", None)))
    if candidate_ids:
        return candidate_ids[-1]

    if prior_thread:
        return str(
            prior_thread.get("latest_message_id")
            or prior_thread.get("last_follow_up_message_id")
            or ""
        )
    return ""


def _send_missing_pdf_follow_up(
    incoming,
    thread_record: dict,
    ui: "Union[TerminalUI, PlainUI]",
    demo_mode: bool = False,
) -> bool:
    """Reply asking the sender to attach the commercial invoice as a PDF."""
    references = thread_record.get("thread_references", "") or incoming.message_id
    follow_up_count = int(thread_record.get("follow_up_count", 0) or 0) + 1

    if demo_mode:
        follow_up_message_id = "<demo-missing-pdf@tradesync.local>"
        ui.log_event(
            "[DEMO] Would request invoice PDF from %s" % incoming.sender,
            agent="SELF_HEAL",
            level="warning",
        )
    else:
        follow_up_message_id = send_reply(
            to=incoming.sender,
            subject=incoming.subject or "Invoice PDF attachment required",
            body=format_missing_pdf_email(),
            in_reply_to=incoming.message_id,
            references=references,
        )
        if not follow_up_message_id:
            ui.log_event(
                "Invoice PDF request failed for %s" % incoming.sender,
                agent="SELF_HEAL",
                level="error",
            )
            return False
        ui.log_event(
            "Requested invoice PDF from %s" % incoming.sender,
            agent="SELF_HEAL",
            level="warning",
        )

    updated_references = " ".join(
        part for part in [references, follow_up_message_id] if part
    ).strip()
    update_thread_after_pipeline(
        thread_id=thread_record["thread_id"],
        result={
            "processing_status": "FOLLOW_UP_SENT",
            "follow_up_count": follow_up_count,
            "missing_info_requests": [_MISSING_PDF_ISSUE],
            "thread_reference_id": follow_up_message_id,
            "thread_references": updated_references,
            "final_payload": {},
        },
        effective_text="",
    )
    return True


# ═══════════════════════════════════════════════════════════════════════════════
# Demo mode — process sample invoices without email
# ═══════════════════════════════════════════════════════════════════════════════

def _run_demo(ui: "Union[TerminalUI, PlainUI]") -> None:
    """Process all sample invoices from data/sample_invoices/ sequentially."""
    pdf_files = _get_demo_invoice_paths()
    if not pdf_files:
        ui.log_event("No sample invoices found in data/sample_invoices/", agent="EXTRACT", level="error")
        return

    ui.log_event("Demo mode — found %d sample invoice(s)" % len(pdf_files), agent="EXTRACT", level="info")

    for i, pdf_path in enumerate(pdf_files):
        sender = "demo-sender-%d@example.com" % (i + 1)
        subject = "Invoice %s" % pdf_path.stem
        message_id = "<demo-%d@tradesync.local>" % (i + 1)

        ui.add_email(sender, subject, "received")
        ui.log_event("New email received: %s" % pdf_path.name, agent="EXTRACT", level="info")

        # Check file exists
        if not pdf_path.is_file():
            ui.log_event("PDF file not found: %s — skipping" % pdf_path, agent="EXTRACT", level="error")
            ui.update_email_status(sender, "failed")
            continue

        # Extract text
        pdf_text = extract_pdf_text(str(pdf_path))
        if not pdf_text or not pdf_text.strip():
            ui.log_event(
                "Empty or corrupt PDF: %s — skipping" % pdf_path.name,
                agent="EXTRACT",
                level="error",
            )
            ui.update_email_status(sender, "failed")
            continue

        ui.update_email_status(sender, "processing")

        try:
            result = run_pipeline(
                pdf_text=pdf_text,
                sender_email=sender,
                message_id=message_id,
                terminal_ui=ui,
                demo_mode=True,
            )

            status = result.get("processing_status", "UNKNOWN")
            if status == "COMPLETED":
                ui.update_email_status(sender, "approved")
            elif status == "FOLLOW_UP_SENT":
                ui.update_email_status(sender, "clarification")
            elif status == "REJECTED":
                ui.update_email_status(sender, "failed")
            else:
                ui.update_email_status(sender, "failed")

        except Exception as exc:
            logger.exception("Pipeline failed for %s", pdf_path.name)
            ui.log_event("Pipeline error: %s" % exc, agent="EXTRACT", level="error")
            ui.update_email_status(sender, "failed")

        # Pause between invoices for visual clarity
        if i < len(pdf_files) - 1:
            time.sleep(5)

    ui.log_event("Demo complete — all invoices processed", agent="PUSH", level="success")

    # Hold display so user can review results — let KeyboardInterrupt propagate
    while True:
        time.sleep(1)


# ═══════════════════════════════════════════════════════════════════════════════
# Real IMAP polling mode
# ═══════════════════════════════════════════════════════════════════════════════

def _run_polling(ui: "Union[TerminalUI, PlainUI]") -> None:
    """Poll inbox and process emails in a loop."""
    from email_client import poll_inbox  # deferred so demo mode works without creds

    ui.log_event(
        "IMAP polling started - checking every %ds" % config.POLL_INTERVAL_SECONDS,
        agent="EXTRACT",
        level="info",
    )
    idle_notice_shown = False

    while True:
        try:
            emails = poll_inbox()
        except Exception as exc:
            logger.exception("IMAP connection failed")
            ui.log_event("IMAP error: %s - retrying in 30s" % exc, agent="EXTRACT", level="error")
            time.sleep(30)
            continue

        if not emails:
            if not idle_notice_shown:
                ui.log_event(
                    "No unread invoice/reply candidates found - waiting for new mail.",
                    agent="EXTRACT",
                    level="info",
                )
                idle_notice_shown = True
            time.sleep(config.POLL_INTERVAL_SECONDS)
            continue

        idle_notice_shown = False
        for incoming in emails:
            ui.add_email(incoming.sender, incoming.subject, "received")
            ui.update_email_status(incoming.sender, "processing")
            resume_from = "ingest_and_extract"

            already_processed = get_thread_for_message(incoming.message_id)
            if (
                already_processed
                and already_processed.get("latest_incoming_message_id") == incoming.message_id
                and already_processed.get("latest_processing_status")
                in _TERMINAL_PROCESSING_STATUSES
            ):
                ui.log_event(
                    "Duplicate unseen delivery detected for an already processed message - skipping.",
                    agent="EXTRACT",
                    level="warning",
                )
                _acknowledge_processed_email(incoming, ui, level="warning")
                ui.update_email_status(incoming.sender, "already_processed")
                continue

            body_text = incoming.body.strip()
            has_pdf_attachment = bool(incoming.pdf_paths)
            prior_thread = _resolve_prior_thread(incoming, has_pdf_attachment, body_text)
            resolved_in_reply_to = _resolve_reply_reference(incoming, prior_thread)
            is_reply = bool(resolved_in_reply_to or getattr(incoming, "references", ""))

            if is_reply:
                message = (
                    "Reply received from %s - loading prior thread state"
                    if prior_thread
                    else "Reply received from %s - no prior thread found, treating as fresh input"
                )
                ui.log_event(
                    message % incoming.sender,
                    agent="EXTRACT",
                    level="info" if prior_thread else "warning",
                )

            if _should_request_invoice_pdf(prior_thread, has_pdf_attachment, body_text):
                ui.log_event(
                    "Relevant email arrived without a PDF attachment - requesting invoice PDF.",
                    agent="EXTRACT",
                    level="warning",
                )
                thread_record = register_incoming_message(
                    sender_email=incoming.sender,
                    subject=incoming.subject,
                    message_id=incoming.message_id,
                    in_reply_to=resolved_in_reply_to,
                    body_text=body_text,
                    effective_text="",
                )
                if _send_missing_pdf_follow_up(incoming, thread_record, ui):
                    ui.update_email_status(incoming.sender, "clarification")
                    _acknowledge_processed_email(incoming, ui)
                else:
                    ui.update_email_status(incoming.sender, "failed")
                    _acknowledge_processed_email(incoming, ui, level="warning")
                continue

            # ── Multi-PDF: process each PDF independently ──────────────
            if has_pdf_attachment and len(incoming.pdf_paths) > 1:
                ui.log_event(
                    "Email contains %d PDF attachments — processing each independently"
                    % len(incoming.pdf_paths),
                    agent="EXTRACT",
                    level="info",
                )
                invoice_results = []
                for pdf_index, pdf_path in enumerate(incoming.pdf_paths):
                    source_filename = Path(pdf_path).name
                    invoice_id = generate_invoice_id()
                    prefix = "[%s] " % invoice_id

                    if not Path(pdf_path).is_file():
                        ui.log_event(
                            "%sPDF file not found: %s - skipping" % (prefix, pdf_path),
                            agent="EXTRACT",
                            level="error",
                        )
                        invoice_results.append({
                            "invoice_id": invoice_id,
                            "source_filename": source_filename,
                            "status": "ERROR",
                            "issues": [],
                            "booking_reference": "",
                        })
                        continue

                    text = extract_pdf_text(pdf_path)
                    if not text or not text.strip():
                        ui.log_event(
                            "%sEmpty or corrupt PDF: %s - skipping" % (prefix, source_filename),
                            agent="EXTRACT",
                            level="error",
                        )
                        invoice_results.append({
                            "invoice_id": invoice_id,
                            "source_filename": source_filename,
                            "status": "ERROR",
                            "issues": [],
                            "booking_reference": "",
                        })
                        continue

                    pdf_text = text.strip()
                    if is_reply and body_text:
                        pdf_text = pdf_text + "\n\nADDITIONAL EMAIL REPLY CONTEXT:\n" + body_text

                    thread_record = register_incoming_message(
                        sender_email=incoming.sender,
                        subject=incoming.subject,
                        message_id=incoming.message_id + (".%d" % (pdf_index + 1)),
                        in_reply_to=resolved_in_reply_to,
                        body_text=body_text,
                        effective_text=pdf_text,
                        invoice_id=invoice_id,
                        source_filename=source_filename,
                    )

                    ui.log_event(
                        "%sProcessing PDF %d/%d: %s"
                        % (prefix, pdf_index + 1, len(incoming.pdf_paths), source_filename),
                        agent="EXTRACT",
                        level="info",
                    )

                    try:
                        result = run_pipeline(
                            pdf_text=pdf_text,
                            sender_email=incoming.sender,
                            message_id=incoming.message_id,
                            terminal_ui=ui,
                            invoice_id=invoice_id,
                            source_filename=source_filename,
                        )

                        update_thread_after_pipeline(
                            thread_id=thread_record["thread_id"],
                            result=result,
                            effective_text=pdf_text,
                        )

                        status = result.get("processing_status", "ERROR")
                        booking_ref = ""
                        final_payload = result.get("final_payload", {})
                        if isinstance(final_payload, dict):
                            booking_ref = final_payload.get("booking_reference", "")

                        invoice_results.append({
                            "invoice_id": invoice_id,
                            "source_filename": source_filename,
                            "status": status,
                            "issues": list(result.get("missing_info_requests", [])),
                            "booking_reference": booking_ref,
                        })

                    except Exception as exc:
                        logger.exception(
                            "Pipeline failed for %s from %s", source_filename, incoming.sender
                        )
                        ui.log_event(
                            "%sPipeline error: %s" % (prefix, exc),
                            agent="EXTRACT",
                            level="error",
                        )
                        invoice_results.append({
                            "invoice_id": invoice_id,
                            "source_filename": source_filename,
                            "status": "ERROR",
                            "issues": [],
                            "booking_reference": "",
                        })

                # Send one consolidated reply for all invoices
                summary_body = format_multi_invoice_summary_email(invoice_results)
                send_reply(
                    to=incoming.sender,
                    subject=incoming.subject or "Invoice Processing Summary",
                    body=summary_body,
                    in_reply_to=incoming.message_id,
                    references=incoming.message_id,
                )

                # Determine overall email status for UI
                statuses = {r["status"] for r in invoice_results}
                if statuses == {"COMPLETED"}:
                    ui.update_email_status(incoming.sender, "approved")
                elif "FOLLOW_UP_SENT" in statuses:
                    ui.update_email_status(incoming.sender, "clarification")
                elif statuses == {"ERROR"} or statuses == {"REJECTED"}:
                    ui.update_email_status(incoming.sender, "failed")
                else:
                    ui.update_email_status(incoming.sender, "processing")

                _acknowledge_processed_email(incoming, ui)
                continue

            # ── Single-PDF or reply-only path ─────────────────────────
            attachment_texts = []
            invoice_id = ""
            source_filename = ""
            for pdf_path in incoming.pdf_paths:
                if not Path(pdf_path).is_file():
                    ui.log_event(
                        "PDF file not found: %s - skipping attachment" % pdf_path,
                        agent="EXTRACT",
                        level="error",
                    )
                    continue
                text = extract_pdf_text(pdf_path)
                if text and text.strip():
                    attachment_texts.append(text.strip())
                    if not source_filename:
                        source_filename = Path(pdf_path).name

            if attachment_texts:
                invoice_id = generate_invoice_id()

            pdf_text = "\n\n".join(attachment_texts).strip()

            if pdf_text and is_reply and body_text:
                pdf_text = pdf_text + "\n\nADDITIONAL EMAIL REPLY CONTEXT:\n" + body_text

            if not pdf_text:
                if _can_use_body_only_reply(prior_thread, has_pdf_attachment, body_text):
                    pdf_text = body_text
                    fallback_message = (
                        "Known reply thread without PDF - using email body text"
                        if prior_thread
                        else "Text-only request detected - using email body text"
                    )
                    ui.log_event(
                        fallback_message,
                        agent="EXTRACT",
                        level="warning",
                    )
                else:
                    ui.log_event(
                        "No PDF or body text from %s - skipping" % incoming.sender,
                        agent="EXTRACT",
                        level="error",
                    )
                    _acknowledge_processed_email(incoming, ui, level="warning")
                    ui.update_email_status(incoming.sender, "failed")
                    continue

            if prior_thread and not attachment_texts:
                pdf_text = _compose_pipeline_text(
                    prior_thread.get("latest_pdf_text", ""),
                    pdf_text,
                    is_reply=True,
                )

            thread_record = register_incoming_message(
                sender_email=incoming.sender,
                subject=incoming.subject,
                message_id=incoming.message_id,
                in_reply_to=resolved_in_reply_to,
                body_text=body_text,
                effective_text=pdf_text,
                invoice_id=invoice_id,
                source_filename=source_filename,
            )

            state_overrides = {
                "follow_up_count": int(prior_thread.get("follow_up_count", 0))
                if prior_thread
                else 0,
            }
            if prior_thread and prior_thread.get("thread_references"):
                state_overrides["thread_references"] = prior_thread["thread_references"]

            if (
                prior_thread
                and body_text
                and not attachment_texts
                and prior_thread.get("latest_extracted_data")
                and prior_thread.get("latest_hs_enriched_data")
            ):
                corrected_extracted, extracted_updates = apply_reply_corrections(
                    prior_thread.get("latest_extracted_data", {}),
                    body_text,
                )
                corrected_hs, hs_updates = apply_reply_corrections(
                    prior_thread.get("latest_hs_enriched_data", {}),
                    body_text,
                )

                if extracted_updates or hs_updates:
                    resume_from = "validate_compliance"
                    pdf_text = prior_thread.get("latest_pdf_text", "")
                    state_overrides["extracted_data"] = corrected_extracted
                    state_overrides["hs_enriched_data"] = corrected_hs
                    updated_fields = sorted(set(extracted_updates + hs_updates))
                    ui.log_event(
                        "Parsed reply corrections - resuming from compliance (%s)"
                        % ", ".join(updated_fields),
                        agent="COMPLIANCE",
                        level="info",
                    )

            try:
                result = run_pipeline(
                    pdf_text=pdf_text,
                    sender_email=incoming.sender,
                    message_id=incoming.message_id,
                    terminal_ui=ui,
                    state_overrides=state_overrides,
                    resume_from=resume_from,
                    invoice_id=invoice_id,
                    source_filename=source_filename,
                )

                update_thread_after_pipeline(
                    thread_id=thread_record["thread_id"],
                    result=result,
                    effective_text=pdf_text,
                )

                status = result.get("processing_status", "UNKNOWN")
                if status == "COMPLETED":
                    ui.update_email_status(incoming.sender, "approved")
                elif status == "FOLLOW_UP_SENT":
                    ui.update_email_status(incoming.sender, "clarification")
                elif status == "REJECTED":
                    ui.update_email_status(incoming.sender, "failed")
                else:
                    ui.update_email_status(incoming.sender, "failed")

                if status in _TERMINAL_PROCESSING_STATUSES:
                    _acknowledge_processed_email(incoming, ui)

            except Exception as exc:
                logger.exception("Pipeline failed for email from %s", incoming.sender)
                ui.log_event("Pipeline error: %s" % exc, agent="EXTRACT", level="error")
                ui.update_email_status(incoming.sender, "failed")

        time.sleep(config.POLL_INTERVAL_SECONDS)


# ═══════════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    """Parse CLI arguments and run TradeSync AI in demo or polling mode."""
    parser = argparse.ArgumentParser(description="TradeSync AI — Autonomous Pre-Clearance Firewall")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Demo mode: process sample invoices without email credentials",
    )
    parser.add_argument(
        "--no-ui",
        action="store_true",
        help="Disable Rich dashboard, use plain print logging instead",
    )
    args = parser.parse_args()

    # Ensure logs directory exists before setting up file handler
    (_BASE_DIR / "logs").mkdir(exist_ok=True)

    # Setup logging
    handlers = [logging.FileHandler(_BASE_DIR / "logs" / "processing.log", mode="a")]
    if args.no_ui:
        handlers.append(logging.StreamHandler())

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=handlers,
    )

    print(BANNER)
    print("  Initializing...\n")

    # Build FAISS index up front when embeddings are available
    if config.OPENAI_API_KEY_CONFIGURED:
        print("  Building FAISS index...")
        build_faiss_index()
        print("  FAISS index ready.\n")
    else:
        print("  OPENAI_API_KEY not set - running with mock LLM + HS fallback.\n")

    # Start UI
    if args.no_ui:
        ui = PlainUI()
    else:
        ui = TerminalUI()
    ui.start()

    try:
        if args.demo:
            _run_demo(ui)
        else:
            _run_polling(ui)
    except KeyboardInterrupt:
        pass
    finally:
        ui.stop()
        print("\nTradeSync AI shut down gracefully.")


if __name__ == "__main__":
    main()
