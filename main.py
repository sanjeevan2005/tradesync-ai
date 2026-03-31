"""
TradeSync AI — Entry Point

Usage:
    python main.py            # Real IMAP polling mode
    python main.py --demo     # Demo mode (sample invoices, no email)
"""

import argparse
import logging
import sys
import time
from pathlib import Path

import config
from graph_orchestrator import run_pipeline
from terminal_ui import TerminalUI
from tools_and_rag import build_faiss_index, extract_pdf_text

logger = logging.getLogger(__name__)

# ── Paths ──────────────────────────────────────────────────────────────────────
_BASE_DIR = Path(__file__).resolve().parent
_SAMPLE_INVOICES_DIR = _BASE_DIR / "data" / "sample_invoices"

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
# Demo mode — process sample invoices without email
# ═══════════════════════════════════════════════════════════════════════════════

def _run_demo(ui: TerminalUI) -> None:
    """Process all sample invoices from data/sample_invoices/ sequentially."""
    pdf_files = sorted(_SAMPLE_INVOICES_DIR.glob("*.pdf"))
    if not pdf_files:
        ui.log_event("No sample invoices found in data/sample_invoices/", agent="EXTRACT", level="error")
        return

    ui.log_event(f"Demo mode — found {len(pdf_files)} sample invoice(s)", agent="EXTRACT", level="info")

    for i, pdf_path in enumerate(pdf_files):
        sender = f"demo-sender-{i + 1}@example.com"
        subject = f"Invoice {pdf_path.stem}"
        message_id = f"<demo-{i + 1}@tradesync.local>"

        ui.add_email(sender, subject, "received")
        ui.log_event(f"New email received: {pdf_path.name}", agent="EXTRACT", level="info")

        # Extract text
        pdf_text = extract_pdf_text(str(pdf_path))
        if not pdf_text:
            ui.log_event(f"Failed to extract text from {pdf_path.name} — skipping", agent="EXTRACT", level="error")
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
            else:
                ui.update_email_status(sender, "failed")

        except Exception as exc:
            logger.exception("Pipeline failed for %s", pdf_path.name)
            ui.log_event(f"Pipeline error: {exc}", agent="EXTRACT", level="error")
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

def _run_polling(ui: TerminalUI) -> None:
    """Poll inbox and process emails in a loop."""
    from email_client import poll_inbox  # deferred so demo mode works without creds

    ui.log_event(
        f"IMAP polling started — checking every {config.POLL_INTERVAL_SECONDS}s",
        agent="EXTRACT",
        level="info",
    )

    while True:
        try:
            emails = poll_inbox()
        except Exception as exc:
            logger.exception("IMAP connection failed")
            ui.log_event(f"IMAP error: {exc} — retrying in 30s", agent="EXTRACT", level="error")
            time.sleep(30)
            continue

        for incoming in emails:
            ui.add_email(incoming.sender, incoming.subject, "received")
            ui.update_email_status(incoming.sender, "processing")

            # Check if this is a reply to a previous follow-up
            is_reply = bool(incoming.in_reply_to)

            if is_reply:
                ui.log_event(
                    f"Reply received from {incoming.sender} — re-validating",
                    agent="EXTRACT",
                    level="info",
                )

            # Extract PDF text from attachments (or use email body for replies)
            pdf_text = ""
            for pdf_path in incoming.pdf_paths:
                text = extract_pdf_text(pdf_path)
                if text:
                    pdf_text += text + "\n\n"

            if not pdf_text:
                if incoming.body.strip():
                    # Reply without PDF — use email body as supplementary text
                    pdf_text = incoming.body
                    ui.log_event(
                        "No PDF attached — using email body text",
                        agent="EXTRACT",
                        level="warning",
                    )
                else:
                    ui.log_event(
                        f"No PDF or body text from {incoming.sender} — skipping",
                        agent="EXTRACT",
                        level="error",
                    )
                    ui.update_email_status(incoming.sender, "failed")
                    continue

            try:
                result = run_pipeline(
                    pdf_text=pdf_text,
                    sender_email=incoming.sender,
                    message_id=incoming.message_id,
                    terminal_ui=ui,
                )

                status = result.get("processing_status", "UNKNOWN")
                if status == "COMPLETED":
                    ui.update_email_status(incoming.sender, "approved")
                elif status == "FOLLOW_UP_SENT":
                    ui.update_email_status(incoming.sender, "clarification")
                else:
                    ui.update_email_status(incoming.sender, "failed")

            except Exception as exc:
                logger.exception("Pipeline failed for email from %s", incoming.sender)
                ui.log_event(f"Pipeline error: {exc}", agent="EXTRACT", level="error")
                ui.update_email_status(incoming.sender, "failed")

        time.sleep(config.POLL_INTERVAL_SECONDS)


# ═══════════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(description="TradeSync AI — Autonomous Pre-Clearance Firewall")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Demo mode: process sample invoices without email credentials",
    )
    args = parser.parse_args()

    # Ensure logs directory exists before setting up file handler
    (_BASE_DIR / "logs").mkdir(exist_ok=True)

    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[
            logging.FileHandler(_BASE_DIR / "logs" / "processing.log", mode="a"),
        ],
    )

    print(BANNER)
    print("  Initializing...\n")

    # Build FAISS index up front
    print("  Building FAISS index...")
    build_faiss_index()
    print("  FAISS index ready.\n")

    # Start terminal UI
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
