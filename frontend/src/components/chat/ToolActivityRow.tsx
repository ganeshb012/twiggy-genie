import { AlertCircle, Check, Loader2 } from "lucide-react";
import { getFriendlyToolLabel } from "../../lib/sseClient";
import type { ToolActivity } from "../../types/chat";

interface ToolActivityRowProps {
  activities: ToolActivity[];
}

export function ToolActivityRow({ activities }: ToolActivityRowProps) {
  if (!activities || activities.length === 0) return null;

  return (
    <div
      className="flex flex-wrap items-center gap-1.5"
      aria-label="Live tool activity"
    >
      {activities.map((item) => {
        const label = getFriendlyToolLabel(item.tool, item.status);
        return (
          <span
            key={item.id}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[12px] leading-4 ${
              item.status === "failed"
                ? "bg-danger-soft border-danger-border text-danger"
                : item.status === "running"
                  ? "bg-ivory border-border text-ink"
                  : "bg-surface border-border text-ink-secondary"
            }`}
          >
            {item.status === "running" && (
              <Loader2 className="h-3 w-3 animate-spin text-forest shrink-0" aria-hidden="true" />
            )}
            {item.status === "completed" && (
              <Check className="h-3 w-3 text-forest shrink-0" strokeWidth={2} aria-hidden="true" />
            )}
            {item.status === "failed" && (
              <AlertCircle className="h-3 w-3 text-danger shrink-0" aria-hidden="true" />
            )}
            <span>{label}</span>
          </span>
        );
      })}
    </div>
  );
}
