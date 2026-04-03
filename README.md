# TradeSync AI Monorepo Layout

This repo is split into two top-level folders:

- `backend/`: Python processing engine, email workflow, APIs, tests, data
- `frontend/`: Next.js enterprise portal UI (client + logistics)

## Quick Start

### 1) Backend API

```bash
cd backend
../.venv/bin/python -m uvicorn api_server:app --port 8001
```

### 2) Mock Cargo API (optional for demo)

```bash
cd backend
../.venv/bin/python -m uvicorn mock_cargoes_api:app --port 8000
```

### 3) Frontend Portal (Next.js)

```bash
cd frontend
npm install
npm run dev
```

Open: `http://127.0.0.1:3000`

## Portal Login Accounts

- Client: `client.demo` / `client123`
- Client: `client.alpha` / `client123`
- Logistics: `logistics.admin` / `logistics123`

## Features

- Next.js role-based enterprise dashboard
- Client multi-PDF request submission
- Async per-file request processing via backend
- Logistics command view for all users and request states
- Request timelines, payload inspection, and customer aggregates
- Email workflow compatibility retained via backend pipeline

## Backend Tests

```bash
cd backend
../.venv/bin/python -m pytest -q
```
