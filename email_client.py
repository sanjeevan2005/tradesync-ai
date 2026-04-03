"""IMAP polling, PDF attachment downloading, and SMTP reply sending."""

from __future__ import annotations

import email
import hashlib
import html
import imaplib
import logging
import os
import re
import smtplib
from email.header import decode_header
from email.message import Message
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import make_msgid, parseaddr
from typing import List, Optional

import config
from models import IncomingEmail

logger = logging.getLogger(__name__)

# Persistent temp directory for downloaded PDF attachments
_TEMP_DIR = os.path.join(os.path.dirname(__file__), "temp")
os.makedirs(_TEMP_DIR, exist_ok=True)

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_IGNORED_IMAP_UIDS: set[str] = set()
_NON_REPLYABLE_LOCAL_PARTS = {
    "no-reply",
    "noreply",
    "do-not-reply",
    "donotreply",
    "mailer-daemon",
    "postmaster",
}

# Keywords that indicate an email is trade/invoice related
_RELEVANT_KEYWORDS = re.compile(
    r"(?i)\b(?:invoice|shipment|shipping|cargo|consignment|bill\s+of\s+lading"
    r"|packing\s+list|hs\s+code|customs|clearance|booking|export|import"
    r"|freight|container|bol|b/l|proforma|commercial\s+invoice"
    r"|certificate\s+of\s+origin|dispatch|lading)\b"
)
_GMAIL_RAW_SEARCH_TERMS = (
    "has:attachment filename:pdf",
    "invoice",
    '"commercial invoice"',
    "shipment",
    "shipping",
    "cargo",
    "consignment",
    '"bill of lading"',
    '"packing list"',
    '"hs code"',
    "customs",
    "clearance",
    "export",
    "import",
    "freight",
    "container",
    "bol",
    "proforma",
    '"certificate of origin"',
)
_GENERIC_IMAP_TEXT_TERMS = (
    "invoice",
    "commercial invoice",
    "shipment",
    "shipping",
    "cargo",
    "consignment",
    "bill of lading",
    "packing list",
    "hs code",
    "customs",
    "clearance",
    "freight",
    "container",
    "proforma",
)
_RECENT_UNSEEN_FALLBACK_LIMIT = 25
_HTML_BREAK_RE = re.compile(r"(?i)<\s*br\s*/?\s*>")
_HTML_BLOCK_CLOSE_RE = re.compile(
    r"(?i)</\s*(p|div|li|tr|td|th|table|section|article|h[1-6])\s*>"
)
_HTML_SCRIPT_STYLE_RE = re.compile(r"(?is)<(script|style)\b.*?>.*?</\1>")
_HTML_TAG_RE = re.compile(r"(?s)<[^>]+>")
_HTML_SPACE_RE = re.compile(r"[ \t]+")


# ───────────────────────────────────────────────────────────
# Helpers
# ───────────────────────────────────────────────────────────


def _decode_header_value(raw: Optional[str]) -> str:
    """Decode an RFC 2047 encoded header into a plain string."""
    if not raw:
        return ""
    parts = decode_header(raw)
    decoded: List[str] = []
    for data, charset in parts:
        if isinstance(data, bytes):
            decoded.append(data.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(data)
    return " ".join(decoded)


def _decode_text_payload(part: Message) -> str:
    """Decode a text MIME part using its declared charset."""
    payload = part.get_payload(decode=True)
    if not payload:
        return ""

    charset = part.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


def _extract_email_address(raw_header: Optional[str]) -> str:
    """Extract the mailbox address from a mail header value."""
    decoded = _decode_header_value(raw_header or "").strip()
    _display_name, address = parseaddr(decoded)
    normalized = (address or decoded).strip().strip("<>")
    return normalized.lower()


def _is_replyable_address(address: str) -> bool:
    """Return False for malformed or obviously non-replyable mailbox addresses."""
    normalized = (address or "").strip().lower()
    if "@" not in normalized:
        return False
    local_part = normalized.split("@", 1)[0]
    return local_part not in _NON_REPLYABLE_LOCAL_PARTS


def _resolve_sender_address(msg: Message) -> str:
    """Pick the best reply target, preferring Reply-To over From."""
    reply_to = _extract_email_address(msg.get("Reply-To", ""))
    if reply_to:
        return reply_to
    return _extract_email_address(msg.get("From", ""))


def _html_to_text(raw_html: str) -> str:
    """Convert simple HTML email bodies into readable plain text."""
    if not raw_html:
        return ""

    text = _HTML_SCRIPT_STYLE_RE.sub(" ", raw_html)
    text = _HTML_BREAK_RE.sub("\n", text)
    text = _HTML_BLOCK_CLOSE_RE.sub("\n", text)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)

    cleaned_lines = []
    for line in text.splitlines():
        normalized = _HTML_SPACE_RE.sub(" ", line).strip()
        if normalized:
            cleaned_lines.append(normalized)
    return "\n".join(cleaned_lines).strip()


