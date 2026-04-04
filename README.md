<p align="center">
  <img src="https://img.shields.io/badge/TradeSync-AI-0066FF?style=for-the-badge&logoColor=white" alt="TradeSync AI" height="40"/>
</p>

<h1 align="center">TradeSync AI</h1>

<p align="center">
  <strong>Autonomous AI-Powered Trade Pre-Clearance & Compliance Engine</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white"/>
  <img src="https://img.shields.io/badge/FastAPI-0.115+-009688?style=flat-square&logo=fastapi&logoColor=white"/>
  <img src="https://img.shields.io/badge/React-18+-61DAFB?style=flat-square&logo=react&logoColor=black"/>
  <img src="https://img.shields.io/badge/TypeScript-5+-3178C6?style=flat-square&logo=typescript&logoColor=white"/>
  <img src="https://img.shields.io/badge/LangGraph-Agentic_Pipeline-FF6F00?style=flat-square"/>
  <img src="https://img.shields.io/badge/FAISS-Vector_Search-blue?style=flat-square"/>
  <img src="https://img.shields.io/badge/PostgreSQL-Persistent-4169E1?style=flat-square&logo=postgresql&logoColor=white"/>
  <img src="https://img.shields.io/badge/License-MIT-green?style=flat-square"/>
</p>

<p align="center">
  TradeSync AI eliminates the manual bottleneck in international trade compliance. It autonomously ingests shipping invoices, classifies goods using AI-powered HS code matching, validates customs compliance against live regulatory rules, and orchestrates the full clearance lifecycle — from document intake to cargo booking — with zero human intervention for compliant shipments.
</p>

---

## The Problem

International trade pre-clearance is a **$2.3 trillion pain point**. Every cross-border shipment requires:

- Manual extraction of invoice data (shipper, consignee, line items, weights)
- HS code classification against 10,000+ tariff categories
- Compliance validation against country-specific customs rules
- Back-and-forth email chains for document corrections
- Manual booking submissions to cargo/freight systems

A single shipment takes **45-90 minutes** of human effort. Errors cause delays, fines, and seized cargo. The industry processes **billions** of shipments annually, yet most compliance workflows still run on email + spreadsheets.

## The Solution

TradeSync AI is a **fully autonomous pre-clearance agent** that reduces shipment processing from 45+ minutes to **under 30 seconds** — with higher accuracy than manual review.

### Key Capabilities

