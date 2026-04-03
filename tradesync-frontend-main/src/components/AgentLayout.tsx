import { ReactNode, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { useNavigate, useLocation } from "react-router-dom";
import {
  LayoutDashboard,
  AlertTriangle,
  LogOut,
  Box,
  ChevronLeft,
} from "lucide-react";
import { cn } from "@/lib/utils";
import NotificationsPopover from "./NotificationsPopover";

interface AgentLayoutProps {
  children: ReactNode;
  title?: string;
  subtitle?: string;
}

const navItems = [
  { label: "Dashboard", icon: LayoutDashboard, path: "/agent", filter: "" },
  { label: "All Shipments", icon: AlertTriangle, path: "/agent?filter=all", filter: "all" },
];

const AgentLayout = ({ children, title, subtitle }: AgentLayoutProps) => {
  const { email, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const handleLogout = () => {
    logout();
    navigate("/");
  };

  const isActive = (path: string) => {
    if (path.includes("?")) return location.pathname + location.search === path;
    return location.pathname === path && !location.search;
  };

  const initials = email ? email.substring(0, 2).toUpperCase() : "AG";

  return (
    <div className="h-screen flex bg-background overflow-hidden">
      <aside
        className={cn(
          "flex flex-col bg-sidebar text-sidebar-foreground transition-all duration-200 relative",
          sidebarOpen ? "w-64" : "w-[68px]"
        )}
      >
        <div className="h-16 flex items-center px-4 border-b border-sidebar-border">
          <div className="flex items-center gap-3 min-w-0">
            <div className="h-8 w-8 rounded-lg bg-accent flex items-center justify-center flex-shrink-0">
              <Box className="h-4 w-4 text-accent-foreground" />
            </div>
            {sidebarOpen && (
              <div className="min-w-0">
                <span className="text-sm font-semibold text-sidebar-primary-foreground tracking-tight block">TradeSync AI</span>
                <span className="text-[10px] text-sidebar-foreground/50 uppercase tracking-widest">Agent Portal</span>
              </div>
            )}
          </div>
        </div>

        <button
          onClick={() => setSidebarOpen(!sidebarOpen)}
          className="absolute -right-3 top-20 h-6 w-6 rounded-full bg-card border border-border shadow-sm flex items-center justify-center text-muted-foreground hover:text-foreground z-10"
        >
          <ChevronLeft className={cn("h-3.5 w-3.5 transition-transform", !sidebarOpen && "rotate-180")} />
        </button>

        <nav className="flex-1 py-4 space-y-1 px-3">
          {sidebarOpen && (
            <p className="px-3 text-[10px] font-semibold text-sidebar-foreground/40 uppercase tracking-widest mb-2">Shipments</p>
          )}
          {navItems.map((item) => (
            <button
              key={item.label}
              onClick={() => navigate(item.path)}
              className={cn(
                "w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all",
                isActive(item.path)
                  ? "bg-sidebar-accent text-sidebar-accent-foreground font-medium"
                  : "text-sidebar-foreground/70 hover:bg-sidebar-accent/40 hover:text-sidebar-foreground"
              )}
            >
              <item.icon className="h-[18px] w-[18px] shrink-0" />
              {sidebarOpen && <span>{item.label}</span>}
            </button>
          ))}

        </nav>

        <div className="p-3 border-t border-sidebar-border">
          <div className={cn("flex items-center gap-3 px-2 py-2", !sidebarOpen && "justify-center px-0")}>
            <div className="h-8 w-8 rounded-full bg-accent flex items-center justify-center flex-shrink-0">
              <span className="text-xs font-medium text-accent-foreground">{initials}</span>
            </div>
            {sidebarOpen && (
              <div className="min-w-0 flex-1">
                <p className="text-xs font-medium text-sidebar-foreground truncate">{email}</p>
                <p className="text-[10px] text-sidebar-foreground/50">Logistics Agent</p>
              </div>
            )}
            {sidebarOpen && (
              <button onClick={handleLogout} className="text-sidebar-foreground/50 hover:text-sidebar-foreground transition-colors" title="Sign Out">
                <LogOut className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 border-b border-border bg-card flex items-center justify-between px-6">
          <div>
            {title && <h1 className="text-sm font-semibold text-foreground">{title}</h1>}
            {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
          </div>
          <div className="flex items-center gap-3">
            <NotificationsPopover />
          </div>
        </header>

        <main className="flex-1 overflow-auto p-6">{children}</main>
      </div>
    </div>
  );
};

export default AgentLayout;
