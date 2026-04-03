# TradeSync AI

TradeSync AI is an autonomous pre-clearance platform for import/export workflows. It combines:

- an AI processing engine (invoice extraction, HS enrichment, compliance checks, approval/follow-up logic),
- a FastAPI backend for portal and workflow APIs,
- a role-based web portal for Client and Logistics users,
- and a persistent PostgreSQL-backed thread/event store.

This README is the single end-to-end runbook for the current codebase.

## 1. Current Monorepo Layout

At root, this repository currently includes:

- `backend/` (primary backend runtime)
- `tradesync-frontend-main/` (primary frontend runtime, Vite + React)
- `frontend/` (legacy/alternate Next.js frontend scaffold)
- `main.py` (root wrapper entry for the backend email engine)

Primary path for day-to-day development:

- Backend API: `backend/`
- Frontend UI: `tradesync-frontend-main/`

## 2. What The System Does (End-to-End)

1. A shipment request arrives either from:
	 - portal upload (`POST /api/v1/portal/requests`), or
	 - email flow (`backend/main.py` polling/demo).
2. Pipeline extracts structured invoice data.
3. HS codes are enriched/classified.
4. Compliance checks determine whether request is compliant.
5. If compliant: request is pushed to cargo API flow and marked approved.
6. If non-compliant: clarification/follow-up is triggered.
7. Portal surfaces live shipment status, analytics, timelines, and activity logs.

## 3. Major Updated Files And Responsibilities

### Backend core

- `backend/api_server.py`
	- FastAPI app for auth, portal uploads, shipments, analytics, and activity APIs.
	- Startup pre-warm and demo user bootstrapping.
- `backend/graph_orchestrator.py`
	- AI pipeline orchestration and external API push logic.
	- Includes offline fallback when mock cargo API is unreachable.
- `backend/thread_store.py`
	- PostgreSQL-backed thread/event persistence.
	- Optimized batch retrieval paths used by portal endpoints.
- `backend/auth.py`
	- Auth DB access, password hashing (`bcrypt`), JWT issue/verify (`PyJWT`).
- `backend/main.py`
	- Email polling/demo CLI mode.

### Frontend core (active)

- `tradesync-frontend-main/src/lib/api.ts`
	- API client, auth headers, endpoint wrappers, timeout handling.
- `tradesync-frontend-main/src/pages/AgentDashboard.tsx`
	- Logistics dashboard/all-shipments UI, filters, card/chart loading states.
- `tradesync-frontend-main/src/pages/ClientDashboard.tsx`
	- Client summary dashboard.
- `tradesync-frontend-main/src/pages/MyRequests.tsx`
	- Client request table with filters and debounced search.
- `tradesync-frontend-main/src/components/AgentLayout.tsx`
- `tradesync-frontend-main/src/components/ClientLayout.tsx`
	- Shared top-level layouts and header/nav behavior.

## 4. Runtime Architecture

### Services

- Backend API server: `http://127.0.0.1:8001`
- Frontend (Vite): `http://127.0.0.1:8080`
- Mock cargo API (optional but recommended in demos): `http://127.0.0.1:8000`

### API base used by frontend

Frontend API base is currently:

- `http://127.0.0.1:8001/api/v1`

Defined in:

- `tradesync-frontend-main/src/lib/api.ts`

## 5. Prerequisites

- Python 3.11+ (project currently runs in 3.13 venv in this workspace)
- Node.js 18+ and npm
- PostgreSQL-compatible connection URL (local Postgres or hosted like Supabase)

## 6. Environment Variables

Use `backend/.env` (copy from `backend/.env.example` then add missing fields).

Required/important variables:

- `DATABASE_URL`
	- Used by `backend/auth.py` and `backend/thread_store.py`
- `JWT_SECRET`
	- Used for signing portal JWTs

Optional/feature-specific variables:

- `OPENAI_API_KEY`
	- Optional for mock/demo flows, required for real OpenAI-backed paths
- `EMAIL_ADDRESS`, `EMAIL_PASSWORD`, `IMAP_SERVER`, `SMTP_SERVER`, `SMTP_PORT`
	- Needed for real email polling mode
- `MOCK_API_URL`
	- Defaults to `http://localhost:8000/api/v1/bookings`
- `POLL_INTERVAL_SECONDS`

Important:

- Do not commit real `.env` secrets to git.
- If using your own Postgres, ensure `gen_random_uuid()` is available (typically via `pgcrypto`).

## 7. Complete Setup (From Scratch)

From repo root:

```bash
# 1) Python env
python3 -m venv .venv
source .venv/bin/activate

# 2) Backend deps
cd backend
pip install --upgrade pip
pip install -r requirements.txt

# 3) Configure backend env
cp .env.example .env
# then edit backend/.env with DATABASE_URL + JWT_SECRET + optional keys

# 4) Frontend deps
cd ../tradesync-frontend-main
npm install
```

## 8. Run The Project End-To-End

Open separate terminals.

### Terminal A: Backend API

```bash
cd backend
../.venv/bin/python -m uvicorn api_server:app --host 127.0.0.1 --port 8001
```

### Terminal B: Mock Cargo API (recommended for demo)

