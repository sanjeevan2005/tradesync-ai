# Frontend Portal (Next.js)

This frontend is now a Next.js App Router project with a role-based portal UI.

## Run

1. Install dependencies:

```bash
cd frontend
npm install
```

2. Start development server:

```bash
npm run dev
```

3. Open:

- `http://127.0.0.1:3000`

## Build / Start

```bash
cd frontend
npm run build
npm run start
```

## Backend Requirement

The portal expects the API server at:

- `http://127.0.0.1:8001/api/v1`

Start backend first:

```bash
cd backend
../.venv/bin/python -m uvicorn api_server:app --port 8001
```

## Login Accounts (Demo)

- Client: `client.demo` / `client123`
- Client: `client.alpha` / `client123`
- Logistics: `logistics.admin` / `logistics123`

## Features

- Enterprise-style role-based dashboard in Next.js
- Client request creation with multi-PDF upload
- Async separate processing per uploaded PDF
- Client request queue, timeline, and payload inspector
- Logistics control center with KPIs, queue filters, thread details, and customer aggregates

## Legacy

Previous static dashboards are preserved in `frontend/legacy-dashboard/`.
