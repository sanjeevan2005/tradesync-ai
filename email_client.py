"""IMAP polling, PDF attachment downloading, and SMTP reply sending."""

import email
import imaplib
import logging
import os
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


def _extract_body(msg: Message) -> str:
    """Walk a MIME message and return the plain-text body."""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))
            if content_type == "text/plain" and "attachment" not in disposition:
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    return payload.decode(charset, errors="replace")
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            return payload.decode(charset, errors="replace")
    return ""


def _save_pdf_attachments(msg: Message) -> List[str]:
    """Download all PDF attachments from a MIME message to the temp directory."""
    saved: List[str] = []
    for part in msg.walk():
        content_type = part.get_content_type()
        disposition = str(part.get("Content-Disposition", ""))
        if content_type == "application/pdf" or (
            "attachment" in disposition and part.get_filename("").lower().endswith(".pdf")
        ):
            filename = part.get_filename()
            if not filename:
                filename = "attachment.pdf"
            filename = _decode_header_value(filename)
            filepath = os.path.join(_TEMP_DIR, filename)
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


def poll_inbox() -> List[IncomingEmail]:
    """Connect to Gmail IMAP, fetch UNSEEN emails with PDFs, mark as SEEN.

    Returns:
        List of IncomingEmail objects.

    Raises:
        Exception: On IMAP connection/auth failures so callers can retry.
    """
    logger.info("Connecting to IMAP server %s …", config.IMAP_SERVER)
    mail = imaplib.IMAP4_SSL(config.IMAP_SERVER)
    try:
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
        mail.select("INBOX")

        status, data = mail.search(None, "UNSEEN")
        if status != "OK" or not data[0]:
            logger.info("No unseen emails found.")
            return []

        email_ids = data[0].split()
        logger.info("Found %d unseen email(s).", len(email_ids))

        results: List[IncomingEmail] = []
        for eid in email_ids:
            status, msg_data = mail.fetch(eid, "(RFC822)")
            if status != "OK":
                logger.warning("Failed to fetch email ID %s", eid)
                continue

            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            sender = _decode_header_value(msg.get("From", ""))
            subject = _decode_header_value(msg.get("Subject", ""))
            message_id = msg.get("Message-ID", "")
            in_reply_to = msg.get("In-Reply-To", None)
            body = _extract_body(msg)
            pdf_paths = _save_pdf_attachments(msg)

            incoming = IncomingEmail(
                sender=sender,
                subject=subject,
                body=body,
                message_id=message_id,
                in_reply_to=in_reply_to,
                pdf_paths=pdf_paths,
            )
            results.append(incoming)
            logger.info("Processed email from %s — %d PDF(s)", sender, len(pdf_paths))

            # Mark as SEEN
            mail.store(eid, "+FLAGS", "\\Seen")

        return results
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
