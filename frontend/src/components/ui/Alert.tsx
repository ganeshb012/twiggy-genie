import type { ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from "lucide-react";

type AlertVariant = "error" | "success" | "info" | "warning";

interface AlertProps {
  variant?: AlertVariant;
  title?: string;
  children: ReactNode;
  className?: string;
}

const styles: Record<
  AlertVariant,
  { container: string; iconColor: string; Icon: typeof Info }
> = {
  error: {
    container: "bg-danger-soft border-danger-border text-danger",
    iconColor: "text-danger",
    Icon: AlertCircle,
  },
  success: {
    container: "bg-forest-soft border-forest/20 text-forest",
    iconColor: "text-forest",
    Icon: CheckCircle2,
  },
  warning: {
    container: "bg-warning-soft border-warning-border text-warning",
    iconColor: "text-warning",
    Icon: TriangleAlert,
  },
  info: {
    container: "bg-ivory border-border text-ink-secondary",
    iconColor: "text-ink-secondary",
    Icon: Info,
  },
};

export function Alert({
  variant = "info",
  title,
  children,
  className = "",
}: AlertProps) {
  const { container, iconColor, Icon } = styles[variant];
  return (
    <div
      role={variant === "error" ? "alert" : "status"}
      className={`flex items-start gap-2.5 px-3.5 py-2.5 border rounded-md text-[13px] leading-5 ${container} ${className}`}
    >
      <Icon className={`h-4 w-4 shrink-0 mt-0.5 ${iconColor}`} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        {title && <p className="font-medium mb-0.5">{title}</p>}
        <div>{children}</div>
      </div>
    </div>
  );
}
