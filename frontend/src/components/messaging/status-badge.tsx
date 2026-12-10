import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const STYLES: Record<string, string> = {
  DRAFT: "bg-muted text-muted-foreground",
  SCHEDULED: "bg-sky-500/10 text-sky-600",
  SENDING: "bg-primary/10 text-primary",
  PAUSED: "bg-amber-500/10 text-amber-600",
  COMPLETED: "bg-emerald-500/10 text-emerald-600",
  CANCELLED: "bg-muted text-muted-foreground",
  FAILED: "bg-destructive/10 text-destructive",
  ACTIVE: "bg-emerald-500/10 text-emerald-600",
};

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  return (
    <Badge variant="secondary" className={cn("border-0 font-medium", STYLES[status])}>
      {label ?? status.charAt(0) + status.slice(1).toLowerCase()}
    </Badge>
  );
}
