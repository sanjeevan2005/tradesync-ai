import { useState, useEffect, useCallback, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import AgentLayout from "@/components/AgentLayout";
import { StatusBadge } from "@/components/StatusBadge";
import { RiskBadge } from "@/components/RiskBadge";
import {
  apiListShipments,
  apiGetShipment,
  apiAnalyticsSummary,
  apiAnalyticsWeekly,
  apiAnalyticsCorridors,
  apiApproveShipment,
  apiRejectShipment,
  apiRequestClarification,
  type ShipmentRequest,
} from "@/lib/api";
import {
  Search,
  X,
  CheckCircle,
  MessageSquare,
  AlertTriangle,
  Clock,
  FileText,
  Mail,
  Package,
  Shield,
  XCircle,
  DollarSign,
  BarChart3,
} from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";

const CHART_COLORS = {
  sent: "hsl(214, 47%, 47%)",
  approved: "hsl(152, 55%, 42%)",
  rejected: "hsl(0, 65%, 51%)",
};

const AgentDashboard = () => {
  const [searchParams] = useSearchParams();
  const filter = searchParams.get("filter");
  const [searchEmail, setSearchEmail] = useState("");
  const [selectedShipment, setSelectedShipment] = useState<ShipmentRequest | null>(null);
  const [shipments, setShipments] = useState<ShipmentRequest[]>([]);
  const [summary, setSummary] = useState<any>(null);
  const [weeklyData, setWeeklyData] = useState<any[]>([]);
  const [corridorData, setCorridorData] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const detailRequestRef = useRef(0);

  const loadData = useCallback(async () => {
    setLoading(true);
    setAnalyticsLoading(!filter);
    if (!filter) {
      setSummary(null);
      setWeeklyData([]);
      setCorridorData([]);
    }
    try {
      // Determine status filter from URL filter param
      let statusFilter: string | undefined;
      if (filter === "approved") statusFilter = "Approved";
      // high-risk and attention are filtered client-side after fetch

      const shipmentsRes = await apiListShipments({ limit: 200, status: statusFilter });

      let items = shipmentsRes.items;
      if (filter === "high-risk") items = items.filter((s) => s.riskLevel === "High");
      else if (filter === "attention") items = items.filter((s) => s.status === "Clarification" || s.status === "Received");

      // Render the table immediately, then hydrate charts/cards in the background.
      setShipments(items);
      setLoading(false);

      const [summaryRes, weeklyRes, corridorsRes] = await Promise.allSettled([
        apiAnalyticsSummary(),
        apiAnalyticsWeekly(),
        apiAnalyticsCorridors(),
      ]);

      if (summaryRes.status === "fulfilled") setSummary(summaryRes.value);
      if (weeklyRes.status === "fulfilled") setWeeklyData(weeklyRes.value.data);
      if (corridorsRes.status === "fulfilled") setCorridorData(corridorsRes.value.data);
      setAnalyticsLoading(false);
    } catch (err) {
      console.error("Failed to load agent dashboard:", err);
      setShipments([]);
    } finally {
      setLoading(false);
      if (filter) {
        setAnalyticsLoading(false);
      }
    }
  }, [filter]);

  useEffect(() => {
    setSelectedShipment(null);
    loadData();
  }, [loadData]);

  const handleSelectShipment = async (shipment: ShipmentRequest) => {
    setSelectedShipment(shipment);
    setDetailLoading(true);

    const requestId = detailRequestRef.current + 1;
    detailRequestRef.current = requestId;

    try {
      const fullShipment = await apiGetShipment(shipment.threadId);
      if (detailRequestRef.current === requestId) {
        setSelectedShipment(fullShipment);
      }
    } catch (err) {
      console.error("Failed to load shipment detail:", err);
    } finally {
      if (detailRequestRef.current === requestId) {
        setDetailLoading(false);
      }
    }
  };

  const normalizedSearch = searchEmail.trim().toLowerCase();
  const filtered = normalizedSearch
    ? shipments.filter((s) => {
        const haystack = [
          s.smeEmail,
          s.id,
          s.corridor || "",
          s.description || "",
        ]
          .join(" ")
          .toLowerCase();
        return haystack.includes(normalizedSearch);
      })
    : shipments;

  const titleMap: Record<string, string> = {
    all: "All Shipments",
    "high-risk": "High Risk Shipments",
    attention: "Needs Attention",
    approved: "Approved Shipments",
  };

  const handleAction = async (action: "approve" | "reject" | "clarify") => {
    if (!selectedShipment) return;
    setActionLoading(true);
    try {
      const threadId = selectedShipment.threadId;
      if (action === "approve") await apiApproveShipment(threadId);
      else if (action === "reject") await apiRejectShipment(threadId);
      else await apiRequestClarification(threadId);

      setSelectedShipment(null);
      setLoading(true);
      await loadData();
    } catch (err: any) {
      alert(err.message || `Failed to ${action} shipment`);
    } finally {
      setActionLoading(false);
    }
  };

  const stats = summary ? [
    { label: "Total Shipments", value: summary.totalShipments, icon: Package, color: "text-accent", bg: "bg-accent/10" },
    { label: "Needs Attention", value: summary.needsAttention, icon: Clock, color: "text-warning", bg: "bg-warning/10" },
    { label: "High Risk", value: shipments.filter((s) => s.riskLevel === "High").length, icon: Shield, color: "text-destructive", bg: "bg-destructive/10" },
    { label: "Approved", value: summary.approved, icon: CheckCircle, color: "text-success", bg: "bg-success/10" },
    { label: "Rejected", value: summary.rejected, icon: XCircle, color: "text-destructive", bg: "bg-destructive/10" },
    { label: "Total Value", value: `$${(summary.totalValue / 1000).toFixed(0)}K`, icon: DollarSign, color: "text-accent", bg: "bg-accent/10" },
  ] : [];

  if (loading) {
    return (
      <AgentLayout title={titleMap[filter || ""] || "Dashboard"} subtitle="Manage and review shipment requests">
        <div className="flex items-center justify-center h-64">
          <p className="text-sm text-muted-foreground">Loading shipments...</p>
        </div>
      </AgentLayout>
    );
  }

  return (
    <AgentLayout title={titleMap[filter || ""] || "Dashboard"} subtitle="Manage and review shipment requests">
      <div className="max-w-[1360px] mx-auto space-y-6">
        {/* Stats */}
        {!filter && (analyticsLoading || stats.length > 0) && (
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            {analyticsLoading
              ? [0, 1, 2, 3, 4, 5].map((index) => (
                  <div key={`loading-${index}`} className="bg-card border border-border rounded-xl p-4">
                    <div className="h-9 w-9 rounded-lg bg-muted animate-pulse mb-3" />
                    <div className="h-6 w-14 rounded bg-muted animate-pulse" />
                    <div className="h-3 w-24 rounded bg-muted animate-pulse mt-2" />
                  </div>
                ))
              : stats.map((s) => (
                  <div key={s.label} className="bg-card border border-border rounded-xl p-4 group hover:shadow-md transition-all">
                    <div className="flex items-center gap-3 mb-3">
                      <div className={`h-9 w-9 rounded-lg ${s.bg} flex items-center justify-center`}>
                        <s.icon className={`h-4 w-4 ${s.color}`} />
                      </div>
                    </div>
                    <p className="text-xl font-bold text-foreground">{s.value}</p>
                    <p className="text-[11px] text-muted-foreground mt-0.5">{s.label}</p>
                  </div>
                ))}
          </div>
        )}

        {/* Charts Row */}
        {!filter && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-card border border-border rounded-xl p-5">
              <div className="flex items-center justify-between mb-4">
                <div>
                  <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                    <BarChart3 className="h-4 w-4 text-muted-foreground" />
                    Weekly Volume
                  </h3>
                  <p className="text-xs text-muted-foreground mt-0.5">Sent &middot; Approved &middot; Rejected</p>
                </div>
              </div>

              {analyticsLoading ? (
                <div className="h-[200px] rounded-lg border border-dashed border-border bg-muted/20 flex items-center justify-center">
                  <p className="text-xs text-muted-foreground">Loading weekly volume...</p>
                </div>
              ) : (
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={weeklyData} barGap={1} barCategoryGap="25%">
                    <CartesianGrid strokeDasharray="3 3" stroke="hsl(210, 14%, 89%)" vertical={false} />
                    <XAxis dataKey="day" tick={{ fontSize: 11, fill: "hsl(220, 9%, 46%)" }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 11, fill: "hsl(220, 9%, 46%)" }} axisLine={false} tickLine={false} width={25} />
                    <Tooltip contentStyle={{ backgroundColor: "#fff", border: "1px solid hsl(210, 14%, 89%)", borderRadius: "8px", fontSize: "12px" }} />
                    <Bar dataKey="sent" fill={CHART_COLORS.sent} radius={[3, 3, 0, 0]} />
                    <Bar dataKey="approved" fill={CHART_COLORS.approved} radius={[3, 3, 0, 0]} />
                    <Bar dataKey="rejected" fill={CHART_COLORS.rejected} radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>

            {/* Top Corridors */}
            <div className="bg-card border border-border rounded-xl p-5">
              <h3 className="text-sm font-semibold text-foreground mb-1">Top Trade Corridors</h3>
              <p className="text-xs text-muted-foreground mb-4">By shipment count</p>
              <div className="space-y-3">
                {analyticsLoading ? (
                  [0, 1, 2].map((row) => (
                    <div key={row}>
                      <div className="h-3 w-28 rounded bg-muted animate-pulse mb-2" />
                      <div className="h-2 bg-muted rounded-full overflow-hidden" />
                    </div>
                  ))
                ) : corridorData.length > 0 ? (
                  corridorData.map((c: any) => {
                    const maxCount = corridorData[0]?.count || 1;
                    const pct = (c.count / maxCount) * 100;
                    return (
                      <div key={c.corridor}>
                        <div className="flex items-center justify-between mb-1">
                          <span className="text-sm font-mono text-foreground">{c.corridor}</span>
                          <span className="text-xs text-muted-foreground">{c.count} shipments &middot; ${(c.value / 1000).toFixed(0)}K</span>
                        </div>
                        <div className="h-2 bg-muted rounded-full overflow-hidden">
                          <div className="h-full bg-accent rounded-full transition-all" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })
                ) : (
                  <p className="text-xs text-muted-foreground">No corridor data available yet</p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Search */}
        <div className="flex items-center gap-3">
          <div className="relative flex-1 max-w-sm">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <input
              type="text"
              value={searchEmail}
              onChange={(e) => setSearchEmail(e.target.value)}
              placeholder="Filter by SME email..."
              className="w-full pl-10 pr-4 py-2 text-sm border border-input rounded-lg bg-card text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/30"
            />
          </div>
          <span className="text-xs text-muted-foreground">{filtered.length} shipment{filtered.length !== 1 ? "s" : ""}</span>
        </div>

        <div className="flex gap-6">
          {/* Table */}
          <div className={`bg-card border border-border rounded-xl overflow-hidden ${selectedShipment ? "flex-1 min-w-0" : "w-full"}`}>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-muted/30 border-b border-border">
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">ID</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">SME</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Corridor</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Value</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Status</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Risk</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filtered.map((s) => (
                    <tr
                      key={s.id}
                      onClick={() => handleSelectShipment(s)}
                      className={`cursor-pointer transition-colors ${
                        selectedShipment?.id === s.id ? "bg-accent/5 border-l-2 border-l-accent" : "hover:bg-muted/20"
                      }`}
                    >
                      <td className="px-5 py-3.5 text-sm font-medium text-foreground font-mono">{s.id}</td>
                      <td className="px-5 py-3.5 text-sm text-muted-foreground">{s.smeEmail}</td>
                      <td className="px-5 py-3.5 text-xs font-mono text-muted-foreground">{s.corridor || "\u2014"}</td>
                      <td className="px-5 py-3.5 text-sm font-medium text-foreground">{s.value ? `$${s.value.toLocaleString()}` : "\u2014"}</td>
                      <td className="px-5 py-3.5"><StatusBadge status={s.status} /></td>
                      <td className="px-5 py-3.5">{s.riskLevel && <RiskBadge level={s.riskLevel} />}</td>
                      <td className="px-5 py-3.5 text-sm text-muted-foreground">{s.lastUpdated}</td>
                    </tr>
                  ))}
                  {filtered.length === 0 && (
                    <tr>
                      <td colSpan={7} className="px-5 py-12 text-center text-sm text-muted-foreground">
                        No shipments match the current filter
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Detail Panel */}
          {selectedShipment && (
            <div className="w-[420px] bg-card border border-border rounded-xl overflow-hidden flex-shrink-0 flex flex-col">
              <div className="px-5 py-4 border-b border-border flex items-center justify-between bg-muted/20">
                <div>
                  <h3 className="text-sm font-semibold text-foreground font-mono">{selectedShipment.id}</h3>
                  <p className="text-xs text-muted-foreground mt-0.5">{selectedShipment.description}</p>
                </div>
                <button onClick={() => setSelectedShipment(null)} className="text-muted-foreground hover:text-foreground p-1 rounded-lg hover:bg-muted transition-colors">
                  <X className="h-4 w-4" />
                </button>
              </div>

              {detailLoading && (
                <div className="px-5 py-2 border-b border-border text-xs text-muted-foreground bg-muted/20">
                  Refreshing shipment details...
                </div>
              )}

              <div className="flex-1 overflow-y-auto p-5 space-y-5">
                <div className="flex items-center gap-2 flex-wrap">
                  <StatusBadge status={selectedShipment.status} />
                  {selectedShipment.riskLevel && <RiskBadge level={selectedShipment.riskLevel} />}
                  {selectedShipment.value && (
                    <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium bg-muted text-foreground">
                      <DollarSign className="h-3 w-3" />
                      {selectedShipment.value.toLocaleString()}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-3 p-3 rounded-lg bg-muted/30 border border-border">
                  <Mail className="h-4 w-4 text-muted-foreground" />
                  <div>
                    <p className="text-xs text-muted-foreground">SME Contact</p>
                    <p className="text-sm font-medium text-foreground">{selectedShipment.smeEmail}</p>
                  </div>
                </div>

                <div>
                  <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5" /> Extracted Data
                  </h4>
                  <div className="space-y-2">
                    {Object.entries(selectedShipment.extractedData).map(([k, v]) => (
                      <div key={k} className="flex justify-between text-sm py-1 border-b border-border/50 last:border-0">
                        <span className="text-muted-foreground">{k}</span>
                        <span className="font-mono text-xs font-medium text-foreground bg-muted px-2 py-0.5 rounded">{v}</span>
                      </div>
                    ))}
                    {Object.keys(selectedShipment.extractedData).length === 0 && (
                      <p className="text-xs text-muted-foreground">No extracted data available</p>
                    )}
                  </div>
                </div>

                {selectedShipment.validationFlags && selectedShipment.validationFlags.length > 0 && (
                  <div>
                    <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                      <AlertTriangle className="h-3.5 w-3.5" /> Validation Flags
                    </h4>
                    <div className="space-y-1.5">
                      {selectedShipment.validationFlags.map((flag, i) => (
                        <div key={i} className="flex items-center gap-2.5 text-sm p-2.5 rounded-lg bg-warning/5 border border-warning/10">
                          <AlertTriangle className="h-3.5 w-3.5 text-warning flex-shrink-0" />
                          <span className="text-foreground">{flag}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div>
                  <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-2.5">AI Analysis</h4>
                  <div className="space-y-2">
                    {selectedShipment.aiMessages.map((msg, i) => (
                      <div key={i} className="p-3 rounded-lg bg-accent/5 border border-accent/10 text-sm text-foreground">
                        <div className="flex gap-2.5">
                          <div className="h-5 w-5 rounded-full bg-accent/10 flex items-center justify-center flex-shrink-0">
                            <span className="text-[9px] font-bold text-accent">AI</span>
                          </div>
                          <span className="leading-relaxed">{msg}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-2.5 flex items-center gap-1.5">
                    <Clock className="h-3.5 w-3.5" /> Timeline
                  </h4>
                  <div className="space-y-0">
                    {selectedShipment.timeline.map((entry, i) => (
                      <div key={i} className="flex gap-3">
                        <div className="flex flex-col items-center">
                          <div className={`h-2.5 w-2.5 rounded-full mt-1 ${i === selectedShipment.timeline.length - 1 ? 'bg-accent' : 'bg-border'}`} />
                          {i < selectedShipment.timeline.length - 1 && <div className="w-px flex-1 bg-border" />}
                        </div>
                        <div className="pb-3">
                          <p className="text-sm text-foreground leading-snug">{entry.event}</p>
                          <p className="text-[11px] text-muted-foreground mt-0.5">{entry.time}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="p-4 border-t border-border bg-muted/20 space-y-2">
                <button
                  onClick={() => handleAction("approve")}
                  disabled={actionLoading}
                  className="w-full flex items-center justify-center gap-2 py-2.5 px-4 text-sm font-medium rounded-lg bg-success text-success-foreground hover:opacity-90 transition-opacity disabled:opacity-50"
                >
                  <CheckCircle className="h-4 w-4" />
                  {actionLoading ? "Processing..." : "Approve Shipment"}
                </button>
                <button
                  onClick={() => handleAction("clarify")}
                  disabled={actionLoading}
                  className="w-full flex items-center justify-center gap-2 py-2.5 px-4 text-sm font-medium rounded-lg border border-warning text-warning hover:bg-warning/10 transition-colors disabled:opacity-50"
                >
                  <MessageSquare className="h-4 w-4" />
                  Request Clarification
                </button>
                <button
                  onClick={() => handleAction("reject")}
                  disabled={actionLoading}
                  className="w-full flex items-center justify-center gap-2 py-2.5 px-4 text-sm font-medium rounded-lg border border-destructive text-destructive hover:bg-destructive/10 transition-colors disabled:opacity-50"
                >
                  <XCircle className="h-4 w-4" />
                  Reject Shipment
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </AgentLayout>
  );
};

export default AgentDashboard;
