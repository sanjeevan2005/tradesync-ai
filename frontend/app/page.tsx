"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

type Role = "client" | "logistics";

interface PortalUser {
  username: string;
  role: Role;
  sender_email: string;
  display_name: string;
}

interface LoginResponse {
  token: string;
  user: PortalUser;
}

interface PortalThread {
  thread_id: string;
  sender_email: string;
  subject: string;
  latest_processing_status: string;
  follow_up_count: number;
  latest_message_id: string;
  latest_incoming_message_id: string;
  last_approval_message_id?: string;
  last_dpworld_reference?: string;
  last_approved_at?: string;
  updated_at: string;
  created_at: string;
  latest_final_payload?: Record<string, unknown>;
}

interface PortalEvent {
  type: string;
  message_id: string;
  timestamp: string;
  payload: Record<string, unknown>;
}

interface PortalCustomer {
  sender_email: string;
  thread_count: number;
  completed_count: number;
  follow_up_count: number;
  rejected_count: number;
  last_updated_at: string;
}

interface ThreadsResponse {
  items: PortalThread[];
}

interface EventsResponse {
  events: PortalEvent[];
}

interface CustomersResponse {
  items: PortalCustomer[];
}

interface PortalRequestResult {
  submitted: number;
  created: Array<Record<string, unknown>>;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8001/api/v1";
const POLL_MS = 4000;

async function apiFetch<T>(path: string, options: RequestInit = {}, token = ""): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((data as { detail?: string }).detail || `API ${response.status}`);
  }

  return data as T;
}

function formatTime(value: string | undefined): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function compactId(value: string | undefined): string {
  if (!value) return "-";
  return value.length <= 14 ? value : `${value.slice(0, 10)}...`;
}

function statusClass(status: string | undefined): string {
  return `status status-${String(status || "").toLowerCase().replace(/\s+/g, "-")}`;
}

function classifyTimelineEvent(eventType: string | undefined): string {
  const type = String(eventType || "").toLowerCase();
  if (type.includes("incoming")) return "Incoming";
  if (type.includes("follow_up") || type.includes("follow-up")) return "Follow-up";
  if (type.includes("approval")) return "Approval";
  if (type.includes("pipeline")) return "Pipeline";
  return "Event";
}

function getStatusCounts(threads: PortalThread[]) {
  const counts = {
    total: 0,
    completed: 0,
    followUp: 0,
    rejected: 0,
    error: 0,
    active: 0,
  };

  for (const thread of threads) {
    const status = String(thread.latest_processing_status || "").toUpperCase();
    counts.total += 1;
    if (status === "COMPLETED") counts.completed += 1;
    if (status === "FOLLOW_UP_SENT") counts.followUp += 1;
    if (status === "REJECTED") counts.rejected += 1;
    if (status === "ERROR") counts.error += 1;
    if (!["COMPLETED", "REJECTED", "ERROR", "FOLLOW_UP_SENT"].includes(status)) counts.active += 1;
  }

  return counts;
}

function StatCard({ label, value, foot }: { label: string; value: number | string; foot: string }) {
  return (
    <article className="stat-card">
      <div className="stat-label">{label}</div>
      <h3 className="stat-value">{value}</h3>
      <div className="stat-foot">{foot}</div>
    </article>
  );
}

function Shell({
  title,
  subtitle,
  role,
  user,
  onLogout,
  children,
}: {
  title: string;
  subtitle: string;
  role: Role;
  user: PortalUser;
  onLogout: () => void;
  children: React.ReactNode;
}) {
  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h1 className="brand-title">{title}</h1>
          <p className="brand-subtitle">{subtitle}</p>
        </div>
        <div className="topbar-right">
          <span className="pill">
            <span className="live-dot" /> Live sync every {POLL_MS / 1000}s
          </span>
          <span className="pill">{role.toUpperCase()} · {user.display_name}</span>
          <span className="pill">{user.sender_email}</span>
          <button className="secondary" style={{ width: 128 }} onClick={onLogout}>
            Logout
          </button>
        </div>
      </header>
      {children}
    </div>
  );
}

