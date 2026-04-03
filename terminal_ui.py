"""Rich-based terminal dashboard for TradeSync AI live demo."""

import json
import threading
from datetime import datetime
from typing import Dict, List, Optional

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

# ── Agent color map ────────────────────────────────────────
AGENT_STYLES: Dict[str, str] = {
    "EXTRACT": "cyan",
    "HS_CLASSIFY": "yellow",
    "COMPLIANCE": "magenta",
    "SELF_HEAL": "red",
    "PUSH": "green",
}

AGENT_EMOJI: Dict[str, str] = {
    "EXTRACT": "\U0001f4c4",      # 📄
    "HS_CLASSIFY": "\U0001f50d",   # 🔍
    "COMPLIANCE": "\u2696\ufe0f",  # ⚖️
    "SELF_HEAL": "\U0001f4e4",     # 📤
    "PUSH": "\U0001f680",          # 🚀
}

STATUS_EMOJI: Dict[str, str] = {
    "received": "\U0001f4e5",      # 📥
    "processing": "\u23f3",        # ⏳
    "approved": "\u2705",          # ✅
    "failed": "\u274c",            # ❌
    "clarification": "\U0001f4e4", # 📤
}

MAX_LOG_ENTRIES = 50


class TerminalUI:
    """Rich Live terminal dashboard for TradeSync AI."""

    def __init__(self) -> None:
        self._console = Console()
        self._live: Optional[Live] = None
        self._lock = threading.Lock()

        # State
        self._emails: List[Dict[str, str]] = []
        self._log_entries: List[Text] = []
        self._payload_json: Optional[str] = None

    # ── Lifecycle ──────────────────────────────────────────

    def start(self) -> None:
        """Initialize and start the Rich Live display."""
        self._live = Live(
            self._build_layout(),
            console=self._console,
            refresh_per_second=4,
            screen=True,
        )
        self._live.start()

    def stop(self) -> None:
        """Clean shutdown of the Live display."""
        if self._live:
            self._live.stop()
            self._live = None

    # ── Public API ─────────────────────────────────────────

    def log_event(self, message: str, agent: str = "EXTRACT", level: str = "info") -> None:
        """Add a color-coded log entry to the pipeline log panel.

        Args:
            message: Log message text.
            agent: One of EXTRACT, HS_CLASSIFY, COMPLIANCE, SELF_HEAL, PUSH.
            level: One of info, warning, error, success.
        """
        ts = datetime.now().strftime("%H:%M:%S")
        color = AGENT_STYLES.get(agent, "white")
        emoji = AGENT_EMOJI.get(agent, "\u2139\ufe0f")

        line = Text()
        line.append(f"[{ts}] ", style="dim")
        line.append(f"{emoji} ", style=color)
        line.append(f"[{agent}] ", style=f"bold {color}")

        if level == "error":
            line.append(message, style="bold red")
        elif level == "success":
            line.append(message, style="bold green")
        elif level == "warning":
            line.append(message, style="yellow")
        else:
            line.append(message, style="white")

        with self._lock:
            self._log_entries.append(line)
            if len(self._log_entries) > MAX_LOG_ENTRIES:
                self._log_entries = self._log_entries[-MAX_LOG_ENTRIES:]
        self._refresh()

    def add_email(self, sender: str, subject: str, status: str = "received") -> None:
        """Add a new email row to the incoming emails table."""
        ts = datetime.now().strftime("%H:%M:%S")
        emoji = STATUS_EMOJI.get(status, "\U0001f4e5")
        with self._lock:
            self._emails.append({
                "status": f"{emoji} {status.capitalize()}",
                "sender": sender,
                "subject": subject,
                "time": ts,
            })
        self._refresh()

    def update_email_status(self, sender: str, new_status: str) -> None:
        """Update the status of an existing email row by sender."""
        emoji = STATUS_EMOJI.get(new_status, "\u2139\ufe0f")
        with self._lock:
            for entry in reversed(self._emails):
                if sender in entry["sender"]:
                    entry["status"] = f"{emoji} {new_status.capitalize()}"
                    break
        self._refresh()

    def show_payload(self, payload: dict) -> None:
        """Display a JSON payload in the bottom panel with syntax highlighting."""
        with self._lock:
            self._payload_json = json.dumps(payload, indent=2, default=str)
        self._refresh()

    # ── Layout building ────────────────────────────────────

    def _refresh(self) -> None:
        """Rebuild and push the layout to the Live display."""
        if self._live:
            self._live.update(self._build_layout())

    def _build_layout(self) -> Layout:
        """Construct the full dashboard layout."""
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body", ratio=3),
            Layout(name="footer", ratio=2),
        )
        layout["body"].split_row(
            Layout(name="emails", ratio=2),
            Layout(name="logs", ratio=3),
        )

        # Header
        layout["header"].update(
            Panel(
                Text("\U0001f6a2 TradeSync AI \u2014 Live Monitor", style="bold white", justify="center"),
                style="bold blue",
            )
        )

        # Emails table
        layout["emails"].update(self._build_emails_panel())

        # Pipeline log
        layout["logs"].update(self._build_log_panel())

        # Payload
        layout["footer"].update(self._build_payload_panel())

        return layout

    def _build_emails_panel(self) -> Panel:
        """Build the incoming emails table panel."""
        table = Table(expand=True, show_header=True, header_style="bold cyan", box=None, pad_edge=False)
        table.add_column("Status", width=16, no_wrap=True)
        table.add_column("From", ratio=2, no_wrap=True, overflow="ellipsis")
        table.add_column("Subject", ratio=3, no_wrap=True, overflow="ellipsis")
        table.add_column("Time", width=8, no_wrap=True)

        with self._lock:
            for entry in self._emails:
                table.add_row(
                    entry["status"],
                    entry["sender"],
                    entry["subject"],
                    entry["time"],
                )

        return Panel(table, title="INCOMING EMAILS", border_style="cyan")

    def _build_log_panel(self) -> Panel:
        """Build the scrolling agent pipeline log panel."""
        log_text = Text()
        with self._lock:
            for i, line in enumerate(self._log_entries):
                log_text.append_text(line)
                if i < len(self._log_entries) - 1:
                    log_text.append("\n")

        return Panel(log_text, title="AGENT PIPELINE LOG", border_style="green")

    def _build_payload_panel(self) -> Panel:
        """Build the bottom JSON payload panel with full syntax-highlighted output."""
        with self._lock:
            if self._payload_json:
                syntax = Syntax(self._payload_json, "json", theme="monokai", line_numbers=False)
                return Panel(syntax, title="LATEST PAYLOAD (JSON)", border_style="yellow")

        return Panel(
            Text("Waiting for approved payload \u2026", style="dim"),
            title="LATEST PAYLOAD (JSON)",
            border_style="yellow",
        )


