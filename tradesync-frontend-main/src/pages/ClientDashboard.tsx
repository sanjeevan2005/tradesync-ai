import React, { useState, useEffect } from "react";
import ClientLayout from "@/components/ClientLayout";
import { StatusBadge } from "@/components/StatusBadge";
import {
  apiListShipments,
  apiAnalyticsSummary,
  apiAnalyticsWeekly,
  apiAnalyticsMonthly,
  apiActivityLogs,
  type ShipmentRequest,
  type ActivityLog,
} from "@/lib/api";
import {
  Package,
  CheckCircle,
  Clock,
  ChevronDown,
  ChevronRight,
  TrendingUp,
  TrendingDown,
  ArrowRight,
  Plus,
  FileText,
  Mail,
  DollarSign,
  BarChart3,
  Zap,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/lib/auth-context";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
} from "recharts";

const dotColorMap: Record<string, string> = {
  success: "bg-success",
  warning: "bg-warning",
  info: "bg-accent",
};

const ExpandedRow = ({ shipment }: { shipment: ShipmentRequest }) => (
  <tr>
    <td colSpan={7} className="px-0 py-0">
      <div className="bg-muted/20 border-t border-border px-6 py-5">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div>
            <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-3 flex items-center gap-1.5">
              <FileText className="h-3.5 w-3.5" /> Extracted Data
            </h4>
            <div className="bg-card border border-border rounded-lg p-4 space-y-2.5">
              {Object.entries(shipment.extractedData).map(([key, value]) => (
                <div key={key} className="flex justify-between text-sm">
                  <span className="text-muted-foreground">{key}</span>
                  <span className="font-mono text-xs font-medium text-foreground bg-muted px-2 py-0.5 rounded">{value}</span>
                </div>
              ))}
              {Object.keys(shipment.extractedData).length === 0 && (
                <p className="text-xs text-muted-foreground">No extracted data available yet</p>
              )}
            </div>
          </div>
          <div>
            <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-3 flex items-center gap-1.5">
              <Mail className="h-3.5 w-3.5" /> AI Messages
            </h4>
            <div className="space-y-2">
              {shipment.aiMessages.map((msg, i) => (
                <div key={i} className="bg-card border border-border rounded-lg p-3.5 text-sm text-foreground leading-relaxed">
                  <div className="flex gap-2.5">
                    <div className="h-5 w-5 rounded-full bg-accent/10 flex items-center justify-center flex-shrink-0 mt-0.5">
                      <span className="text-[9px] font-bold text-accent">AI</span>
                    </div>
                    <span>{msg}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div>
            <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-3 flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5" /> Timeline
            </h4>
            <div className="bg-card border border-border rounded-lg p-4">
              <div className="space-y-0">
                {shipment.timeline.map((entry, i) => (
                  <div key={i} className="flex gap-3">
                    <div className="flex flex-col items-center">
                      <div className={`h-2.5 w-2.5 rounded-full mt-1 ${i === shipment.timeline.length - 1 ? 'bg-accent' : 'bg-border'}`} />
                      {i < shipment.timeline.length - 1 && <div className="w-px flex-1 bg-border my-0.5" />}
                    </div>
                    <div className="pb-3.5">
                      <p className="text-sm text-foreground leading-snug">{entry.event}</p>
                      <p className="text-[11px] text-muted-foreground mt-0.5">{entry.time}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </td>
  </tr>
);

const CHART_COLORS = {
  sent: "hsl(214, 47%, 47%)",
  approved: "hsl(152, 55%, 42%)",
  rejected: "hsl(0, 65%, 51%)",
  area: "hsl(214, 47%, 47%)",
};

const PIE_COLORS = [
  "hsl(152, 55%, 42%)",
  "hsl(38, 82%, 50%)",
  "hsl(214, 47%, 47%)",
  "hsl(222, 44%, 89%)",
  "hsl(0, 65%, 51%)",
];

const ClientDashboard = () => {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [shipments, setShipments] = useState<ShipmentRequest[]>([]);
  const [logs, setLogs] = useState<ActivityLog[]>([]);
  const [summary, setSummary] = useState<any>(null);
  const [weeklyData, setWeeklyData] = useState<any[]>([]);
  const [monthlyData, setMonthlyData] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  const { email } = useAuth();
  const firstName = email?.split("@")[0] || "User";

  useEffect(() => {
    async function load() {
      try {
        const [shipmentsRes, summaryRes, weeklyRes, monthlyRes, logsRes] = await Promise.all([
          apiListShipments({ limit: 50 }),
          apiAnalyticsSummary(),
          apiAnalyticsWeekly(),
          apiAnalyticsMonthly(),
          apiActivityLogs(undefined, 6),
        ]);
        setShipments(shipmentsRes.items);
        setSummary(summaryRes);
        setWeeklyData(weeklyRes.data);
        setMonthlyData(monthlyRes.data);
        setLogs(logsRes.items);
      } catch (err) {
        console.error("Failed to load dashboard data:", err);
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const totalValue = summary?.totalValue ?? shipments.reduce((sum, s) => sum + (s.value || 0), 0);
  const approved = summary?.approved ?? shipments.filter((s) => s.status === "Approved").length;
  const approvalRate = summary?.approvalRate ?? (shipments.length > 0 ? Math.round((approved / shipments.length) * 100) : 0);

  const statusCounts = summary?.statusCounts ?? {};
  const statusDistribution = [
    { name: "Approved", value: statusCounts.Approved ?? shipments.filter((s) => s.status === "Approved").length },
    { name: "Clarification", value: statusCounts.Clarification ?? shipments.filter((s) => s.status === "Clarification").length },
    { name: "Processing", value: statusCounts.Processing ?? shipments.filter((s) => s.status === "Processing").length },
    { name: "Received", value: statusCounts.Received ?? shipments.filter((s) => s.status === "Received").length },
    { name: "Rejected", value: statusCounts.Rejected ?? shipments.filter((s) => s.status === "Rejected").length },
  ].filter((d) => d.value > 0);

  const summaryCards = [
    { label: "Total Shipments", value: summary?.totalShipments ?? shipments.length, change: `${shipments.length} total`, icon: Package, trend: "up" as const, color: "text-accent" },
    { label: "Total Value", value: `$${(totalValue / 1000).toFixed(0)}K`, change: "Declared value", icon: DollarSign, trend: "up" as const, color: "text-success" },
    { label: "Approval Rate", value: `${approvalRate}%`, change: `${approved} approved`, icon: CheckCircle, trend: "up" as const, color: "text-success" },
    { label: "Avg Processing", value: "4.2h", change: "Automated pipeline", icon: Zap, trend: "down" as const, color: "text-accent" },
  ];

  if (loading) {
    return (
      <ClientLayout title="TradeSync" subtitle={`Welcome back, ${firstName}`}>
        <div className="flex items-center justify-center h-64">
          <p className="text-sm text-muted-foreground">Loading dashboard...</p>
        </div>
      </ClientLayout>
    );
  }

  return (
    <ClientLayout title="TradeSync" subtitle={`Welcome back, ${firstName}`}>
      <div className="max-w-[1360px] mx-auto space-y-6">
        {/* Top bar */}
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-foreground">TradeSync</h2>
            <p className="text-sm text-muted-foreground">Track your shipments and pre-clearance status</p>
          </div>
          <button
            onClick={() => navigate("/new-shipment")}
            className="flex items-center gap-2 px-4 py-2.5 text-sm font-medium rounded-lg bg-accent text-accent-foreground hover:opacity-90 transition-all shadow-sm"
          >
            <Plus className="h-4 w-4" />
            New Shipment
          </button>
        </div>

        {/* Summary Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {summaryCards.map((card) => (
            <div key={card.label} className="bg-card border border-border rounded-xl p-5 hover:shadow-md transition-all group">
              <div className="flex items-center justify-between mb-4">
                <div className={`h-10 w-10 rounded-lg bg-muted flex items-center justify-center`}>
                  <card.icon className={`h-5 w-5 ${card.color}`} />
                </div>
                <span className={`flex items-center gap-0.5 text-[11px] font-medium ${card.trend === "up" ? "text-success" : "text-accent"}`}>
                  {card.trend === "up" ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
                </span>
              </div>
              <p className="text-2xl font-bold text-foreground tracking-tight">{card.value}</p>
              <p className="text-xs text-muted-foreground mt-1.5">{card.change}</p>
              <p className="text-[11px] text-muted-foreground/60 mt-0.5">{card.label}</p>
            </div>
          ))}
        </div>

        {/* Charts Row */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2 bg-card border border-border rounded-xl p-5">
            <div className="flex items-center justify-between mb-5">
              <div>
                <h3 className="text-sm font-semibold text-foreground flex items-center gap-2">
                  <BarChart3 className="h-4 w-4 text-muted-foreground" />
                  Weekly Shipment Volume
                </h3>
                <p className="text-xs text-muted-foreground mt-0.5">Sent vs Approved vs Rejected</p>
              </div>
              <div className="flex items-center gap-4 text-[11px]">
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: CHART_COLORS.sent }} /> Sent</span>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: CHART_COLORS.approved }} /> Approved</span>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: CHART_COLORS.rejected }} /> Rejected</span>
              </div>
            </div>
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={weeklyData} barGap={2} barCategoryGap="20%">
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(222, 30%, 86%)" vertical={false} />
                <XAxis dataKey="day" tick={{ fontSize: 11, fill: "hsl(213, 20%, 46%)" }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fontSize: 11, fill: "hsl(213, 20%, 46%)" }} axisLine={false} tickLine={false} width={30} />
                <Tooltip contentStyle={{ backgroundColor: "hsl(210, 33%, 97%)", border: "1px solid hsl(222, 30%, 86%)", borderRadius: "8px", fontSize: "12px", boxShadow: "0 4px 12px rgba(0,0,0,0.06)" }} />
                <Bar dataKey="sent" fill={CHART_COLORS.sent} radius={[4, 4, 0, 0]} />
                <Bar dataKey="approved" fill={CHART_COLORS.approved} radius={[4, 4, 0, 0]} />
                <Bar dataKey="rejected" fill={CHART_COLORS.rejected} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="bg-card border border-border rounded-xl p-5">
            <h3 className="text-sm font-semibold text-foreground mb-1">Status Distribution</h3>
            <p className="text-xs text-muted-foreground mb-4">Current shipment breakdown</p>
            <ResponsiveContainer width="100%" height={180}>
              <PieChart>
                <Pie data={statusDistribution} cx="50%" cy="50%" innerRadius={50} outerRadius={75} paddingAngle={3} dataKey="value">
                  {statusDistribution.map((_, index) => (
                    <Cell key={`cell-${index}`} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: "hsl(210, 33%, 97%)", border: "1px solid hsl(222, 30%, 86%)", borderRadius: "8px", fontSize: "12px" }} />
              </PieChart>
            </ResponsiveContainer>
            <div className="space-y-2 mt-2">
              {statusDistribution.map((item, i) => (
                <div key={item.name} className="flex items-center justify-between text-xs">
                  <span className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: PIE_COLORS[i % PIE_COLORS.length] }} />
                    <span className="text-muted-foreground">{item.name}</span>
                  </span>
                  <span className="font-medium text-foreground">{item.value}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Trend Chart */}
        <div className="bg-card border border-border rounded-xl p-5">
          <div className="flex items-center justify-between mb-5">
            <div>
              <h3 className="text-sm font-semibold text-foreground">Monthly Volume Trend</h3>
              <p className="text-xs text-muted-foreground mt-0.5">Shipment volume over recent months</p>
            </div>
            <div className="flex items-center gap-1.5 text-[11px] text-success font-medium">
              <TrendingUp className="h-3 w-3" /> Active
            </div>
          </div>
          <ResponsiveContainer width="100%" height={200}>
            <AreaChart data={monthlyData}>
              <defs>
                <linearGradient id="areaGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={CHART_COLORS.area} stopOpacity={0.15} />
                  <stop offset="95%" stopColor={CHART_COLORS.area} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="hsl(222, 30%, 86%)" vertical={false} />
              <XAxis dataKey="month" tick={{ fontSize: 11, fill: "hsl(213, 20%, 46%)" }} axisLine={false} tickLine={false} />
              <YAxis tick={{ fontSize: 11, fill: "hsl(213, 20%, 46%)" }} axisLine={false} tickLine={false} width={30} />
              <Tooltip contentStyle={{ backgroundColor: "hsl(210, 33%, 97%)", border: "1px solid hsl(222, 30%, 86%)", borderRadius: "8px", fontSize: "12px", boxShadow: "0 4px 12px rgba(0,0,0,0.06)" }} />
              <Area type="monotone" dataKey="volume" stroke={CHART_COLORS.area} strokeWidth={2} fill="url(#areaGradient)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>

        {/* Main content: Table + Activity */}
        <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
          <div className="xl:col-span-3 bg-card border border-border rounded-xl overflow-hidden">
            <div className="px-5 py-4 border-b border-border flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-foreground">Recent Requests</h3>
                <p className="text-xs text-muted-foreground mt-0.5">{shipments.length} shipments &middot; Click to expand</p>
              </div>
              <button
                onClick={() => navigate("/requests")}
                className="text-xs text-accent hover:underline flex items-center gap-1 font-medium"
              >
                View all <ArrowRight className="h-3 w-3" />
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-muted/30">
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Shipment ID</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Type</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Corridor</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Value</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Status</th>
                    <th className="text-left px-5 py-2.5 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Updated</th>
                    <th className="w-8"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {shipments.slice(0, 5).map((s) => (
                    <React.Fragment key={s.id}>
                      <tr
                        onClick={() => setExpandedId(expandedId === s.id ? null : s.id)}
                        className={`cursor-pointer transition-colors ${expandedId === s.id ? 'bg-accent/5' : 'hover:bg-muted/20'}`}
                      >
                        <td className="px-5 py-3.5 text-sm font-medium text-foreground font-mono">{s.id}</td>
                        <td className="px-5 py-3.5">
                          <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-muted text-muted-foreground">{s.type}</span>
                        </td>
                        <td className="px-5 py-3.5 text-sm text-muted-foreground font-mono text-xs">{s.corridor || "\u2014"}</td>
                        <td className="px-5 py-3.5 text-sm text-foreground font-medium">{s.value ? `$${s.value.toLocaleString()}` : "\u2014"}</td>
                        <td className="px-5 py-3.5"><StatusBadge status={s.status} /></td>
                        <td className="px-5 py-3.5 text-sm text-muted-foreground">{s.lastUpdated}</td>
                        <td className="px-5 py-3.5 text-muted-foreground">
                          {expandedId === s.id ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                        </td>
                      </tr>
                      {expandedId === s.id && <ExpandedRow shipment={s} />}
                    </React.Fragment>
                  ))}
                  {shipments.length === 0 && (
                    <tr>
                      <td colSpan={7} className="px-5 py-12 text-center text-sm text-muted-foreground">
                        No shipments yet. Submit your first request!
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Activity Feed */}
          <div className="xl:col-span-1 bg-card border border-border rounded-xl overflow-hidden flex flex-col">
            <div className="px-5 py-4 border-b border-border">
              <h3 className="text-sm font-semibold text-foreground">Recent Activity</h3>
              <p className="text-xs text-muted-foreground mt-0.5">Latest events</p>
            </div>
            <div className="flex-1 divide-y divide-border">
              {logs.map((log, i) => (
                <div key={i} className="px-5 py-3.5 hover:bg-muted/20 transition-colors">
                  <div className="flex items-start gap-3">
                    <div className={`h-2 w-2 rounded-full mt-1.5 flex-shrink-0 ${dotColorMap[log.type] || "bg-accent"}`} />
                    <div className="min-w-0">
                      <p className="text-xs text-foreground leading-snug">{log.event}</p>
                      <p className="text-[10px] text-muted-foreground mt-1">{log.time}</p>
                    </div>
                  </div>
                </div>
              ))}
              {logs.length === 0 && (
                <div className="px-5 py-8 text-center text-xs text-muted-foreground">No activity yet</div>
              )}
            </div>
            <div className="px-5 py-3 border-t border-border">
              <button
                onClick={() => navigate("/activity")}
                className="text-xs text-accent hover:underline flex items-center gap-1 font-medium"
              >
                View all activity <ArrowRight className="h-3 w-3" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </ClientLayout>
  );
};

export default ClientDashboard;
