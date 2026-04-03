const API_BASE = 'http://localhost:8001/api/v1';
const POLL_MS = 3000;

const state = {
  threads: [],
  customers: [],
  selectedThreadId: '',
  selectedThread: null,
  selectedEvents: [],
  statusFilter: '',
  senderFilter: '',
  error: '',
  lastRefresh: '',
};

function statusClass(status) {
  const normalized = String(status || '').toLowerCase().replace(/\s+/g, '-');
  return `status status-${normalized}`;
}

async function fetchJson(path) {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) {
    throw new Error(`API ${response.status}: ${path}`);
  }
  return response.json();
}

async function refreshAll() {
  try {
    const statusParam = state.statusFilter ? `&status=${encodeURIComponent(state.statusFilter)}` : '';
    const senderParam = state.senderFilter ? `&sender=${encodeURIComponent(state.senderFilter)}` : '';

    const [threadsRes, customersRes] = await Promise.all([
      fetchJson(`/threads?limit=120${statusParam}${senderParam}`),
      fetchJson('/customers?limit=5000'),
    ]);

    state.threads = threadsRes.items || [];
    state.customers = customersRes.items || [];

    if (!state.selectedThreadId && state.threads.length) {
      state.selectedThreadId = state.threads[0].thread_id;
    }

    if (state.selectedThreadId) {
      const [threadDetail, eventsDetail] = await Promise.all([
        fetchJson(`/threads/${encodeURIComponent(state.selectedThreadId)}`),
        fetchJson(`/threads/${encodeURIComponent(state.selectedThreadId)}/events?limit=120`),
      ]);
      state.selectedThread = threadDetail;
      state.selectedEvents = eventsDetail.events || [];
    } else {
      state.selectedThread = null;
      state.selectedEvents = [];
    }

    state.error = '';
    state.lastRefresh = new Date().toLocaleTimeString();
  } catch (error) {
    state.error = error.message;
  }

  render();
}

function handleSelectThread(threadId) {
  state.selectedThreadId = threadId;
  refreshAll();
}

function renderThreadRows() {
  if (!state.threads.length) {
    return '<tr><td colspan="6">No thread data available yet.</td></tr>';
  }

  return state.threads
    .map((thread) => {
      const isActive = thread.thread_id === state.selectedThreadId;
      return `
        <tr class="row-clickable" data-thread-id="${thread.thread_id}" style="${isActive ? 'background: rgba(61,165,255,0.15);' : ''}">
          <td><span class="badge">${thread.thread_id.slice(0, 8)}</span></td>
          <td>${thread.sender_email || 'unknown'}</td>
          <td>${thread.subject || ''}</td>
          <td><span class="${statusClass(thread.latest_processing_status)}">${thread.latest_processing_status || 'NEW'}</span></td>
          <td>${thread.follow_up_count ?? 0}</td>
          <td>${thread.updated_at || ''}</td>
        </tr>
      `;
    })
    .join('');
}

function renderCustomerRows() {
  if (!state.customers.length) {
    return '<tr><td colspan="6">No customer aggregates yet.</td></tr>';
  }

  return state.customers
    .map(
      (customer) => `
        <tr>
          <td>${customer.sender_email || 'unknown'}</td>
          <td>${customer.thread_count ?? 0}</td>
          <td>${customer.completed_count ?? 0}</td>
          <td>${customer.follow_up_count ?? 0}</td>
          <td>${customer.rejected_count ?? 0}</td>
          <td>${customer.last_updated_at || ''}</td>
        </tr>
      `
    )
    .join('');
}

function renderEventRows() {
  if (!state.selectedEvents.length) {
    return '<tr><td colspan="4">No events for this thread yet.</td></tr>';
  }

  return state.selectedEvents
    .map(
      (event) => `
        <tr>
          <td>${event.timestamp || ''}</td>
          <td>${event.type || ''}</td>
          <td>${event.message_id || ''}</td>
          <td><div class="code-block">${escapeHtml(JSON.stringify(event.payload || {}, null, 2))}</div></td>
        </tr>
      `
    )
    .join('');
}

function escapeHtml(input) {
  return String(input)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;');
}

function renderPayload() {
  const payload = state.selectedThread?.latest_final_payload || {};
  return escapeHtml(JSON.stringify(payload, null, 2));
}