```bash
cd backend
../.venv/bin/python -m uvicorn mock_cargoes_api:app --host 127.0.0.1 --port 8000
```

### Terminal C: Frontend (active)

```bash
cd tradesync-frontend-main
npm run dev
```

Open:

- `http://127.0.0.1:8080`

## 9. Demo Accounts (Portal)

These are auto-created by backend startup if absent:

- Client: `client.demo@example.com` / `client123`
- Client: `alpha.exports@example.com` / `client123`
- Logistics: `logistics.ops@tradesync.local` / `logistics123`

## 10. Optional: Email Engine Mode

For CLI email/demo pipeline mode (separate from portal API server):

From `backend/`:

```bash
../.venv/bin/python main.py --demo --no-ui
```

Or from repo root wrapper:

```bash
./.venv/bin/python main.py --demo --no-ui
```

Use real IMAP polling only after setting email credentials in `backend/.env`.

## 11. API Surface (Core Endpoints)

Auth:

- `GET /api/v1/health`
- `POST /api/v1/auth/login`
- `POST /api/v1/auth/register`
- `GET /api/v1/auth/me`

Portal requests and shipment ops:

- `POST /api/v1/portal/requests`
- `GET /api/v1/portal/shipments`
- `GET /api/v1/portal/shipments/{thread_id}`
- `POST /api/v1/portal/shipments/{thread_id}/approve`
- `POST /api/v1/portal/shipments/{thread_id}/reject`
- `POST /api/v1/portal/shipments/{thread_id}/clarify`

Analytics and activity:

- `GET /api/v1/portal/analytics/summary`
- `GET /api/v1/portal/analytics/weekly`
- `GET /api/v1/portal/analytics/monthly`
- `GET /api/v1/portal/analytics/corridors`
- `GET /api/v1/portal/activity`

Thread introspection:

- `GET /api/v1/portal/threads`
- `GET /api/v1/portal/threads/{thread_id}`
- `GET /api/v1/portal/threads/{thread_id}/events`

## 12. Data Model Summary

Main tables used by runtime:

- `users`
	- portal identities (client/logistics)
- `threads`
	- shipment/thread snapshots + current status + extracted payload blobs
- `thread_events`
	- immutable event timeline for each thread
- `message_index`
	- message-id to thread-id mapping for reply linkage

## 13. Seed Synthetic Data For UI Testing

You can seed synthetic rows per sender email to fill dashboards/tables.

Example verification query:

```sql
SELECT latest_processing_status, COUNT(*)
FROM threads
WHERE lower(sender_email) = lower('user@example.com')
GROUP BY latest_processing_status
ORDER BY latest_processing_status;
```

If you want script-based seeding, use the same pattern already used in this workspace:

- insert into `threads`
- insert corresponding `thread_events` (`incoming`, `pipeline_result`)
- insert `message_index` records

## 14. Testing And Validation

Backend:

```bash
cd backend
../.venv/bin/python -m pytest -q
```

Frontend:

```bash
cd tradesync-frontend-main
npm run build
```

## 15. Troubleshooting

### `ModuleNotFoundError: psycopg2`

Install backend deps in active venv:

```bash
cd backend
../.venv/bin/pip install -r requirements.txt
```

### `No module named 'app'` with uvicorn

Use:

```bash
cd backend
../.venv/bin/python -m uvicorn api_server:app --port 8001
```

Do not use `app.main:app` in this repo.

### `ERR_CONNECTION_REFUSED` from frontend auth/login

Backend API is not listening on expected host/port.

- Confirm backend on `127.0.0.1:8001`
- Confirm frontend uses same API base (`src/lib/api.ts`)

### `API POST attempt ... Connection refused`

Mock cargo API is down or unreachable.

Either:

- start mock API on `:8000`, or
- rely on offline fallback behavior in `graph_orchestrator.py` for local acceptance flow.

### `Request timed out after 7000ms`

- Default API timeout is 7s for normal requests.
- Submission flow now uses a higher timeout (`SUBMISSION_TIMEOUT_MS`) in frontend API client.

### DNS errors to hosted Postgres

Temporary network/DNS issues can happen with hosted DB endpoints. Retry once and verify local DNS/network access.

## 16. Legacy Frontend Note

`frontend/` contains a Next.js app scaffold and can still be run independently, but current active portal development in this repository is on:

- `tradesync-frontend-main/`

Use that folder for the Client and Agent UI discussed in this README.

## 17. Recommended Daily Dev Commands

From repo root, typical workflow:

```bash
# Terminal 1
cd backend && ../.venv/bin/python -m uvicorn api_server:app --host 127.0.0.1 --port 8001

# Terminal 2
cd backend && ../.venv/bin/python -m uvicorn mock_cargoes_api:app --host 127.0.0.1 --port 8000

# Terminal 3
cd tradesync-frontend-main && npm run dev
```

Then browse:

- `http://127.0.0.1:8080`

---

If you want, this README can be split into:

- `README.md` (high-level)
- `docs/setup.md` (environment + run)
- `docs/api.md` (endpoint reference)
- `docs/ops.md` (troubleshooting and seeding)

for easier long-term maintenance.
