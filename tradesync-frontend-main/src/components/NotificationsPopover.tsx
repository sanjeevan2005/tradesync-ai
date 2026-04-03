import { useState, useEffect, useRef } from "react";
import { apiActivityLogs, type ActivityLog } from "@/lib/api";
import { CheckCircle, AlertTriangle, Info, Bell } from "lucide-react";

const iconMap = {
  success: CheckCircle,
  warning: AlertTriangle,
  info: Info,
};

const colorMap = {
  success: "text-success",
  warning: "text-warning",
  info: "text-accent",
};

const dotColorMap = {
  success: "bg-success",
  warning: "bg-warning",
  info: "bg-accent",
};

const bgMap = {
  success: "bg-success/5",
  warning: "bg-warning/5",
  info: "bg-transparent",
};

export default function NotificationsPopover() {
  const [open, setOpen] = useState(false);
  const [logs, setLogs] = useState<ActivityLog[]>([]);
  const [loading, setLoading] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open) {
      setLoading(true);
      apiActivityLogs(undefined, 20)
        .then((res) => setLogs(res.items))
        .catch((err) => console.error("Failed to load activity logs:", err))
        .finally(() => setLoading(false));
    }
  }, [open]);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    if (open) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [open]);

  return (
    <div className="relative" ref={containerRef}>
      <button 
        onClick={() => setOpen(!open)}
        className={`relative transition-colors p-1.5 rounded-lg ${open ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground"}`}
      >
        <Bell className="h-[18px] w-[18px]" />
        {/* We keep the red dot always visible for now representing unread notifications */}
        <span className="absolute top-1 right-1 h-2 w-2 bg-destructive rounded-full ring-2 ring-card" />
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-80 sm:w-96 bg-card border border-border rounded-xl shadow-lg z-50 overflow-hidden flex flex-col max-h-[500px]">
          <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-foreground">Notifications</h3>
            <span className="text-xs text-muted-foreground">{logs.length} recent</span>
          </div>
          
          <div className="flex-1 overflow-y-auto min-h-[100px] p-0">
            {loading ? (
              <div className="p-8 text-center text-sm text-muted-foreground">Loading notifications...</div>
            ) : logs.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">No recent activity.</div>
            ) : (
              <div className="divide-y divide-border">
                {logs.map((log, i) => {
                  const Icon = iconMap[log.type] || Info;
                  return (
                    <div key={i} className={`flex items-start gap-3 p-3 ${bgMap[log.type] || ""} transition-colors hover:bg-muted/50 cursor-default`}>
                      <div className={`h-7 w-7 rounded-lg flex items-center justify-center flex-shrink-0 mt-0.5 ${
                        log.type === "success" ? "bg-success/10" : log.type === "warning" ? "bg-warning/10" : "bg-accent/10"
                      }`}>
                        <Icon className={`h-3.5 w-3.5 ${colorMap[log.type] || "text-accent"}`} />
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm text-foreground leading-snug">{log.event}</p>
                        <p className="text-[10px] text-muted-foreground mt-1">{log.time}</p>
                      </div>
                      <div className={`h-1.5 w-1.5 rounded-full mt-2 flex-shrink-0 ${dotColorMap[log.type] || "bg-accent"}`} />
                    </div>
                  );
                })}
              </div>
            )}
          </div>
          <div className="p-2 border-t border-border bg-muted/10 text-center">
             <button className="text-xs font-medium text-primary hover:text-primary/80 transition-colors">Mark all as read</button>
          </div>
        </div>
      )}
    </div>
  );
}