function renderThreadMeta() {
  const thread = state.selectedThread;
  if (!thread) {
    return '<div class="subtitle">Select a thread to inspect details.</div>';
  }

  return `
    <div class="kv">
      <div class="key">Thread ID</div><div>${thread.thread_id || ''}</div>
      <div class="key">Sender</div><div>${thread.sender_email || ''}</div>
      <div class="key">Subject</div><div>${thread.subject || ''}</div>
      <div class="key">Status</div><div><span class="${statusClass(thread.latest_processing_status)}">${thread.latest_processing_status || 'NEW'}</span></div>
      <div class="key">Follow-ups</div><div>${thread.follow_up_count ?? 0}</div>
      <div class="key">DP World Ref</div><div>${thread.last_dpworld_reference || 'N/A'}</div>
      <div class="key">Approval Msg ID</div><div>${thread.last_approval_message_id || 'N/A'}</div>
      <div class="key">Approved At</div><div>${thread.last_approved_at || 'N/A'}</div>
      <div class="key">Updated</div><div>${thread.updated_at || ''}</div>
    </div>
  `;
}

function attachHandlers() {
  const root = document.getElementById('root');

  root.querySelectorAll('[data-thread-id]').forEach((row) => {
    row.addEventListener('click', () => {
      handleSelectThread(row.getAttribute('data-thread-id'));
    });
  });

  const statusSelect = root.querySelector('#status-filter');
  if (statusSelect) {
    statusSelect.addEventListener('change', () => {
      state.statusFilter = statusSelect.value;
      refreshAll();
    });
  }

  const senderInput = root.querySelector('#sender-filter');
  if (senderInput) {
    senderInput.addEventListener('change', () => {
      state.senderFilter = senderInput.value.trim();
      refreshAll();
    });
  }

  const refreshBtn = root.querySelector('#refresh-btn');
  if (refreshBtn) {
    refreshBtn.addEventListener('click', () => refreshAll());
  }
}

function render() {
  const root = document.getElementById('root');
  root.innerHTML = `
    <div class="container">
      <div class="header">
        <div>
          <div class="title">TradeSync Operations Dashboard</div>
          <div class="subtitle">Live inbox processing, customer timeline, approvals, and payload tracking</div>
        </div>
        <div class="chip">Last refresh: ${state.lastRefresh || 'pending'}</div>
      </div>

      <div class="toolbar">
        <select id="status-filter">
          <option value="" ${state.statusFilter === '' ? 'selected' : ''}>All Statuses</option>
          <option value="COMPLETED" ${state.statusFilter === 'COMPLETED' ? 'selected' : ''}>COMPLETED</option>
          <option value="FOLLOW_UP_SENT" ${state.statusFilter === 'FOLLOW_UP_SENT' ? 'selected' : ''}>FOLLOW_UP_SENT</option>
          <option value="REJECTED" ${state.statusFilter === 'REJECTED' ? 'selected' : ''}>REJECTED</option>
          <option value="ERROR" ${state.statusFilter === 'ERROR' ? 'selected' : ''}>ERROR</option>
        </select>
        <input id="sender-filter" placeholder="Filter sender email" value="${state.senderFilter}" />
        <button id="refresh-btn" class="chip" type="button">Refresh Now</button>
      </div>

      ${state.error ? `<div class="panel" style="border-color: var(--bad); color: var(--bad);">API Error: ${escapeHtml(state.error)}</div>` : ''}

      <div class="grid">
        <section class="panel">
          <h2>Incoming Threads</h2>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Thread</th>
                  <th>Sender</th>
                  <th>Subject</th>
                  <th>Status</th>
                  <th>Follow-ups</th>
                  <th>Updated</th>
                </tr>
              </thead>
              <tbody>${renderThreadRows()}</tbody>
            </table>
          </div>
        </section>

        <section class="panel">
          <h2>Selected Thread Snapshot</h2>
          ${renderThreadMeta()}
        </section>
      </div>

      <div class="layout-bottom">
        <section class="panel">
          <h2>Event Timeline</h2>
          <div class="table-wrap scroll">
            <table>
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Type</th>
                  <th>Message ID</th>
                  <th>Payload</th>
                </tr>
              </thead>
              <tbody>${renderEventRows()}</tbody>
            </table>
          </div>
        </section>

        <section class="panel">
          <h2>Latest Payload (JSON)</h2>
          <div class="code-block">${renderPayload()}</div>
        </section>
      </div>

      <section class="panel" style="margin-top: 14px;">
        <h2>Customer Tracker</h2>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Sender</th>
                <th>Threads</th>
                <th>Completed</th>
                <th>Follow-ups</th>
                <th>Rejected</th>
                <th>Last Updated</th>
              </tr>
            </thead>
            <tbody>${renderCustomerRows()}</tbody>
          </table>
        </div>
      </section>
    </div>
  `;

  attachHandlers();
}

render();
refreshAll();
setInterval(refreshAll, POLL_MS);