def _extract_body(msg: Message) -> str:
    """Walk a MIME message and return the most useful readable body."""
    if msg.is_multipart():
        html_fallback = ""
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))
            if "attachment" in disposition:
                continue
            if content_type == "text/plain":
                text = _decode_text_payload(part)
                if text.strip():
                    return text
            if content_type == "text/html" and not html_fallback:
                html_fallback = _html_to_text(_decode_text_payload(part))
        return html_fallback

    content_type = msg.get_content_type()
    text = _decode_text_payload(msg)
    if content_type == "text/html":
        return _html_to_text(text)
    if text:
        return text
    return ""


def _sanitize_attachment_filename(filename: Optional[str]) -> str:
    """Return a safe basename for an attachment filename."""
    decoded = _decode_header_value(filename or "attachment.pdf").strip()
    basename = decoded.replace("\\", "/").split("/")[-1]
    if not basename:
        basename = "attachment.pdf"

    stem, _ = os.path.splitext(basename)
    safe_stem = _SAFE_FILENAME_RE.sub("_", stem).strip("._") or "attachment"
    return f"{safe_stem}.pdf"


def _build_attachment_path(filename: Optional[str], message_id: str, index: int) -> str:
    """Build a unique, sanitized file path for a downloaded PDF attachment."""
    os.makedirs(_TEMP_DIR, exist_ok=True)
    safe_name = _sanitize_attachment_filename(filename)
    stem, ext = os.path.splitext(safe_name)
    suffix_seed = message_id or safe_name
    unique_suffix = hashlib.sha1(
        f"{suffix_seed}:{index}".encode("utf-8", errors="ignore")
    ).hexdigest()[:10]
    return os.path.join(_TEMP_DIR, f"{stem}_{unique_suffix}{ext}")


def _save_pdf_attachments(msg: Message, message_id: str = "") -> List[str]:
    """Download all PDF attachments from a MIME message to the temp directory."""
    saved: List[str] = []
    attachment_index = 0
    for part in msg.walk():
        content_type = part.get_content_type()
        disposition = str(part.get("Content-Disposition", ""))
        if content_type == "application/pdf" or (
            "attachment" in disposition and part.get_filename("").lower().endswith(".pdf")
        ):
            attachment_index += 1
            filename = part.get_filename() or "attachment.pdf"
            filepath = _build_attachment_path(filename, message_id, attachment_index)
            payload = part.get_payload(decode=True)
            if payload:
                with open(filepath, "wb") as f:
                    f.write(payload)
                saved.append(filepath)
                logger.info("Saved PDF attachment: %s", filepath)
    return saved


# ───────────────────────────────────────────────────────────
# IMAP Polling
# ───────────────────────────────────────────────────────────


def _connect_imap() -> imaplib.IMAP4_SSL:
    """Open an IMAP SSL connection and authenticate with the configured mailbox."""
    logger.info("Connecting to IMAP server %s ...", config.IMAP_SERVER)
    mail = imaplib.IMAP4_SSL(config.IMAP_SERVER)
    try:
        mail.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD)
    except imaplib.IMAP4.error as exc:
        logger.error(
            "IMAP authentication failed for %s. Confirm EMAIL_ADDRESS and "
            "EMAIL_PASSWORD use a valid Gmail App Password: %s",
            config.EMAIL_ADDRESS,
            exc,
        )
        raise
    return mail


def _has_pdf_attachment(msg: Message) -> bool:
    """Check if a MIME message contains at least one PDF attachment."""
    for part in msg.walk():
        content_type = part.get_content_type()
        disposition = str(part.get("Content-Disposition", ""))
        if content_type == "application/pdf" or (
            "attachment" in disposition
            and (part.get_filename() or "").lower().endswith(".pdf")
        ):
            return True
    return False


