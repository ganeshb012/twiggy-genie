import { forwardRef, useId, type InputHTMLAttributes, type ReactNode } from "react";

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
  hint?: string;
  endAdornment?: ReactNode;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, hint, endAdornment, id, className = "", required, ...props }, ref) => {
    const generatedId = useId();
    const inputId = id ?? generatedId;
    const hintId = hint ? `${inputId}-hint` : undefined;
    const errorId = error ? `${inputId}-error` : undefined;
    const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

    return (
      <div className="space-y-1.5 min-w-0">
        <label
          htmlFor={inputId}
          className="block text-[13px] font-medium text-ink leading-5"
        >
          {label}
          {required && (
            <span className="ml-1 text-danger" aria-hidden="true">
              *
            </span>
          )}
        </label>
        <div className="relative min-w-0">
          <input
            ref={ref}
            id={inputId}
            required={required}
            aria-invalid={Boolean(error)}
            aria-describedby={describedBy}
            className={`w-full min-w-0 h-10 px-3 text-[14px] text-ink bg-surface border rounded-md placeholder:text-ink-tertiary disabled:bg-ivory disabled:text-ink-tertiary ${
              endAdornment ? "pr-10" : ""
            } ${
              error
                ? "border-danger focus-visible:outline-danger"
                : "border-border hover:border-border-strong focus:border-forest"
            } ${className}`}
            {...props}
          />
          {endAdornment && (
            <div className="absolute right-1.5 top-1/2 -translate-y-1/2 flex items-center">
              {endAdornment}
            </div>
          )}
        </div>
        {hint && !error && (
          <p id={hintId} className="text-[12px] text-ink-tertiary leading-4">
            {hint}
          </p>
        )}
        {error && (
          <p id={errorId} role="alert" className="text-[12px] text-danger leading-4">
            {error}
          </p>
        )}
      </div>
    );
  }
);

Input.displayName = "Input";
