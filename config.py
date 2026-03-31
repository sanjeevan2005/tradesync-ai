"""TradeSync AI configuration — loads .env and exposes module-level constants."""

import os
from dotenv import load_dotenv

load_dotenv()

# ── OpenAI ──────────────────────────────────────────────
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")

# ── Email (Gmail with App Password) ────────────────────
EMAIL_ADDRESS: str = os.getenv("EMAIL_ADDRESS", "")
EMAIL_PASSWORD: str = os.getenv("EMAIL_PASSWORD", "")
IMAP_SERVER: str = os.getenv("IMAP_SERVER", "imap.gmail.com")
SMTP_SERVER: str = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))

# ── Mock DP World API ──────────────────────────────────
MOCK_API_URL: str = os.getenv("MOCK_API_URL", "http://localhost:8000/api/v1/bookings")

# ── Polling ────────────────────────────────────────────
POLL_INTERVAL_SECONDS: int = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))

# ── Validate required keys at import time ──────────────
if not OPENAI_API_KEY:
    raise RuntimeError(
        "OPENAI_API_KEY is missing. "
        "Copy .env.example to .env and set your OpenAI API key."
    )
