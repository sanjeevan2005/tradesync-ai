import { cn } from "@/lib/utils";

interface RiskBadgeProps {
  level: "Low" | "Medium" | "High";
}

const riskStyles: Record<string, { className: string; dotClass: string }> = {
  Low: { className: "bg-success/10 text-success border border-success/20", dotClass: "bg-success" },
  Medium: { className: "bg-warning/10 text-warning border border-warning/20", dotClass: "bg-warning" },
  High: { className: "bg-destructive/10 text-destructive border border-destructive/20", dotClass: "bg-destructive" },
};

export const RiskBadge = ({ level }: RiskBadgeProps) => {
  const config = riskStyles[level];
  return (
    <span className={cn("inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium", config.className)}>
      <span className={cn("h-1.5 w-1.5 rounded-full", config.dotClass)} />
      {level}
    </span>
  );
};
