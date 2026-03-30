# TradeSync AI

**Autonomous Pre-Clearance Firewall for DP World**

An invisible, email-based system that acts as a middleman between SMEs and DP World's structured port systems. An SME emails a messy PDF invoice — the AI extracts data, validates against customs rules, asks follow-up questions via email if anything is missing — once clean, sends a flawless JSON booking payload to DP World.

Zero dashboards. Zero portals. Just email.

---

## The Problem

Demurrage and terminal gridlock. Ports lose millions when containers sit frozen because an SME messed up paperwork — wrong HS code, missing weight, incomplete consignee info. Cargo can't move until paperwork is fixed. TradeSync AI pre-clears everything *before* it hits the port.

---

## How It Works

```
SME sends messy PDF ──▶ TradeSync AI ──▶ DP World receives clean JSON
       ◀── follow-up email if data is missing/invalid
```

1. SME emails a PDF invoice to the system
2. AI extracts all shipping data from the PDF
3. Validates every field against a comprehensive customs rulebook
4. If data is missing or invalid — sends a follow-up email asking for corrections
5. Once everything is clean — builds and sends a structured JSON payload to DP World

---

## Architecture

```
tradesync-ai/
├── main.py                  # Entry point — orchestrates the full pipeline
├── config.py                # Configuration (email creds, API keys, paths)
├── email_handler.py         # IMAP polling + SMTP reply logic
├── pdf_extractor.py         # PDF text extraction from attachments
├── brain.py                 # Gemini API — extraction + validation engine
├── validation_loop.py       # Checks brain output, triggers follow-up emails
├── payload_builder.py       # Builds final JSON payload for DP World
├── terminal_ui.py           # Rich-based terminal dashboard for live demo
├── data/
│   ├── customs_rulebook.json
│   └── sample_invoices/
├── templates/
│   └── follow_up_email.txt
├── logs/
│   └── processing.log
└── requirements.txt
```

---

## Tech Stack

| Component | Technology | Why |
|-----------|-----------|-----|
| Language | Python 3.11+ | Fast scripting, great library ecosystem |
| Email Ingestion | `imaplib` (IMAP) | Zero infrastructure — polls Gmail with app password |
| Email Replies | `smtplib` | Built-in Python, sends follow-up emails |
| PDF Extraction | PyMuPDF | Fast, reliable, handles messy PDFs |
| The Brain | Gemini 2.5 Flash | 1M token context window — no RAG needed |
| Terminal UI | Rich | Beautiful terminal logs for live demo |

---

## The Brain

No vector databases. No RAG. No LangChain.

Gemini 2.5 Flash has a 1M token context window — it holds the entire customs rulebook + invoice text in a single prompt. One API call extracts data AND validates compliance simultaneously.

```
ONE Gemini API Call:
  ├── System Prompt: "You are a DP World Customs Auditor..."
  ├── Input A: Full customs rulebook (JSON)
  └── Input B: Raw PDF text from SME's invoice

Output:
  ├── status: approved | needs_clarification | rejected
  ├── extracted_data: { shipper, consignee, cargo, container }
  ├── missing_fields: [ what's missing and why ]
  ├── violations: [ rule violations found ]
  ├── follow_up_message: email text for SME (if needed)
  └── booking_payload: clean JSON for DP World (if approved)
```

---

## Setup

### Prerequisites
- Python 3.11+
- Gmail account with App Password enabled
- Gemini API key

### Installation

```bash
# Clone the repo
git clone https://github.com/your-username/tradesync-ai.git
cd tradesync-ai

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your credentials
```

### Gmail Setup

1. Use a dedicated Gmail account
2. Enable 2-Factor Authentication
3. Generate an App Password: Google Account > Security > 2-Step Verification > App Passwords
4. Enable IMAP: Gmail Settings > Forwarding and POP/IMAP > Enable IMAP

### Run

```bash
source venv/bin/activate
python main.py
```

---

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `EMAIL_ADDRESS` | Gmail address for receiving invoices | *required* |
| `EMAIL_PASSWORD` | Gmail App Password | *required* |
| `GEMINI_API_KEY` | Google Gemini API key | *required* |
| `IMAP_SERVER` | IMAP server address | `imap.gmail.com` |
| `SMTP_SERVER` | SMTP server address | `smtp.gmail.com` |
| `SMTP_PORT` | SMTP port | `587` |
| `POLL_INTERVAL_SECONDS` | Email polling interval | `10` |

---

## Design Principles

1. **No dashboards, no portals** — email is the interface
2. **No RAG, no vector databases** — large context window is the database
3. **No bloated architecture** — clean Python scripts, one powerful model
4. **Every error is a follow-up email, not a crash** — the system is autonomous
5. **The terminal UI is the demo, not the product** — it's for judges, not users
