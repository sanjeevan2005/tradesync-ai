import React, { useState, useEffect, useRef } from "react";
import ClientLayout from "@/components/ClientLayout";
import { StatusBadge } from "@/components/StatusBadge";
import { apiListShipments, type ShipmentRequest } from "@/lib/api";
import {
  ChevronDown,
  ChevronRight,
  FileText,
  Mail,
  Clock,
  Search,
  Filter,
  Download,
  AlertTriangle,
} from "lucide-react";

type StatusFilter = "all" | "Received" | "Clarification" | "Approved" | "Processing" | "Rejected";
type TypeFilter = "all" | "Import" | "Export" | "Domestic";

const ExpandedRow = ({ shipment }: { shipment: ShipmentRequest }) => (
  <tr>
    <td colSpan={8} className="px-0 py-0">
      <div className="bg-muted/20 border-t border-border px-6 py-5 animate-accordion-down">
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
              <Mail className="h-3.5 w-3.5" /> Email & AI Logs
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
              {shipment.timeline
                .filter((t) => t.event.toLowerCase().includes("email") || t.event.toLowerCase().includes("clarification"))
                .map((t, i) => (
                  <div key={`email-${i}`} className="bg-card border border-border rounded-lg p-3.5 text-sm text-foreground leading-relaxed">
                    <div className="flex gap-2.5">
                      <div className="h-5 w-5 rounded-full bg-primary/10 flex items-center justify-center flex-shrink-0 mt-0.5">
                        <Mail className="h-3 w-3 text-primary" />
                      </div>
                      <div>
                        <span>{t.event}</span>
                        <p className="text-[11px] text-muted-foreground mt-0.5">{t.time}</p>
                      </div>
                    </div>
                  </div>
                ))}
            </div>

            {shipment.validationFlags && shipment.validationFlags.length > 0 && (
              <div className="mt-4">
                <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider mb-2 flex items-center gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5" /> Validation Flags
                </h4>
                <div className="space-y-1.5">
                  {shipment.validationFlags.map((flag, i) => (
                    <div key={i} className="flex items-center gap-2.5 text-sm p-2.5 rounded-lg bg-warning/5 border border-warning/10">
                      <AlertTriangle className="h-3.5 w-3.5 text-warning flex-shrink-0" />
                      <span className="text-foreground">{flag}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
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

const MyRequests = () => {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [typeFilter, setTypeFilter] = useState<TypeFilter>("all");
  const [shipments, setShipments] = useState<ShipmentRequest[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const requestIdRef = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const currentRequestId = requestIdRef.current + 1;
    requestIdRef.current = currentRequestId;

    async function load() {
      setLoading(true);
      try {
        const res = await apiListShipments({
          limit: 200,
          status: statusFilter !== "all" ? statusFilter : undefined,
          shipment_type: typeFilter !== "all" ? typeFilter : undefined,
          search: debouncedSearch || undefined,
        });

        if (requestIdRef.current !== currentRequestId) {
          return;
        }

        setShipments(res.items);
        setTotal(res.total);
      } catch (err) {
        if (requestIdRef.current !== currentRequestId) {
          return;
        }
        console.error("Failed to load requests:", err);
      } finally {
        if (requestIdRef.current === currentRequestId) {
          setLoading(false);
        }
      }
    }
    load();
  }, [statusFilter, typeFilter, debouncedSearch]);

  // Compute status counts from all data (unfiltered)
  const [allShipments, setAllShipments] = useState<ShipmentRequest[]>([]);
  useEffect(() => {
    apiListShipments({ limit: 500 }).then((res) => setAllShipments(res.items)).catch(() => {});
  }, []);

  const statusCounts = {
    all: allShipments.length,
    Received: allShipments.filter((s) => s.status === "Received").length,
    Clarification: allShipments.filter((s) => s.status === "Clarification").length,
    Approved: allShipments.filter((s) => s.status === "Approved").length,
    Processing: allShipments.filter((s) => s.status === "Processing").length,
    Rejected: allShipments.filter((s) => s.status === "Rejected").length,
  };

  return (
    <ClientLayout title="My Requests" subtitle="All your shipment requests in one place">
      <div className="max-w-[1440px] mx-auto space-y-5">
        {/* Filters bar */}
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-center gap-2 flex-wrap">
            {(["all", "Received", "Clarification", "Approved", "Processing", "Rejected"] as StatusFilter[]).map((s) => (
              <button
                key={s}
                onClick={() => setStatusFilter(s)}
                className={`px-3 py-1.5 text-xs font-medium rounded-lg border transition-all ${
                  statusFilter === s
                    ? "bg-primary text-primary-foreground border-primary"
                    : "bg-card text-muted-foreground border-border hover:border-foreground/20"
                }`}
              >
                {s === "all" ? "All" : s}
                <span className="ml-1.5 opacity-60">{statusCounts[s]}</span>
              </button>
            ))}
          </div>
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2">
              <Filter className="h-3.5 w-3.5 text-muted-foreground" />
              <select
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value as TypeFilter)}
                className="text-xs border border-border rounded-lg px-2.5 py-1.5 bg-card text-foreground focus:outline-none focus:ring-2 focus:ring-ring/30"
              >
                <option value="all">All Types</option>
                <option value="Import">Import</option>
                <option value="Export">Export</option>
                <option value="Domestic">Domestic</option>
              </select>
            </div>
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-muted-foreground" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search requests..."
                className="w-56 pl-9 pr-3 py-1.5 text-sm border border-border rounded-lg bg-card text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/30"
              />
            </div>
            <button className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-muted-foreground border border-border rounded-lg hover:bg-muted transition-colors">
              <Download className="h-3.5 w-3.5" /> Export
            </button>
          </div>
        </div>

        {/* Results count */}
        <p className="text-xs text-muted-foreground">
          {loading ? "Loading..." : `Showing ${shipments.length} of ${total} requests \u00b7 Click any row to expand details`}
        </p>

        {/* Full-width table */}
        <div className="bg-card border border-border rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="bg-muted/30 border-b border-border">
                  <th className="w-8"></th>
                  <th className="text-left px-5 py-3 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Shipment ID</th>
                  <th className="text-left px-5 py-3 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Type</th>
                  <th className="text-left px-5 py-3 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Description</th>
                  <th className="text-left px-5 py-3 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Corridor</th>
                  <th className="text-left px-5 py-3 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Value</th>
                  <th className="text-left px-5 py-3 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Status</th>
                  <th className="text-left px-5 py-3 text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">Last Updated</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {shipments.map((s) => (
                  <React.Fragment key={s.id}>
                    <tr
                      onClick={() => setExpandedId(expandedId === s.id ? null : s.id)}
                      className={`cursor-pointer transition-colors ${expandedId === s.id ? 'bg-accent/5' : 'hover:bg-muted/20'}`}
                    >
                      <td className="pl-4 py-3.5 text-muted-foreground">
                        {expandedId === s.id ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                      </td>
                      <td className="px-5 py-3.5 text-sm font-medium text-foreground font-mono">{s.id}</td>
                      <td className="px-5 py-3.5">
                        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-muted text-muted-foreground">{s.type}</span>
                      </td>
                      <td className="px-5 py-3.5 text-sm text-foreground max-w-[200px] truncate">{s.description || "\u2014"}</td>
                      <td className="px-5 py-3.5 text-xs font-mono text-muted-foreground">{s.corridor || "\u2014"}</td>
                      <td className="px-5 py-3.5 text-sm text-foreground font-medium">{s.value ? `$${s.value.toLocaleString()}` : "\u2014"}</td>
                      <td className="px-5 py-3.5"><StatusBadge status={s.status} /></td>
                      <td className="px-5 py-3.5 text-sm text-muted-foreground">{s.lastUpdated}</td>
                    </tr>
                    {expandedId === s.id && <ExpandedRow shipment={s} />}
                  </React.Fragment>
                ))}
                {!loading && shipments.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-5 py-16 text-center text-sm text-muted-foreground">
                      No requests match the current filters
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </ClientLayout>
  );
};

export default MyRequests;