def _is_relevant_email(subject: str, body: str, has_pdf: bool, is_reply: bool) -> bool:
    """Determine if an email is trade/invoice related and worth processing.

    An email is relevant if ANY of these are true:
    - It has a PDF attachment (likely an invoice)
    - Its subject matches trade/shipping keywords
    - Its body matches trade/shipping keywords
    - It is a reply to a prior TradeSync thread
    """
    if has_pdf:
        return True
    if is_reply:
        return True
    if _RELEVANT_KEYWORDS.search(subject):
        return True
    # Only scan first 2000 chars of body to avoid slow scans on large emails
    if _RELEVANT_KEYWORDS.search(body[:2000]):
        return True
    return False


def _decode_imap_value(raw_value: object) -> str:
    """Decode IMAP values that may arrive as bytes."""
    if isinstance(raw_value, bytes):
        return raw_value.decode("utf-8", errors="replace")
    return str(raw_value)


def _parse_search_uids(data: List[object]) -> List[str]:
    """Extract UID strings from an IMAP SEARCH response payload."""
    if not data or not data[0]:
        return []
    return [_decode_imap_value(raw_uid) for raw_uid in data[0].split() if raw_uid]


def _supports_gmail_raw_search(mail: imaplib.IMAP4_SSL) -> bool:
    """Return True when the connected IMAP server supports Gmail raw queries."""
    for capability in getattr(mail, "capabilities", ()):
        if _decode_imap_value(capability).upper() == "X-GM-EXT-1":
            return True
    return "gmail" in config.IMAP_SERVER.lower()


def _build_gmail_raw_query() -> str:
    """Build a Gmail search that narrows candidates to unread invoice-like mail."""
    joined_terms = " OR ".join(_GMAIL_RAW_SEARCH_TERMS)
    return f"in:inbox is:unread ({joined_terms})"


