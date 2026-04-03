const API_BASE =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8001/api/v1";
const DEFAULT_TIMEOUT_MS = 7000;
const ANALYTICS_TIMEOUT_MS = 8000;
const ACTIVITY_TIMEOUT_MS = 5000;
const SUBMISSION_TIMEOUT_MS = 120000;

function getToken(): string | null {
  return localStorage.getItem("tradesync_token");
}

function authHeaders(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  skipAuthRedirect = false,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<T> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        ...authHeaders(),
        ...options.headers,
      },
      signal: controller.signal,
    });

    if (res.status === 401 && !skipAuthRedirect) {
      // Only redirect for non-auth endpoints (session expired).
      // Auth endpoints handle 401 themselves (wrong credentials).
      localStorage.removeItem("tradesync_token");
      localStorage.removeItem("tradesync_user");
      window.location.href = "/";
      throw new Error("Unauthorized");
    }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || `Request failed: ${res.status}`);
    }
    return res.json();
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new Error(`Request timed out after ${timeoutMs}ms`);
    }
    throw error;
  } finally {
    window.clearTimeout(timeoutId);
  }
}

// Auth — skipAuthRedirect so 401 shows "wrong credentials" instead of reloading
export async function apiLogin(email: string, password: string, role: string) {
  return request<{ token: string; user: PortalUser }>("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: email, password, role }),
  }, true);
}

export async function apiRegister(email: string, password: string, displayName: string, role: string) {
  return request<{ token: string; user: PortalUser }>("/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, display_name: displayName, role }),
  }, true);
}

export async function apiGetMe() {
  return request<{ user: PortalUser }>("/auth/me");
}

// Shipments
export async function apiListShipments(params?: {
  limit?: number;
  offset?: number;
  status?: string;
  shipment_type?: string;
  search?: string;
}) {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.offset) qs.set("offset", String(params.offset));
  if (params?.status && params.status !== "all") qs.set("status", params.status);
  if (params?.shipment_type && params.shipment_type !== "all") qs.set("shipment_type", params.shipment_type);
  if (params?.search) qs.set("search", params.search);
  const query = qs.toString();
  return request<{ items: ShipmentRequest[]; total: number }>(`/portal/shipments${query ? `?${query}` : ""}`);
}

export async function apiGetShipment(threadId: string) {
  return request<ShipmentRequest>(`/portal/shipments/${threadId}`);
}

// Actions
export async function apiApproveShipment(threadId: string, notes?: string) {
  return request<{ status: string; message: string }>(`/portal/shipments/${threadId}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes: notes || "" }),
  });
}

export async function apiRejectShipment(threadId: string, notes?: string) {
  return request<{ status: string; message: string }>(`/portal/shipments/${threadId}/reject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes: notes || "" }),
  });
}

export async function apiRequestClarification(threadId: string, notes?: string) {
  return request<{ status: string; message: string }>(`/portal/shipments/${threadId}/clarify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes: notes || "" }),
  });
}

// New request (file upload)
export async function apiSubmitRequest(files: File[], shipmentType: string, subject?: string, description?: string) {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  formData.append("shipment_type", shipmentType);
  if (subject) formData.append("subject", subject);
  if (description) formData.append("body", description);

  return request<{
    submitted: number;
    created: Array<{
      thread_id: string;
      invoice_id: string;
      processing_status: string;
      file_name: string;
    }>;
    failures: Array<{ error: string }>;
  }>("/portal/requests", {
    method: "POST",
    body: formData,
  }, false, SUBMISSION_TIMEOUT_MS);
}

// Analytics
export async function apiAnalyticsSummary() {
  return request<{
    totalShipments: number;
    totalValue: number;
    approvalRate: number;
    approved: number;
    rejected: number;
    needsAttention: number;
    highRisk: number;
    statusCounts: Record<string, number>;
  }>("/portal/analytics/summary", {}, false, ANALYTICS_TIMEOUT_MS);
}

export async function apiAnalyticsWeekly() {
  return request<{ data: Array<{ day: string; sent: number; approved: number; rejected: number }> }>(
    "/portal/analytics/weekly",
    {},
    false,
    ANALYTICS_TIMEOUT_MS,
  );
}

export async function apiAnalyticsMonthly() {
  return request<{ data: Array<{ month: string; volume: number }> }>("/portal/analytics/monthly");
}

export async function apiAnalyticsCorridors() {
  return request<{ data: Array<{ corridor: string; count: number; value: number }> }>(
    "/portal/analytics/corridors",
    {},
    false,
    ANALYTICS_TIMEOUT_MS,
  );
}

// Activity logs
export async function apiActivityLogs(logType?: string, limit?: number) {
  const qs = new URLSearchParams();
  if (logType && logType !== "all") qs.set("log_type", logType);
  if (limit) qs.set("limit", String(limit));
  const query = qs.toString();
  return request<{ items: ActivityLog[] }>(`/portal/activity${query ? `?${query}` : ""}`, {}, false, ACTIVITY_TIMEOUT_MS);
}

// Types
export interface PortalUser {
  username: string;
  role: string;
  sender_email: string;
  display_name: string;
  user_id?: string;
}

export interface ShipmentRequest {
  id: string;
  threadId: string;
  smeEmail: string;
  type: "Import" | "Export" | "Domestic";
  date: string;
  status: "Received" | "Clarification" | "Approved" | "Processing" | "Rejected";
  lastUpdated: string;
  riskLevel?: "Low" | "Medium" | "High";
  description?: string;
  extractedData: Record<string, string>;
  timeline: { time: string; event: string }[];
  aiMessages: string[];
  validationFlags?: string[];
  value?: number;
  corridor?: string;
}

export interface ActivityLog {
  time: string;
  event: string;
  type: "success" | "warning" | "info";
}
