import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  description: string;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className = "",
}: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center justify-center text-center px-6 py-10 ${className}`}
    >
      <div className="h-10 w-10 rounded-md bg-ivory border border-border flex items-center justify-center text-ink-secondary mb-3.5">
        <Icon className="h-5 w-5" strokeWidth={1.6} aria-hidden="true" />
      </div>
      <h3 className="text-[15px] font-medium text-ink mb-1">{title}</h3>
      <p className="text-[13px] text-ink-secondary max-w-[340px] leading-5">
        {description}
      </p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