| Capability | Description |
|---|---|
| **Intelligent Document Extraction** | GPT-4o-powered structured extraction from PDF invoices — shipper/consignee addresses, line items, weights, declared values, with heuristic backfill for missing fields |
| **AI HS Code Classification** | FAISS vector similarity search over 5,000+ HS code descriptions using OpenAI embeddings, with confidence scoring and low-confidence flagging |
| **Automated Compliance Validation** | Real-time validation against customs rulebook — restricted goods detection, weight limit enforcement, documentation completeness checks |
| **Self-Healing Email Loop** | Non-compliant shipments trigger automated clarification emails with specific correction requests; replies are parsed and re-processed (up to 3 rounds) |
| **Cargo API Integration** | Compliant shipments auto-submit structured booking payloads to freight/cargo systems with collision-resistant reference generation |
| **Role-Based Portal** | Full-featured web dashboard for Clients (submit shipments, track status) and Logistics Operators (review, approve/reject, analytics) |
| **Real-Time Analytics** | Weekly/monthly volume trends, trade corridor analysis, compliance rate tracking, and activity timelines |

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              TRADESYNC AI PLATFORM                              │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│  ┌──────────────┐     ┌──────────────────────────────────────────────────────┐  │
│  │  INTAKE LAYER │     │           AGENTIC AI PIPELINE (LangGraph)            │  │
│  │              │     │                                                      │  │
│  │ ┌──────────┐ │     │  ┌───────────┐  ┌──────────┐  ┌──────────────────┐  │  │
│  │ │  Portal  │─┼────▶│  │  Ingest & │  │Classify  │  │    Validate      │  │  │
│  │ │  Upload  │ │     │  │  Extract  │─▶│ HS Codes │─▶│   Compliance     │  │  │
│  │ └──────────┘ │     │  │ (GPT-4o)  │  │ (FAISS)  │  │  (Rules Engine)  │  │  │
│  │              │     │  └───────────┘  └──────────┘  └────────┬─────────┘  │  │
│  │ ┌──────────┐ │     │                                        │            │  │
│  │ │  Email   │─┼────▶│                          ┌─────────────┼──────────┐ │  │
│  │ │  Inbox   │ │     │                          │             │          │ │  │
│  │ └──────────┘ │     │                    Compliant?     Non-Compliant?  │ │  │
│  │              │     │                          │             │          │ │  │
│  │ ┌──────────┐ │     │                     ▼             ▼          │ │  │
│  │ │   API    │─┼────▶│              ┌──────────┐  ┌──────────────┐  │ │  │
│  │ │  Direct  │ │     │              │ Push to  │  │  Self-Heal   │  │ │  │
│  │ └──────────┘ │     │              │  Ledger  │  │ Email Loop   │  │ │  │
│  └──────────────┘     │              │  & Book  │  │ (Auto-Reply) │  │ │  │
│                       │              └──────────┘  └──────────────┘  │ │  │
│                       └──────────────────────────────────────────────┘ │  │
│                                                                         │  │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │                        DATA & PERSISTENCE LAYER                      │   │
│  │                                                                      │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌────────────┐  ┌───────────┐  │   │
│  │  │  PostgreSQL  │  │    FAISS     │  │  Customs   │  │   HS Code │  │   │
│  │  │  Thread &    │  │   Vector    │  │  Rulebook  │  │  Database  │  │   │
│  │  │  Event Store │  │   Index     │  │   (JSON)   │  │  (5000+)  │  │   │
│  │  └──────────────┘  └──────────────┘  └────────────┘  └───────────┘  │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────────────────┐   │
│  │                      PRESENTATION LAYER (React + shadcn/ui)          │   │
│  │                                                                      │   │
│  │  ┌────────────┐  ┌───────────┐  ┌──────────┐  ┌──────────────────┐  │   │
│  │  │  Client    │  │ Logistics │  │ Shipment │  │    Analytics     │  │   │
│  │  │ Dashboard  │  │ Dashboard │  │  Detail  │  │   (Charts &     │  │   │
│  │  │ & Submit   │  │ & Review  │  │  & Logs  │  │    Corridors)   │  │   │
│  │  └────────────┘  └───────────┘  └──────────┘  └──────────────────┘  │   │
│  └──────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Pipeline Flow (LangGraph State Machine)

```
                    ┌─────────────────┐
                    │   PDF Invoice   │
                    │   (Email/Portal) │
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │  ingest_and_    │  GPT-4o structured extraction
                    │  extract        │  + heuristic backfill
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │  classify_      │  FAISS vector similarity
                    │  hs_codes       │  OpenAI text-embedding-3-small
                    └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │  validate_      │  Customs rulebook engine
                    │  compliance     │  Weight/restriction/doc checks
                    └────────┬────────┘
                             │
                ┌────────────┴────────────┐
                │                         │
       ┌────────▼────────┐      ┌────────▼────────┐
       │  push_to_ledger │      │  self_heal_     │
       │  (Book Cargo)   │      │  email          │
       │  ✅ Approved     │      │  ❌ → Clarify    │
       └─────────────────┘      └────────┬────────┘
                                         │
                                    (Auto-retry
                                     up to 3x)
```

---

## Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| **AI Orchestration** | LangGraph + LangChain | Stateful multi-step agentic pipeline with conditional branching |
| **LLM** | GPT-4o (OpenAI) | Structured invoice data extraction with Pydantic schema enforcement |
| **Vector Search** | FAISS + OpenAI Embeddings | Semantic HS code classification over 5,000+ tariff descriptions |
| **Backend API** | FastAPI + Uvicorn | Async REST API with JWT auth, file upload, real-time analytics |
| **Database** | PostgreSQL | Thread/event store with immutable audit trail, batch-optimized queries |
| **Frontend** | React 18 + TypeScript + Vite | Component-driven UI with shadcn/ui, Radix primitives, Tailwind CSS |
| **Charts** | Recharts | Interactive analytics visualizations (volume trends, corridors) |
| **Auth** | bcrypt + PyJWT | Secure password hashing and stateless JWT token auth |
| **PDF Processing** | pdfplumber + PyMuPDF | Dual-engine PDF text extraction for maximum coverage |
| **Email Engine** | IMAP/SMTP | Automated email polling, reply parsing, and clarification dispatch |
| **Deployment** | Railway + Vercel | Backend on Railway (Docker), Frontend on Vercel (Edge) |

---

## Demo

### Client Dashboard — Submit & Track Shipments
> Clients upload PDF invoices, track processing status in real-time, and receive automated compliance decisions.

### Logistics Dashboard — Review & Approve
> Logistics operators see all shipments across clients, filter by status/risk, approve or reject with one click, and monitor trade corridors.

### AI Pipeline — Autonomous Processing
> Invoices are processed end-to-end in <30 seconds: extraction → classification → compliance → booking/clarification — fully autonomous.

---

## Running Locally — Step-by-Step Guide

### Prerequisites

Before you begin, make sure you have the following installed on your machine:

