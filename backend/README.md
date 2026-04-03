# TradeSync AI

**Autonomous Pre-Clearance Firewall for DP World**

An email-based system that acts as a middleman between SMEs and DP World's structured port systems. An SME emails a messy PDF invoice — the AI extracts data, classifies HS codes, validates against customs rules, asks follow-up questions via email if anything is missing, and once clean sends a structured booking payload to DP World.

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
2. **GPT-4o** extracts all shipping data into structured Pydantic models
3. **FAISS** vector search classifies HS codes from a customs codebook
4. **GPT-4o** validates every field against a comprehensive customs rulebook
5. If non-compliant — sends a follow-up email asking for corrections (up to 3 attempts)
6. If the SME replies with clarifications only, the system can reuse the saved thread state and resume from compliance instead of re-processing the whole invoice
7. If compliant — builds and POSTs a structured JSON booking payload to DP World

---

## Architecture

```
tradesync-ai/
├── main.py                  # Entry point — CLI args, demo mode, IMAP polling
├── graph_orchestrator.py    # LangGraph 5-node pipeline engine
├── models.py                # Pydantic v2 schemas + LangGraph TradeState
├── tools_and_rag.py         # FAISS index, HS code classifier, PDF extractor
├── email_client.py          # IMAP polling + SMTP reply logic
├── reply_parser.py          # Parses simple corrections from reply emails
├── thread_store.py          # Local SQLite-backed thread persistence for replies
├── config.py                # Environment variable loader (.env)
├── terminal_ui.py           # Rich-based live terminal dashboard
├── mock_cargoes_api.py      # FastAPI mock DP World Cargoes API
├── mock_llm.py              # Zero-key fallback for extraction, HS matching, and compliance
├── generate_invoices.py     # PyMuPDF script to create sample invoices
├── setup.sh                 # One-command setup script
├── data/
│   ├── customs_rulebook.json
│   ├── hs_codes.json
│   └── sample_invoices/     # 3 demo PDFs (valid, missing HS, overweight)
├── logs/
│   ├── processing.log
│   ├── tradesync_threads.db # created at runtime
│   └── thread_store.json    # optional legacy store migrated on first run
└── requirements.txt
```

---

## LangGraph Pipeline

Five nodes connected in a directed graph:

```
ingest_and_extract → classify_hs_codes → validate_compliance
                                            ├─ compliant → push_to_ledger → END
                                            └─ non-compliant → self_heal_email → END
```

| Node | What It Does |
|------|-------------|
| `ingest_and_extract` | GPT-4o structured output → `ExtractedShipmentData` |
| `classify_hs_codes` | FAISS vector search against HS code database |
| `validate_compliance` | GPT-4o checks against customs rulebook JSON |
| `push_to_ledger` | Builds `BookingPayload` and POSTs to DP World API |
| `self_heal_email` | Formats issues and emails SME for corrections |

Reply-only corrections can resume from `validate_compliance` using the stored thread state in `logs/tradesync_threads.db`.

---

## Tech Stack

| Component | Technology | Why |
|-----------|-----------|-----|
| Language | Python 3.9+ | Broad compatibility |
| LLM | GPT-4o (via LangChain) | Structured output, strong extraction |
| Pipeline | LangGraph | Stateful graph with conditional routing |
| HS Classification | FAISS + OpenAI Embeddings | Fast vector similarity search |
| Schemas | Pydantic v2 | Strict validation, LLM structured output |
| PDF Extraction | pdfplumber | Reliable text extraction |
| Email | `imaplib` / `smtplib` | Zero infrastructure, polls Gmail |
| Terminal UI | Rich | Live dashboard for demo |
| Mock API | FastAPI | Simulates DP World Cargoes platform |
| HTTP Client | httpx | Async-ready, timeout/retry support |

---

## Quick Start

```bash
# Clone and setup
git clone https://github.com/your-username/tradesync-ai.git
cd tradesync-ai
bash setup.sh

# Edit .env with your OpenAI API key for real LLM mode
nano .env

# Terminal 1: Start mock API
source venv/bin/activate
uvicorn mock_cargoes_api:app --port 8000

# Terminal 2: Run demo
source venv/bin/activate
python main.py --demo
```

`--demo` also works without `OPENAI_API_KEY` by using the deterministic fallback in `mock_llm.py`.

### Smoke Tests

Run the local regression suite with:

```bash
python -B -m unittest discover -s tests -v
```

### CLI Flags

| Flag | Description |
|------|-------------|
| `--demo` | Process sample invoices without email credentials |
| `--no-ui` | Disable Rich dashboard, use plain print logging |

---

## Demo Mode

Demo mode (`--demo`) processes three sample invoices from `data/sample_invoices/`.
The checked-in original PDFs are prompt-aligned. If Windows/OneDrive blocks a future in-place regeneration, `generate_invoices.py` writes `*.generated.pdf` fallbacks and demo mode prefers those automatically:

| Invoice | Scenario | Expected Result |
|---------|----------|----------------|
| `invoice_valid.pdf` | Complete, compliant shipment | Pushed to DP World API |
| `invoice_missing_hs.pdf` | Missing HS code, incomplete data | Follow-up email triggered |
| `invoice_overweight.pdf` | 35,000 kg in 20FT container | Follow-up email triggered |

---

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `OPENAI_API_KEY` | OpenAI API key | optional for mock demo, required for real OpenAI mode |
| `EMAIL_ADDRESS` | Gmail address for receiving invoices | *required for polling* |
| `EMAIL_PASSWORD` | Gmail App Password | *required for polling* |
| `IMAP_SERVER` | IMAP server address | `imap.gmail.com` |
| `SMTP_SERVER` | SMTP server address | `smtp.gmail.com` |
| `SMTP_PORT` | SMTP port | `587` |
| `MOCK_API_URL` | Mock API endpoint | `http://localhost:8000/api/v1/bookings` |
| `POLL_INTERVAL_SECONDS` | Email polling interval | `10` |

For Gmail, use a real 16-character App Password, not your normal account password. If it is copied with spaces, TradeSync AI now normalizes that formatting automatically.

---

## Pipeline Hardening

- **GPT structured output**: 3-attempt retry (structured → retry → raw JSON fallback)
- **FAISS confidence threshold**: Warns when HS code match confidence < 0.3
- **Follow-up limit**: Max 3 self-heal attempts before rejecting to manual review
- **Empty PDF handling**: Skips corrupt/empty PDFs with clear error logging
- **API timeout/retry**: 5s timeout with one retry on connection failure
- **Reply-aware persistence**: Saves thread state in a local SQLite audit store and can resume validation from reply corrections
- **Zero-key demo fallback**: Mock extraction, HS matching, and compliance when OpenAI is unavailable
- **Compliance guidelines**: Prevents false positives on documents, HS codes, and permits