def _quote_imap_string(value: str) -> str:
    """Quote an IMAP SEARCH string because imaplib does not do it for us."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _search_uids(
    mail: imaplib.IMAP4_SSL,
    *criteria: object,
) -> Optional[List[str]]:
    """Run an IMAP UID SEARCH and normalize the returned UID list."""
    status, data = mail.uid("search", None, *criteria)
    if status != "OK":
        logger.warning("IMAP search failed for criteria %s", criteria)
        return None
    return _parse_search_uids(data)


def _dedupe_uids(uids: List[str]) -> List[str]:
    """Keep UIDs in first-seen order while removing duplicates and ignored ones."""
    ordered: List[str] = []
    seen: set[str] = set()
    for uid in uids:
        if not uid or uid in seen or uid in _IGNORED_IMAP_UIDS:
            continue
        ordered.append(uid)
        seen.add(uid)
    return ordered


def _search_generic_candidate_uids(mail: imaplib.IMAP4_SSL) -> Optional[List[str]]:
    """Fallback candidate search for non-Gmail IMAP servers."""
    matches: List[str] = []
    for term in _GENERIC_IMAP_TEXT_TERMS:
        result = _search_uids(mail, "UNSEEN", "TEXT", _quote_imap_string(term))
        if result is None:
            return None
        matches.extend(result)
    return _dedupe_uids(matches)


def _search_recent_unseen_uids(
    mail: imaplib.IMAP4_SSL,
    limit: int = _RECENT_UNSEEN_FALLBACK_LIMIT,
) -> Optional[List[str]]:
    """Return only the most recent unread UIDs as a bounded client-side fallback."""
    recent_matches = _search_uids(mail, "UNSEEN")
    if recent_matches is None:
        return None
    if limit > 0:
        recent_matches = recent_matches[-limit:]
    return _dedupe_uids(recent_matches)


def _search_candidate_uids(mail: imaplib.IMAP4_SSL) -> List[str]:
    """Find unread candidate UIDs without scanning the full unread backlog."""
    candidate_uids: List[str] = []
    search_failed = False

    if _supports_gmail_raw_search(mail):
        gmail_matches = _search_uids(
            mail,
            "X-GM-RAW",
            _quote_imap_string(_build_gmail_raw_query()),
        )
        if gmail_matches is None:
            search_failed = True
        else:
            candidate_uids.extend(gmail_matches)
    else:
        generic_matches = _search_generic_candidate_uids(mail)
        if generic_matches is None:
            search_failed = True
        else:
            candidate_uids.extend(generic_matches)

    for header_name in ("In-Reply-To", "References"):
        reply_matches = _search_uids(
            mail,
            "UNSEEN",
            "HEADER",
            header_name,
            _quote_imap_string("<"),
        )
        if reply_matches is None:
            search_failed = True
            continue
        candidate_uids.extend(reply_matches)

    deduped_candidates = _dedupe_uids(candidate_uids)
    if deduped_candidates:
        return deduped_candidates

    logger.info(
        "Targeted IMAP search found no candidates; checking the most recent %d unread email(s).",
        _RECENT_UNSEEN_FALLBACK_LIMIT,
    )
    recent_unseen = _search_recent_unseen_uids(mail)
    if recent_unseen is not None:
        return recent_unseen

    if search_failed:
        logger.warning(
            "Bounded unread fallback failed after IMAP search issues; returning no candidates."
        )
        return []

    return []


def poll_inbox() -> List[IncomingEmail]:
    """Fetch unseen emails that are relevant to trade/invoice processing.

    Irrelevant emails (newsletters, personal mail, etc.) are skipped and
    left as unseen so other mail clients can still handle them.

    Returns:
        List of IncomingEmail objects.

    Raises:
        Exception: On IMAP connection/auth failures so callers can retry.
    """
    logger.info("Connecting to IMAP server %s …", config.IMAP_SERVER)
    mail = _connect_imap()
    try:
        mail.select("INBOX")

        email_uids = _search_candidate_uids(mail)
        if not email_uids:
            logger.info("No unread invoice/reply candidates found.")
            return []

        logger.info("Found %d unread candidate email(s).", len(email_uids))

        results: List[IncomingEmail] = []
        skipped = 0
        for uid in email_uids:
            status, msg_data = mail.uid("fetch", uid, "(BODY.PEEK[])")
            if status != "OK":
                logger.warning("Failed to fetch email UID %s", uid)
                continue

            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            sender = _resolve_sender_address(msg)
            subject = _decode_header_value(msg.get("Subject", ""))
            message_id = msg.get("Message-ID", "")
            in_reply_to = msg.get("In-Reply-To", None)
            references = msg.get("References", "")
            has_pdf = _has_pdf_attachment(msg)

            body = _extract_body(msg)

            if not _is_relevant_email(subject, body, has_pdf, bool(in_reply_to)):
                skipped += 1
                _IGNORED_IMAP_UIDS.add(uid)
                logger.info(
                    "Skipping irrelevant email from %s — '%s'", sender, subject
                )
                continue

            pdf_paths = _save_pdf_attachments(msg, message_id=message_id) if has_pdf else []

            incoming = IncomingEmail(
                sender=sender,
                subject=subject,
                body=body,
                message_id=message_id,
                in_reply_to=in_reply_to,
                references=references,
                imap_uid=uid,
                pdf_paths=pdf_paths,
            )
            results.append(incoming)
            logger.info("Processed email from %s — %d PDF(s)", sender, len(pdf_paths))

        if skipped:
            logger.info("Skipped %d irrelevant email(s).", skipped)

        return results
    finally:
        try:
            mail.logout()
        except Exception:
            pass


def mark_email_seen(imap_uid: Optional[str]) -> bool:
    """Mark a previously fetched IMAP UID as seen after processing completes."""
    if not imap_uid:
        return False

    _IGNORED_IMAP_UIDS.discard(imap_uid)
    mail = _connect_imap()
    try:
        mail.select("INBOX")
        status, _ = mail.uid("store", imap_uid, "+FLAGS", "(\\Seen)")
        if status != "OK":
            logger.warning("Failed to mark IMAP UID %s as seen.", imap_uid)
            return False

        logger.info("Marked IMAP UID %s as seen.", imap_uid)
        return True
    except Exception as exc:
        logger.error("Failed to acknowledge IMAP UID %s: %s", imap_uid, exc)
        return False
    finally:
        try:
            mail.logout()
        except Exception:
            pass


# ───────────────────────────────────────────────────────────
# Email Reply (Resend HTTPS API with SMTP fallback)
# ───────────────────────────────────────────────────────────


def _send_via_resend(
    recipient: str, subject: str, body: str, from_addr: str,
) -> Optional[str]:
    """Send email via Resend HTTPS API. Returns a synthetic Message-ID or None."""
    import resend

    resend.api_key = config.RESEND_API_KEY
    try:
        result = resend.Emails.send({
            "from": from_addr,
            "to": [recipient],
            "subject": subject,
            "text": body,
        })
        sent_id = result.get("id", "")
        logger.info("Resend email sent to %s — id: %s", recipient, sent_id)
        return "<%s@resend.dev>" % sent_id
    except Exception as exc:
        logger.error("Resend failed for %s: %s", recipient, exc)
        return None


def _send_via_smtp(
    recipient: str, subject: str, body: str,
    in_reply_to: Optional[str], references: Optional[str],
) -> Optional[str]:
    """Send email via SMTP (Gmail). Returns outbound Message-ID or None."""
    msg = MIMEMultipart()
    message_id_domain = (
        config.EMAIL_ADDRESS.split("@", 1)[1]
        if "@" in config.EMAIL_ADDRESS
        else "tradesync.local"
    )
    outbound_message_id = make_msgid(domain=message_id_domain)

    msg["From"] = config.EMAIL_ADDRESS
    msg["To"] = recipient
    msg["Subject"] = subject
    msg["Message-ID"] = outbound_message_id

    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = references
    elif in_reply_to:
        msg["References"] = in_reply_to

    msg.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT) as server:
            server.starttls()
            server.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD)
            server.send_message(msg)
        logger.info("SMTP reply sent to %s", recipient)
        return outbound_message_id
    except Exception as exc:
        logger.error("SMTP failed for %s: %s", recipient, exc)
        return None


def send_reply(
    to: str,
    subject: str,
    body: str,
    in_reply_to: Optional[str] = None,
    references: Optional[str] = None,
) -> Optional[str]:
    """Send an email reply via Resend (if configured) or SMTP fallback.

    Returns:
        The outbound Message-ID if sent successfully, else None.
    """
    recipient = _extract_email_address(to)
    if not _is_replyable_address(recipient):
        logger.error("Refusing to send reply to non-replyable address: %s", to)
        return None

    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    logger.info("Sending reply to %s — subject: %s", recipient, subject)

    # Prefer Resend (works on Railway where SMTP is blocked)
    if config.RESEND_API_KEY:
        from_addr = config.EMAIL_ADDRESS or "noreply@tradesync.ai"
        return _send_via_resend(recipient, subject, body, from_addr)

    # Fallback to SMTP for local development
    return _send_via_smtp(recipient, subject, body, in_reply_to, references)


# ───────────────────────────────────────────────────────────
# Reply Formatting
# ───────────────────────────────────────────────────────────


def format_follow_up_email(
    issues: List[str],
    invoice_id: str = "",
    source_filename: str = "",
) -> str:
    """Format compliance issues into a polite, professional follow-up email.

    Args:
        issues: List of human-readable compliance issues.
        invoice_id: Optional unique invoice identifier.
        source_filename: Optional source PDF filename.

    Returns:
        Formatted email body string.
    """
    numbered = "\n".join(f"  {i}. {issue}" for i, issue in enumerate(issues, 1))

    # Build invoice reference line
    invoice_ref = ""
    if invoice_id and source_filename:
        invoice_ref = "\nInvoice: %s (%s)\n" % (invoice_id, source_filename)
    elif invoice_id:
        invoice_ref = "\nInvoice ID: %s\n" % invoice_id
    elif source_filename:
        invoice_ref = "\nFile: %s\n" % source_filename

    return (
        "Hello,\n"
        "\n"
        "Thank you for submitting your shipping documentation to TradeSync AI.\n"
        "\n"
        "We've reviewed your invoice and need clarification on the following:\n"
        "%s"
        "\n"
        "%s\n"
        "\n"
        "Please reply to this email with the requested information.\n"
        "\n"
        "Best regards,\n"
        "TradeSync AI\n"
        "Autonomous Pre-Clearance System"
    ) % (invoice_ref, numbered)


def format_approval_email(
    booking_reference: str,
    dpworld_message: str,
    dpworld_reference: str = "",
    cargo_lines: Optional[List[dict]] = None,
    invoice_id: str = "",
    source_filename: str = "",
) -> str:
    """Format a shipment-approved confirmation email for the sender.

    Args:
        booking_reference: TradeSync booking reference.
        dpworld_message: Confirmation text returned by downstream booking API.
        dpworld_reference: Optional DP World reference number.
        cargo_lines: Optional list of cargo line dictionaries.
        invoice_id: Optional unique invoice identifier.
        source_filename: Optional source PDF filename.

    Returns:
        Formatted approval email body.
    """
    lines = cargo_lines or []
    preview_rows: List[str] = []

    for index, line in enumerate(lines[:5], start=1):
        description = str(line.get("description") or "Cargo item")
        declared_hs = str(line.get("hs_code") or "N/A")
        matched_hs = str(line.get("hs_code_matched") or "N/A")
        confidence = line.get("hs_code_confidence")

        if isinstance(confidence, (int, float)):
            confidence_text = "%.2f" % float(confidence)
        else:
            confidence_text = "N/A"

        preview_rows.append(
            "  %d. %s | HS (declared): %s | HS (matched): %s | confidence: %s"
            % (index, description, declared_hs, matched_hs, confidence_text)
        )

    cargo_preview = "\n".join(preview_rows) if preview_rows else "  No cargo line items found."
    dpworld_reference_line = (
        "DP World Reference: %s\n" % dpworld_reference if dpworld_reference else ""
    )

    # Build invoice reference line
    invoice_ref_line = ""
    if invoice_id and source_filename:
        invoice_ref_line = "Invoice: %s (%s)\n" % (invoice_id, source_filename)
    elif invoice_id:
        invoice_ref_line = "Invoice ID: %s\n" % invoice_id

    return (
        "Hello,\n"
        "\n"
        "Great news - your shipment has been approved by TradeSync AI.\n"
        "\n"
        "%s"
        "Booking Reference: %s\n"
        "%s"
        "Status: APPROVED\n"
        "\n"
        "Booking Confirmation Message:\n"
        "%s\n"
        "\n"
        "Cargo Summary:\n"
        "%s\n"
        "\n"
        "Best regards,\n"
        "TradeSync AI\n"
        "Autonomous Pre-Clearance System"
    ) % (
        invoice_ref_line,
        booking_reference,
        dpworld_reference_line,
        dpworld_message or "Booking received and queued for terminal processing.",
        cargo_preview,
    )


def format_missing_pdf_email() -> str:
    """Ask the sender to resend the commercial invoice as a PDF attachment."""
    return (
        "Hello,\n"
        "\n"
        "We received your email, but there was no invoice PDF attachment for us to process.\n"
        "\n"
        "Please reply to this email and attach the commercial invoice as a PDF file.\n"
        "\n"
        "Once we receive the PDF, TradeSync AI will continue the shipment review.\n"
        "\n"
        "Best regards,\n"
        "TradeSync AI\n"
        "Autonomous Pre-Clearance System"
    )


def format_multi_invoice_summary_email(
    invoice_results: "List[dict]",
) -> str:
    """Format a consolidated summary email for multiple invoices from one email.

    Each entry in invoice_results should contain:
        - invoice_id: str
        - source_filename: str
        - status: str  (COMPLETED, FOLLOW_UP_SENT, REJECTED, ERROR)
        - booking_reference: str (if approved)
        - issues: list[str] (if follow-up needed)
    """
    approved = []
    needs_action = []
    failed = []

    for item in invoice_results:
        status = item.get("status", "ERROR")
        if status == "COMPLETED":
            approved.append(item)
        elif status == "FOLLOW_UP_SENT":
            needs_action.append(item)
        else:
            failed.append(item)

    sections: List[str] = []

    if approved:
        lines = ["APPROVED INVOICES:"]
        for item in approved:
            lines.append(
                "  - %s (%s) — Booking Ref: %s"
                % (
                    item.get("invoice_id", "N/A"),
                    item.get("source_filename", "unknown"),
                    item.get("booking_reference", "N/A"),
                )
            )
        sections.append("\n".join(lines))

    if needs_action:
        lines = ["INVOICES REQUIRING CLARIFICATION:"]
        for item in needs_action:
            lines.append(
                "\n  %s (%s):"
                % (
                    item.get("invoice_id", "N/A"),
                    item.get("source_filename", "unknown"),
                )
            )
            for i, issue in enumerate(item.get("issues", []), 1):
                lines.append("    %d. %s" % (i, issue))
        sections.append("\n".join(lines))

    if failed:
        lines = ["INVOICES THAT COULD NOT BE PROCESSED:"]
        for item in failed:
            lines.append(
                "  - %s (%s) — Status: %s"
                % (
                    item.get("invoice_id", "N/A"),
                    item.get("source_filename", "unknown"),
                    item.get("status", "ERROR"),
                )
            )
        sections.append("\n".join(lines))

    body_sections = "\n\n".join(sections)

    return (
        "Hello,\n"
        "\n"
        "Thank you for submitting your shipping documentation to TradeSync AI.\n"
        "\n"
        "We processed %d invoice(s) from your email. Here is the summary:\n"
        "\n"
        "%s\n"
        "\n"
        "If any invoices require clarification, please reply to this email\n"
        "referencing the Invoice ID and provide the requested information.\n"
        "\n"
        "Best regards,\n"
        "TradeSync AI\n"
        "Autonomous Pre-Clearance System"
    ) % (len(invoice_results), body_sections)