function ThreadTable({
  threads,
  selectedId,
  onSelect,
}: {
  threads: PortalThread[];
  selectedId: string;
  onSelect: (threadId: string) => void;
}) {
  if (!threads.length) {
    return <div className="small">No requests found for this filter.</div>;
  }

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Thread</th>
            <th>Sender</th>
            <th>Status</th>
            <th>Follow-ups</th>
            <th>Updated</th>
          </tr>
        </thead>
        <tbody>
          {threads.map((thread) => (
            <tr
              key={thread.thread_id}
              className="pointer"
              style={thread.thread_id === selectedId ? { background: "rgba(48, 118, 232, 0.16)" } : {}}
              onClick={() => onSelect(thread.thread_id)}
            >
              <td title={thread.thread_id}>{compactId(thread.thread_id)}</td>
              <td>{thread.sender_email || "unknown"}</td>
              <td>
                <span className={statusClass(thread.latest_processing_status)}>
                  {thread.latest_processing_status || "NEW"}
                </span>
              </td>
              <td>{thread.follow_up_count || 0}</td>
              <td>{formatTime(thread.updated_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TimelineView({ events }: { events: PortalEvent[] }) {
  if (!events.length) {
    return <div className="small">No timeline events yet.</div>;
  }

  return (
    <ul className="timeline-list">
      {events.map((event, index) => (
        <li className="timeline-item" key={`${event.message_id || "event"}-${index}`}>
          <div className="timeline-top">
            <span className="timeline-type">
              {classifyTimelineEvent(event.type)} · {String(event.type || "").replaceAll("_", " ")}
            </span>
            <span>{formatTime(event.timestamp)}</span>
          </div>
          <div className="small">Message: {event.message_id || "-"}</div>
        </li>
      ))}
    </ul>
  );
}

function LoginView({ onLogin }: { onLogin: (token: string, user: PortalUser) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("client");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const presets = [
    { label: "Client Demo", username: "client.demo@example.com", password: "client123", role: "client" as const },
    { label: "Client Alpha", username: "alpha.exports@example.com", password: "client123", role: "client" as const },
    { label: "Logistics Admin", username: "logistics.ops@tradesync.local", password: "logistics123", role: "logistics" as const },
  ];

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");

    try {
      const result = await apiFetch<LoginResponse>("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password, role }),
      });
      onLogin(result.token, result.user);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-wrap">
      <section className="hero">
        <h1>Autonomous Freight Control Room</h1>
        <p>
          TradeSync connects client requests, shipment intelligence, compliance checks,
          and logistics actions in one living dashboard.
        </p>
        <div className="hero-grid">
          <div className="mini">Client side upload of one or many invoice PDFs</div>
          <div className="mini">Each PDF becomes an independent processing request</div>
          <div className="mini">Timeline visibility for follow-ups and approvals</div>
          <div className="mini">Logistics view with customer-level oversight</div>
        </div>
      </section>

      <section className="section-card">
        <h2 className="section-title">Portal Login</h2>
        <p className="section-note">Enter your email and password to sign in or create an account.</p>
        <div className="spacer" />

        <form onSubmit={submit}>
          <label>Role</label>
          <select value={role} onChange={(event) => setRole(event.target.value as Role)}>
            <option value="client">Client</option>
            <option value="logistics">Logistics</option>
          </select>

          <div className="spacer" />
          <label>Email</label>
          <input value={username} onChange={(event) => setUsername(event.target.value)} type="email" placeholder="you@example.com" required />

          <div className="spacer" />
          <label>Password</label>
          <input value={password} type="password" onChange={(event) => setPassword(event.target.value)} required />

          <div className="spacer" />
          <button disabled={loading} type="submit">
            {loading ? "Signing in..." : "Enter Dashboard"}
          </button>
        </form>

        {error ? <div className="alert error">{error}</div> : null}

        <div className="spacer" />
        <label>Demo presets</label>
        <div className="row">
          {presets.map((preset) => (
            <button
              className="secondary"
              key={preset.label}
              type="button"
              onClick={() => {
                setUsername(preset.username);
                setPassword(preset.password);
                setRole(preset.role);
              }}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}

function ClientPortal({
  token,
  user,
  onLogout,
}: {
  token: string;
  user: PortalUser;
  onLogout: () => void;
}) {
  const [allThreads, setAllThreads] = useState<PortalThread[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [selectedThread, setSelectedThread] = useState<PortalThread | null>(null);
  const [events, setEvents] = useState<PortalEvent[]>([]);

  const formRef = useRef<HTMLFormElement>(null);
  const [subject, setSubject] = useState("Portal Shipment Request");
  const [body, setBody] = useState("Please process attached invoice PDF(s).");
  const [files, setFiles] = useState<File[]>([]);
  const [submitting, setSubmitting] = useState(false);

  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const filteredThreads = useMemo(() => {
    const query = search.trim().toLowerCase();
    return allThreads.filter((thread) => {
      const statusMatch =
        !statusFilter ||
        String(thread.latest_processing_status || "").toUpperCase() === statusFilter;
      const text = `${thread.subject || ""} ${thread.sender_email || ""} ${thread.thread_id || ""}`.toLowerCase();
      const searchMatch = !query || text.includes(query);
      return statusMatch && searchMatch;
    });
  }, [allThreads, search, statusFilter]);

  const counts = useMemo(() => getStatusCounts(allThreads), [allThreads]);

  const refresh = useCallback(async (threadOverride = "") => {
    try {
      const list = await apiFetch<ThreadsResponse>("/portal/threads?limit=140", {}, token);
      const items = list.items || [];
      setAllThreads(items);

      const chosen = threadOverride || selectedId || (items[0] ? items[0].thread_id : "");
      if (!chosen) {
        setSelectedThread(null);
        setEvents([]);
        setError("");
        return;
      }

      setSelectedId(chosen);
      const [detail, timeline] = await Promise.all([
        apiFetch<PortalThread>(`/portal/threads/${encodeURIComponent(chosen)}`, {}, token),
        apiFetch<EventsResponse>(`/portal/threads/${encodeURIComponent(chosen)}/events?limit=120`, {}, token),
      ]);

      setSelectedThread(detail);
      setEvents(timeline.events || []);
      setError("");
    } catch (err) {
      setError((err as Error).message);
    }
  }, [selectedId, token]);

  useEffect(() => {
    void refresh();
    const id = setInterval(() => {
      void refresh();
    }, POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  async function submitRequest(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!files.length) {
      setError("Attach at least one PDF invoice.");
      return;
    }

    setSubmitting(true);
    setMessage("");
    setError("");

    try {
      const form = new FormData();
      form.append("subject", subject);
      form.append("body", body);
      for (const file of files) {
        form.append("files", file);
      }

      const result = await apiFetch<PortalRequestResult>(
        "/portal/requests",
        {
          method: "POST",
          body: form,
        },
        token,
      );

      setMessage(`Submitted ${result.submitted} file(s). Created ${result.created.length} request(s).`);
      setFiles([]);
      formRef.current?.reset();
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Shell
      title="Client Operations Desk"
      subtitle="Upload shipment invoices and track compliance journey in real time"
      role="client"
      user={user}
      onLogout={onLogout}
    >
      <section className="grid grid-auto" style={{ marginBottom: 14 }}>
        <StatCard label="Total requests" value={counts.total} foot="All your portal threads" />
        <StatCard label="Approved" value={counts.completed} foot="Fully processed and pushed" />
        <StatCard label="Clarification" value={counts.followUp} foot="Waiting for your response" />
        <StatCard label="In progress" value={counts.active} foot="Pipeline is still running" />
      </section>

      <section className="grid grid-two" style={{ marginBottom: 14 }}>
        <article className="section-card">
          <h2 className="section-title">New Request</h2>
          <p className="section-note">
            Attach one or many PDF files. Each file is processed asynchronously as a separate request.
          </p>
          <div className="spacer" />

          <form ref={formRef} onSubmit={submitRequest}>
            <label>Subject</label>
            <input value={subject} onChange={(event) => setSubject(event.target.value)} required />

            <div className="spacer" />
            <label>Message</label>
            <textarea value={body} onChange={(event) => setBody(event.target.value)} />

            <div className="spacer" />
            <label>Invoice PDF(s)</label>
            <input
              type="file"
              accept="application/pdf,.pdf"
              multiple
              onChange={(event) => setFiles(Array.from(event.target.files || []))}
              required
            />

            {files.length ? (
              <ul className="file-list">
                {files.map((file) => (
                  <li key={`${file.name}-${file.size}`}>
                    {file.name} · {Math.ceil(file.size / 1024)} KB
                  </li>
                ))}
              </ul>
            ) : null}

            <div className="spacer" />
            <button disabled={submitting} type="submit">
              {submitting ? "Submitting request..." : "Submit Request"}
            </button>
          </form>

          {message ? <div className="alert">{message}</div> : null}
          {error ? <div className="alert error">{error}</div> : null}
        </article>

        <article className="section-card">
          <h2 className="section-title">My Request Queue</h2>
          <div className="row">
            <div>
              <label>Status</label>
              <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                <option value="">All</option>
                <option value="COMPLETED">Completed</option>
                <option value="FOLLOW_UP_SENT">Follow-up sent</option>
                <option value="REJECTED">Rejected</option>
                <option value="ERROR">Error</option>
              </select>
            </div>
            <div>
              <label>Search</label>
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Thread, sender, subject"
              />
            </div>
          </div>
          <div className="spacer" />
          <ThreadTable threads={filteredThreads} selectedId={selectedId} onSelect={(id) => void refresh(id)} />
        </article>
      </section>

      <section className="grid grid-two">
        <article className="section-card">
          <h2 className="section-title">Timeline</h2>
          <TimelineView events={events} />
        </article>

        <article className="section-card">
          <h2 className="section-title">Payload and Status Inspector</h2>
          {selectedThread ? (
            <>
              <div className="kv">
                <div className="key">Thread ID</div>
                <div>{selectedThread.thread_id}</div>
                <div className="key">Current status</div>
                <div>
                  <span className={statusClass(selectedThread.latest_processing_status)}>
                    {selectedThread.latest_processing_status || "NEW"}
                  </span>
                </div>
                <div className="key">Follow-up count</div>
                <div>{selectedThread.follow_up_count || 0}</div>
                <div className="key">DP World reference</div>
                <div>{selectedThread.last_dpworld_reference || "N/A"}</div>
                <div className="key">Approved at</div>
                <div>{formatTime(selectedThread.last_approved_at)}</div>
              </div>
              <div className="spacer" />
              <div className="mono">{JSON.stringify(selectedThread.latest_final_payload || {}, null, 2)}</div>
            </>
          ) : (
            <div className="small">Select a request to inspect details.</div>
          )}
        </article>
      </section>
    </Shell>
  );
}

function LogisticsPortal({
  token,
  user,
  onLogout,
}: {
  token: string;
  user: PortalUser;
  onLogout: () => void;
}) {
  const [threads, setThreads] = useState<PortalThread[]>([]);
  const [customers, setCustomers] = useState<PortalCustomer[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [selectedThread, setSelectedThread] = useState<PortalThread | null>(null);
  const [events, setEvents] = useState<PortalEvent[]>([]);

  const [status, setStatus] = useState("");
  const [senderSearch, setSenderSearch] = useState("");
  const [error, setError] = useState("");

  const counts = useMemo(() => getStatusCounts(threads), [threads]);

  const filteredThreads = useMemo(() => {
    const query = senderSearch.trim().toLowerCase();
    return threads.filter((thread) => {
      const statusMatch = !status || String(thread.latest_processing_status || "").toUpperCase() === status;
      const senderMatch = !query || String(thread.sender_email || "").toLowerCase().includes(query);
      return statusMatch && senderMatch;
    });
  }, [threads, senderSearch, status]);

  const completionRate = counts.total ? Math.round((counts.completed / counts.total) * 100) : 0;
  const followUpRate = counts.total ? Math.round((counts.followUp / counts.total) * 100) : 0;

  const refresh = useCallback(async (threadOverride = "") => {
    try {
      const [threadRes, customerRes] = await Promise.all([
        apiFetch<ThreadsResponse>("/portal/threads?limit=200", {}, token),
        apiFetch<CustomersResponse>("/portal/customers", {}, token),
      ]);

      const items = threadRes.items || [];
      setThreads(items);
      setCustomers(customerRes.items || []);

      const chosen = threadOverride || selectedId || (items[0] ? items[0].thread_id : "");
      if (!chosen) {
        setSelectedThread(null);
        setEvents([]);
        setError("");
        return;
      }

      setSelectedId(chosen);
      const [detail, timeline] = await Promise.all([
        apiFetch<PortalThread>(`/portal/threads/${encodeURIComponent(chosen)}`, {}, token),
        apiFetch<EventsResponse>(`/portal/threads/${encodeURIComponent(chosen)}/events?limit=140`, {}, token),
      ]);

      setSelectedThread(detail);
      setEvents(timeline.events || []);
      setError("");
    } catch (err) {
      setError((err as Error).message);
    }
  }, [selectedId, token]);

  useEffect(() => {
    void refresh();
    const id = setInterval(() => {
      void refresh();
    }, POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  return (
    <Shell
      title="Logistics Control Center"
      subtitle="Unified operations board for all customers, requests, and decision points"
      role="logistics"
      user={user}
      onLogout={onLogout}
    >
      <section className="grid grid-auto" style={{ marginBottom: 14 }}>
        <StatCard label="Total threads" value={counts.total} foot="Across all senders" />
        <StatCard label="Completed" value={counts.completed} foot={`${completionRate}% completion rate`} />
        <StatCard label="Follow-up required" value={counts.followUp} foot={`${followUpRate}% of requests`} />
        <StatCard label="Active customers" value={customers.length} foot="Unique sender accounts" />
      </section>

      <section className="grid grid-two" style={{ marginBottom: 14 }}>
        <article className="section-card">
          <h2 className="section-title">Operational Health</h2>
          <div className="progress-row">
            <div>
              <div className="progress-label">
                <span>Completion rate</span>
                <span>{completionRate}%</span>
              </div>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${completionRate}%` }} />
              </div>
            </div>
            <div>
              <div className="progress-label">
                <span>Follow-up ratio</span>
                <span>{followUpRate}%</span>
              </div>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${followUpRate}%` }} />
              </div>
            </div>
          </div>
          <div className="spacer" />
          <div className="small">
            Email flow remains connected to backend processing and status timeline updates.
          </div>
        </article>

        <article className="section-card">
          <h2 className="section-title">Filters</h2>
          <div className="row">
            <div>
              <label>Status</label>
              <select value={status} onChange={(event) => setStatus(event.target.value)}>
                <option value="">All</option>
                <option value="COMPLETED">Completed</option>
                <option value="FOLLOW_UP_SENT">Follow-up sent</option>
                <option value="REJECTED">Rejected</option>
                <option value="ERROR">Error</option>
              </select>
            </div>
            <div>
              <label>Sender contains</label>
              <input
                value={senderSearch}
                onChange={(event) => setSenderSearch(event.target.value)}
                placeholder="example.com"
              />
            </div>
          </div>
          <div className="spacer" />
          <button className="secondary" style={{ width: 170 }} onClick={() => void refresh()}>
            Refresh now
          </button>
          {error ? <div className="alert error">{error}</div> : null}
        </article>
      </section>

      <section className="grid grid-three" style={{ marginBottom: 14 }}>
        <article className="section-card">
          <h2 className="section-title">All Requests</h2>
          <ThreadTable
            threads={filteredThreads}
            selectedId={selectedId}
            onSelect={(id) => void refresh(id)}
          />
        </article>

        <article className="section-card">
          <h2 className="section-title">Selected Request</h2>
          {selectedThread ? (
            <>
              <div className="kv">
                <div className="key">Thread ID</div>
                <div>{selectedThread.thread_id}</div>
                <div className="key">Sender</div>
                <div>{selectedThread.sender_email}</div>
                <div className="key">Subject</div>
                <div>{selectedThread.subject || "-"}</div>
                <div className="key">Status</div>
                <div>
                  <span className={statusClass(selectedThread.latest_processing_status)}>
                    {selectedThread.latest_processing_status || "NEW"}
                  </span>
                </div>
                <div className="key">Follow-ups</div>
                <div>{selectedThread.follow_up_count || 0}</div>
                <div className="key">DP World ref</div>
                <div>{selectedThread.last_dpworld_reference || "N/A"}</div>
                <div className="key">Approved at</div>
                <div>{formatTime(selectedThread.last_approved_at)}</div>
              </div>
              <div className="spacer" />
              <div className="mono">{JSON.stringify(selectedThread.latest_final_payload || {}, null, 2)}</div>
            </>
          ) : (
            <div className="small">No thread selected.</div>
          )}
        </article>

        <article className="section-card">
          <h2 className="section-title">Customers</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Sender</th>
                  <th>Threads</th>
                  <th>Completed</th>
                  <th>Follow-up</th>
                </tr>
              </thead>
              <tbody>
                {customers.length ? (
                  customers.map((customer) => (
                    <tr key={customer.sender_email}>
                      <td>{customer.sender_email}</td>
                      <td>{customer.thread_count || 0}</td>
                      <td>{customer.completed_count || 0}</td>
                      <td>{customer.follow_up_count || 0}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={4}>No customer records yet.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </article>
      </section>

      <section className="section-card">
        <h2 className="section-title">Mail and Processing Timeline</h2>
        <TimelineView events={events} />
      </section>
    </Shell>
  );
}

export default function Page() {
  const [token, setToken] = useState("");
  const [user, setUser] = useState<PortalUser | null>(null);

  useEffect(() => {
    const storedToken = localStorage.getItem("ts.portal.token") || "";
    const rawUser = localStorage.getItem("ts.portal.user");

    setToken(storedToken);
    if (rawUser) {
      try {
        setUser(JSON.parse(rawUser) as PortalUser);
      } catch {
        setUser(null);
      }
    }
  }, []);

  useEffect(() => {
    if (!token) return;

    void apiFetch<{ user: PortalUser }>("/auth/me", {}, token)
      .then((result) => setUser(result.user))
      .catch(() => {
        localStorage.removeItem("ts.portal.token");
        localStorage.removeItem("ts.portal.user");
        setToken("");
        setUser(null);
      });
  }, [token]);

  function handleLogin(nextToken: string, nextUser: PortalUser) {
    setToken(nextToken);
    setUser(nextUser);
    localStorage.setItem("ts.portal.token", nextToken);
    localStorage.setItem("ts.portal.user", JSON.stringify(nextUser));
  }

  function handleLogout() {
    setToken("");
    setUser(null);
    localStorage.removeItem("ts.portal.token");
    localStorage.removeItem("ts.portal.user");
  }

  if (!token || !user) {
    return <LoginView onLogin={handleLogin} />;
  }

  if (user.role === "logistics") {
    return <LogisticsPortal token={token} user={user} onLogout={handleLogout} />;
  }

  return <ClientPortal token={token} user={user} onLogout={handleLogout} />;
}