| Tool | Version | Check Command | Install Guide |
|---|---|---|---|
| **Python** | 3.11 or higher | `python3 --version` | [python.org/downloads](https://www.python.org/downloads/) |
| **Node.js** | 18 or higher | `node --version` | [nodejs.org](https://nodejs.org/) |
| **npm** | 9 or higher | `npm --version` | Comes with Node.js |
| **PostgreSQL** | 14 or higher | `psql --version` | [postgresql.org/download](https://www.postgresql.org/download/) or use a hosted provider like [Supabase](https://supabase.com) |
| **Git** | Any recent version | `git --version` | [git-scm.com](https://git-scm.com/) |

---

### Step 1: Clone the Repository

```bash
git clone https://github.com/deepanjan1011/tradesync-ai.git
cd tradesync-ai
```

---

### Step 2: Set Up the Python Virtual Environment

Create and activate a virtual environment from the project root:

```bash
python3 -m venv .venv
```

**Activate it:**

- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  ```
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **Windows (CMD):**
  ```cmd
  .\.venv\Scripts\activate.bat
  ```

You should see `(.venv)` in your terminal prompt confirming the virtual environment is active.

---

### Step 3: Install Backend Dependencies

```bash
cd backend
pip install --upgrade pip
pip install -r requirements.txt
```

This installs FastAPI, LangGraph, LangChain, FAISS, pdfplumber, psycopg2, and all other backend dependencies.

---

### Step 4: Set Up the PostgreSQL Database

You need a running PostgreSQL instance. You can either:

**Option A — Local PostgreSQL:**
```bash
# Create a new database
psql -U postgres -c "CREATE DATABASE tradesync_db;"

# Enable the pgcrypto extension (required for UUID generation)
psql -U postgres -d tradesync_db -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
```

**Option B — Hosted (Supabase, Neon, Railway, etc.):**
Use the connection string provided by your hosting provider. The `pgcrypto` extension is typically enabled by default.

> **Note:** The backend auto-creates all required tables (`users`, `threads`, `thread_events`, `message_index`) on first startup — no manual migration step is needed.

---

### Step 5: Configure Environment Variables

From inside the `backend/` directory:

```bash
cp .env.example .env
```

Open `backend/.env` in your editor and fill in the required values:

```env
# REQUIRED — PostgreSQL connection string
DATABASE_URL=postgresql://postgres:yourpassword@localhost:5432/tradesync_db

# REQUIRED — Secret key for JWT authentication (use any random 32+ character string)
JWT_SECRET=your-secret-key-min-32-chars-recommended

# RECOMMENDED — Enables AI-powered extraction and HS code classification
# Without this, the system falls back to mock/demo extraction
OPENAI_API_KEY=sk-...
```

**Optional variables** (only needed for specific features):

```env
# Email polling (only if you want the email intake feature)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-app-password

# Mock cargo API URL (defaults to http://localhost:8000 if not set)
MOCK_API_URL=http://localhost:8000
```

---

### Step 6: Start the Backend API Server

Open **Terminal 1** and run:

```bash
cd backend
../.venv/bin/python -m uvicorn api_server:app --host 127.0.0.1 --port 8001
```

You should see output like:
```
INFO:     Uvicorn running on http://127.0.0.1:8001
INFO:     Application startup complete.
```

On first startup, the backend will:
- Connect to PostgreSQL and create tables if they don't exist
- Create demo user accounts automatically
- Pre-warm the thread store cache

**Verify it's working:** Open http://127.0.0.1:8001/api/v1/health in your browser — you should get a JSON response.

---

### Step 7: Start the Mock Cargo API (Recommended for Demo)

Open **Terminal 2** and run:

```bash
cd backend
../.venv/bin/python -m uvicorn mock_cargoes_api:app --host 127.0.0.1 --port 8000
```

This simulates the external freight/cargo booking system. When the AI pipeline approves a compliant shipment, it pushes the booking payload to this API.

> **Note:** If you skip this step, the backend will gracefully fall back to offline mode — shipments will still be processed and marked as approved, but without a live cargo booking confirmation.

---

### Step 8: Install Frontend Dependencies

Open **Terminal 3** and run:

```bash
cd tradesync-frontend-main
npm install
```

This installs React, TypeScript, Vite, shadcn/ui components, Recharts, and all frontend dependencies.

---

### Step 9: Start the Frontend Development Server

In the same terminal:

```bash
npm run dev
```

You should see:
```
  VITE v5.x.x  ready in XXXms

  ➜  Local:   http://localhost:8080/
```

---

### Step 10: Open the Application

Navigate to **http://localhost:8080** in your browser.

Log in with one of the pre-created demo accounts:

| Role | Email | Password | What You Can Do |
|---|---|---|---|
| **Client** | `client.demo@example.com` | `client123` | Upload invoices, track shipments, view your compliance status |
| **Client** | `alpha.exports@example.com` | `client123` | Same as above (separate client account for multi-tenant testing) |
| **Logistics** | `logistics.ops@tradesync.local` | `logistics123` | View all shipments across clients, approve/reject, analytics dashboard |

---

### Step 11: Test the Full Pipeline (End-to-End Demo)

1. **Log in as a Client** (`client.demo@example.com` / `client123`)
2. **Navigate to "New Shipment"** and upload a PDF trade invoice
3. **Watch the AI pipeline process it** — the system will extract data, classify HS codes, and validate compliance in real-time
4. **Check "My Requests"** to see the shipment status update (Approved / Needs Clarification)
5. **Log in as Logistics** (`logistics.ops@tradesync.local` / `logistics123`) to see the shipment appear on the Logistics Dashboard with full details and event timeline
6. **Explore Analytics** — view weekly/monthly trends, trade corridors, and compliance rates

---

### Summary of Running Services

Once everything is running, you should have three terminals active:

| Terminal | Service | URL | Purpose |
|---|---|---|---|
| Terminal 1 | Backend API | http://127.0.0.1:8001 | FastAPI server — auth, shipments, analytics |
| Terminal 2 | Mock Cargo API | http://127.0.0.1:8000 | Simulated freight booking endpoint |
| Terminal 3 | Frontend | http://127.0.0.1:8080 | React dashboard UI |

---

### Troubleshooting

<details>
<summary><strong>ModuleNotFoundError: psycopg2</strong></summary>

Make sure you're using the virtual environment:
```bash
source .venv/bin/activate  # or .\.venv\Scripts\activate on Windows
cd backend && pip install -r requirements.txt
```
</details>

<details>
<summary><strong>Backend: "No module named 'app'"</strong></summary>

Run uvicorn from inside the `backend/` directory and use `api_server:app` (not `app.main:app`):
```bash
cd backend
../.venv/bin/python -m uvicorn api_server:app --port 8001
```
</details>

<details>
<summary><strong>Frontend: ERR_CONNECTION_REFUSED on login</strong></summary>

The backend is not running or is on a different port. Ensure:
- Backend is running on `127.0.0.1:8001`
- The frontend API base in `tradesync-frontend-main/src/lib/api.ts` points to the same address
</details>

<details>
<summary><strong>"Request timed out after 7000ms" on shipment submission</strong></summary>

Large PDF processing can exceed the default timeout. The submission flow uses an extended timeout automatically, but if issues persist, ensure your `OPENAI_API_KEY` is set — mock extraction is faster but the real pipeline may take a few seconds.
</details>

<details>
<summary><strong>FAISS index build fails</strong></summary>

This happens if `OPENAI_API_KEY` is not set. The system will fall back to mock HS classification automatically. To use the real FAISS vector search, set your OpenAI API key in `backend/.env`.
</details>

---

## Project Structure

```
tradesync-ai/
├── backend/
│   ├── api_server.py          # FastAPI app — auth, portal, analytics, shipment APIs
│   ├── graph_orchestrator.py  # LangGraph pipeline — 5-node agentic state machine
│   ├── thread_store.py        # PostgreSQL thread/event persistence layer
│   ├── tools_and_rag.py       # FAISS index, HS code classification, PDF extraction
│   ├── auth.py                # bcrypt password hashing + JWT token management
│   ├── models.py              # Pydantic v2 schemas (Address, LineItem, TradeState)
│   ├── email_client.py        # IMAP polling + SMTP reply dispatch
│   ├── reply_parser.py        # Structured parsing of clarification responses
│   ├── mock_cargoes_api.py    # Simulated freight/cargo booking API
│   ├── mock_llm.py            # Offline fallback extraction/classification
│   └── data/
│       ├── hs_codes.json      # 5,000+ HS tariff code database
│       └── customs_rulebook.json  # Compliance rules engine dataset
├── tradesync-frontend-main/
│   └── src/
│       ├── pages/
│       │   ├── ClientDashboard.tsx   # Client summary + KPIs
│       │   ├── AgentDashboard.tsx    # Logistics operator overview
│       │   ├── MyRequests.tsx        # Filterable shipment table
│       │   ├── NewShipment.tsx       # PDF upload + submission form
│       │   └── LoginPage.tsx         # Role-based authentication
│       ├── components/
│       │   ├── ui/                   # shadcn/ui component library
│       │   ├── StatusBadge.tsx       # Dynamic status indicators
│       │   ├── RiskBadge.tsx         # Compliance risk visualization
│       │   └── NotificationsPopover.tsx  # Real-time activity feed
│       └── lib/
│           └── api.ts               # API client with auth headers & timeout handling
└── tests/                           # Backend + frontend test suites
```

---

## API Reference

### Authentication
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/auth/login` | Authenticate and receive JWT |
| `POST` | `/api/v1/auth/register` | Create new user account |
| `GET` | `/api/v1/auth/me` | Get current user profile |

### Shipment Operations
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/portal/requests` | Submit PDF invoice for AI processing |
| `GET` | `/api/v1/portal/shipments` | List all shipments (filtered by role) |
| `GET` | `/api/v1/portal/shipments/:id` | Get shipment detail + event timeline |
| `POST` | `/api/v1/portal/shipments/:id/approve` | Approve shipment (Logistics only) |
| `POST` | `/api/v1/portal/shipments/:id/reject` | Reject shipment (Logistics only) |
| `POST` | `/api/v1/portal/shipments/:id/clarify` | Request clarification from client |

### Analytics
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/v1/portal/analytics/summary` | KPI summary (total, pending, approved) |
| `GET` | `/api/v1/portal/analytics/weekly` | Weekly volume trend data |
| `GET` | `/api/v1/portal/analytics/monthly` | Monthly volume trend data |
| `GET` | `/api/v1/portal/analytics/corridors` | Top trade corridors by volume |
| `GET` | `/api/v1/portal/activity` | Real-time activity feed |

---

## How the AI Pipeline Works

### 1. Ingest & Extract
The pipeline receives a PDF invoice and uses **GPT-4o with structured output** (Pydantic schema enforcement) to extract:
- Shipper & consignee details (name, address, country, contact)
- Line items (description, quantity, weight, declared value, currency)
- Shipping metadata (container type, port of loading/discharge)

A **heuristic backfill engine** then recovers fields the LLM missed — email addresses, phone numbers, country of origin — using regex pattern matching on the raw PDF text.

### 2. HS Code Classification
Each line item's description is embedded using **OpenAI text-embedding-3-small** and searched against a **FAISS vector index** of 5,000+ HS code descriptions. The system returns:
- Best-match HS code with confidence score
- Low-confidence flagging (threshold: 0.3) for human review
- Fallback to declared HS codes when available

### 3. Compliance Validation
The extracted and classified data is validated against a **customs rulebook**:
- Restricted goods detection (sanctioned items, controlled substances)
- Container weight limit enforcement (20FT/40FT dry & reefer configurations)
- Documentation completeness (missing addresses, contact info, HS codes)
- Country-specific trade corridor rules

### 4. Decision Routing
- **Compliant**: Auto-generates a structured booking payload and pushes to the cargo API. Shipment marked as approved with a unique booking reference (`TS-YYYYMMDD-XXXXXXXX`).
- **Non-Compliant**: Triggers the self-healing email loop — sends a targeted clarification request listing the specific compliance issues. Parses the reply and re-runs the pipeline (up to 3 iterations).

---

## Scalability

TradeSync AI is designed for production-scale trade operations:

- **Stateless API layer** — horizontally scalable behind any load balancer
- **PostgreSQL with batch-optimized queries** — handles thousands of concurrent threads
- **FAISS index built once, loaded from disk** — sub-millisecond HS code lookups at any scale
- **Immutable event sourcing** — full audit trail for every shipment, every state transition
- **Containerized deployment** — Docker on Railway with auto-scaling, frontend on Vercel Edge CDN
- **Offline-capable** — mock LLM and offline fallback paths ensure the system operates without external API dependencies

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `JWT_SECRET` | Yes | Secret key for JWT token signing |
| `OPENAI_API_KEY` | No* | OpenAI API key (falls back to mock extraction without it) |
| `EMAIL_ADDRESS` | No | IMAP email address for inbox polling |
| `EMAIL_PASSWORD` | No | Email password for IMAP/SMTP |
| `IMAP_SERVER` | No | IMAP server hostname |
| `SMTP_SERVER` | No | SMTP server hostname |
| `MOCK_API_URL` | No | Cargo API endpoint (defaults to localhost:8000) |

*\*Required for production AI pipeline; system operates in demo mode with mock extraction without it.*

---

## Testing

```bash
# Backend tests
cd backend && python -m pytest -q

# Frontend build validation
cd tradesync-frontend-main && npm run build

# Frontend unit tests
cd tradesync-frontend-main && npm run test
```

---

## Deployment

The platform is deployed as a split architecture for optimal performance:

- **Backend**: Railway (Docker container, auto-deploy from `main`)
- **Frontend**: Vercel (Edge deployment, instant global CDN)
- **Database**: Supabase PostgreSQL (managed, with connection pooling)

---

<p align="center">
  Built with LangGraph, FastAPI, React, and a lot of coffee.<br/>
  <strong>TradeSync AI</strong> — Making global trade frictionless.
</p>
