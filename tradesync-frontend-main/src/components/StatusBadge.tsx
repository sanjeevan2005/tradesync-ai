import { cn } from "@/lib/utils";

interface StatusBadgeProps {
  status: "Received" | "Clarification" | "Approved" | "Processing" | "Rejected";
}

const statusConfig: Record<string, { className: string; dotClass: string }> = {
  Received: { className: "bg-muted text-muted-foreground", dotClass: "bg-muted-foreground" },
  Clarification: { className: "bg-warning/10 text-warning border border-warning/20", dotClass: "bg-warning" },
  Approved: { className: "bg-success/10 text-success border border-success/20", dotClass: "bg-success" },
  Processing: { className: "bg-accent/10 text-accent border border-accent/20", dotClass: "bg-accent" },
  Rejected: { className: "bg-destructive/10 text-destructive border border-destructive/20", dotClass: "bg-destructive" },
};

export const StatusBadge = ({ status }: StatusBadgeProps) => {
  const config = statusConfig[status] || statusConfig.Received;
  return (
    <span className={cn("inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium", config.className)}>
      <span className={cn("h-1.5 w-1.5 rounded-full", config.dotClass)} />
      {status}
    </span>
  );
};
