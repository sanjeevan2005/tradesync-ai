"""TradeSync AI configuration — loads .env and exposes module-level constants."""

import os
from dotenv import load_dotenv

load_dotenv()


def _normalize_gmail_app_password(raw_value: str) -> str:
    """Collapse formatting spaces often included in copied Gmail app passwords."""
    return "".join((raw_value or "").split())

# ── OpenAI ──────────────────────────────────────────────
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_API_KEY_CONFIGURED: bool = bool(OPENAI_API_KEY)

# ── Email (Gmail with App Password) ────────────────────
EMAIL_ADDRESS: str = os.getenv("EMAIL_ADDRESS", "").strip()
EMAIL_PASSWORD: str = _normalize_gmail_app_password(os.getenv("EMAIL_PASSWORD", ""))
IMAP_SERVER: str = os.getenv("IMAP_SERVER", "imap.gmail.com")
SMTP_SERVER: str = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))

# ── Resend (HTTPS email API — used on Railway) ───────
RESEND_API_KEY: str = os.getenv("RESEND_API_KEY", "").strip()

# ── Mock DP World API ──────────────────────────────────
MOCK_API_URL: str = os.getenv("MOCK_API_URL", "http://localhost:8000/api/v1/bookings")

# ── Polling ────────────────────────────────────────────
POLL_INTERVAL_SECONDS: int = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))

# ── Validate required keys at import time ──────────────
def require_openai_api_key(feature_name: str = "this feature") -> None:
    """Raise a clear error when a real OpenAI-backed feature is required."""
    if not OPENAI_API_KEY_CONFIGURED:
        raise RuntimeError(
            "OPENAI_API_KEY is missing. "
            f"Configure it in .env to use {feature_name}, or run the demo in mock mode."
        )