# ───────────────────────────────────────────────────────────
# Demo / self-test
# ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import time

    ui = TerminalUI()
    ui.start()

    try:
        # Simulate email arriving
        time.sleep(1)
        ui.add_email("exports@rajeshtextiles.in", "Invoice RT/EXP/0347", "received")
        ui.log_event("Email received from exports@rajeshtextiles.in", "EXTRACT", "info")

        time.sleep(1.5)
        ui.update_email_status("rajeshtextiles", "processing")
        ui.log_event("Ripping PDF … 1 page, 1159 chars", "EXTRACT", "info")

        time.sleep(1.5)
        ui.log_event("Extracting structured data with GPT-4o …", "EXTRACT", "info")

        time.sleep(1.5)
        ui.log_event('"cotton woven fabric" \u2192 520942 (0.94)', "HS_CLASSIFY", "info")

        time.sleep(1.5)
        ui.log_event("Checking 11 rules against customs rulebook …", "COMPLIANCE", "info")

        time.sleep(1.5)
        ui.log_event("COMPLIANT \u2014 all checks passed", "COMPLIANCE", "success")

        time.sleep(1)
        ui.log_event("Sending payload to DP World API …", "PUSH", "info")

        time.sleep(1.5)
        ui.log_event("Booking confirmed: DPW-384729", "PUSH", "success")
        ui.update_email_status("rajeshtextiles", "approved")

        # Show payload
        ui.show_payload({
            "booking_reference": "TS-20250331-001",
            "compliance_status": "CLEARED",
            "shipper": {"company_name": "Rajesh Textiles Pvt Ltd"},
            "consignee": {"company_name": "Al Fahim Trading LLC"},
            "cargo_lines": [{"description": "Cotton Woven Fabric", "hs_code": "520942", "quantity": 500}],
            "container_type": "DRY",
            "container_size": "20FT",
            "dpworld_reference": "DPW-384729",
        })

        # Second email — self-heal flow
        time.sleep(2)
        ui.add_email("tariq@punjabagri.pk", "Invoice PAE-2025-188", "received")
        ui.log_event("Email received from tariq@punjabagri.pk", "EXTRACT", "info")

        time.sleep(1.5)
        ui.update_email_status("punjabagri", "processing")
        ui.log_event("Ripping PDF … 1 page, 827 chars", "EXTRACT", "info")

        time.sleep(1.5)
        ui.log_event('"basmati rice" \u2192 100630 (0.50)', "HS_CLASSIFY", "info")

        time.sleep(1.5)
        ui.log_event("4 issues found \u2014 NOT COMPLIANT", "COMPLIANCE", "error")

        time.sleep(1)
        ui.log_event("Self-heal email sent to tariq@punjabagri.pk", "SELF_HEAL", "warning")
        ui.update_email_status("punjabagri", "clarification")

        # Hold display until Ctrl+C
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        pass
    finally:
        ui.stop()
