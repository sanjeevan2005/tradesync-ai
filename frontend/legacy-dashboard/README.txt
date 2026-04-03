TradeSync UI (Day 1 local dashboard)

Run backend API:
1) source venv/bin/activate
2) uvicorn api_server:app --port 8001

Open UI:
- Open tradesync-ui/index.html in browser, or
- Serve folder for cleaner CORS/file access:
  python -m http.server 5173 --directory tradesync-ui
  then visit http://localhost:5173

What this dashboard shows:
- Incoming thread queue with statuses
- Selected thread details and approval metadata
- Event timeline from thread history
- Latest booking payload JSON
- Customer-wise aggregates (threads/completed/follow-ups/rejected)
