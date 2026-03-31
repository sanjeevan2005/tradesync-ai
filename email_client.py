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
from email.utils import make_msgid
from typing import List, Optional

import config
from models import IncomingEmail

logger = logging.getLogger(__name__)

# Persistent temp directory for downloaded PDF attachments
_TEMP_DIR = os.path.join(os.path.dirname(__file__), "temp")
os.makedirs(_TEMP_DIR, exist_ok=True)

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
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


def poll_inbox() -> List[IncomingEmail]:
    """Fetch unseen emails without acknowledging them yet.

    Returns:
        List of IncomingEmail objects.

    Raises:
        Exception: On IMAP connection/auth failures so callers can retry.
    """
    logger.info("Connecting to IMAP server %s …", config.IMAP_SERVER)
    mail = _connect_imap()
    try:
        mail.select("INBOX")

        status, data = mail.uid("search", None, "UNSEEN")
        if status != "OK" or not data[0]:
            logger.info("No unseen emails found.")
            return []

        email_uids = data[0].split()
        logger.info("Found %d unseen email(s).", len(email_uids))

        results: List[IncomingEmail] = []
        for raw_uid in email_uids:
            uid = (
                raw_uid.decode("utf-8", errors="replace")
                if isinstance(raw_uid, bytes)
                else str(raw_uid)
            )
            status, msg_data = mail.uid("fetch", raw_uid, "(RFC822)")
            if status != "OK":
                logger.warning("Failed to fetch email UID %s", uid)
                continue

            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            sender = _decode_header_value(msg.get("From", ""))
            subject = _decode_header_value(msg.get("Subject", ""))
            message_id = msg.get("Message-ID", "")
            in_reply_to = msg.get("In-Reply-To", None)
            body = _extract_body(msg)
            pdf_paths = _save_pdf_attachments(msg, message_id=message_id)

            incoming = IncomingEmail(
                sender=sender,
                subject=subject,
                body=body,
                message_id=message_id,
                in_reply_to=in_reply_to,
                imap_uid=uid,
                pdf_paths=pdf_paths,
            )
            results.append(incoming)
            logger.info("Processed email from %s — %d PDF(s)", sender, len(pdf_paths))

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
# SMTP Reply
# ───────────────────────────────────────────────────────────


def send_reply(
    to: str,
    subject: str,
    body: str,
    in_reply_to: Optional[str] = None,
    references: Optional[str] = None,
) -> Optional[str]:
    """Send an email reply using SMTP with STARTTLS.

    Args:
        to: Recipient email address.
        subject: Email subject (will be prefixed with "Re: " if not already).
        body: Plain-text email body.
        in_reply_to: Message-ID of the email being replied to (for threading).
        references: References header chain (for threading).

    Returns:
        The outbound Message-ID if sent successfully, else None.
    """
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    msg = MIMEMultipart()
    message_id_domain = (
        config.EMAIL_ADDRESS.split("@", 1)[1]
        if "@" in config.EMAIL_ADDRESS
        else "tradesync.local"
    )
    outbound_message_id = make_msgid(domain=message_id_domain)

    msg["From"] = config.EMAIL_ADDRESS
    msg["To"] = to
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
        logger.info("Sending reply to %s — subject: %s", to, subject)
        with smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT) as server:
            server.starttls()
            try:
                server.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD)
            except smtplib.SMTPAuthenticationError as exc:
                logger.error(
                    "SMTP authentication failed for %s. Confirm EMAIL_ADDRESS and "
                    "EMAIL_PASSWORD use a valid Gmail App Password: %s",
                    config.EMAIL_ADDRESS,
                    exc,
                )
                return None
            server.send_message(msg)
        logger.info("Reply sent successfully.")
        return outbound_message_id
    except Exception as exc:
        logger.error("Failed to send reply to %s: %s", to, exc)
        return None


# ───────────────────────────────────────────────────────────
# Reply Formatting
# ───────────────────────────────────────────────────────────


def format_follow_up_email(issues: List[str]) -> str:
    """Format compliance issues into a polite, professional follow-up email.

    Args:
        issues: List of human-readable compliance issues.

    Returns:
        Formatted email body string.
    """
    numbered = "\n".join(f"  {i}. {issue}" for i, issue in enumerate(issues, 1))

    return (
        "Hello,\n"
        "\n"
        "Thank you for submitting your shipping documentation to TradeSync AI.\n"
        "\n"
        "We've reviewed your invoice and need clarification on the following:\n"
        "\n"
        f"{numbered}\n"
        "\n"
        "Please reply to this email with the requested information.\n"
        "\n"
        "Best regards,\n"
        "TradeSync AI\n"
        "Autonomous Pre-Clearance System"
    )
