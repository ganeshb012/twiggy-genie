import { forwardRef, useId, type SelectHTMLAttributes } from "react";
import { ChevronDown } from "lucide-react";

interface SelectOption {
  value: string;
  label: string;
}

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  options: ReadonlyArray<SelectOption>;
  placeholder?: string;
  error?: string;
  hint?: string;
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(
  (
    { label, options, placeholder, error, hint, id, className = "", required, ...props },
    ref
  ) => {
    const generatedId = useId();
    const selectId = id ?? generatedId;
    const hintId = hint ? `${selectId}-hint` : undefined;
    const errorId = error ? `${selectId}-error` : undefined;
    const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

    return (
      <div className="space-y-1.5 min-w-0">
        <label
          htmlFor={selectId}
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
          <select
            ref={ref}
            id={selectId}
            required={required}
            aria-invalid={Boolean(error)}
            aria-describedby={describedBy}
            className={`w-full min-w-0 h-10 pl-3 pr-9 text-[14px] text-ink bg-surface border rounded-md appearance-none disabled:bg-ivory disabled:text-ink-tertiary ${
              error
                ? "border-danger focus-visible:outline-danger"
                : "border-border hover:border-border-strong focus:border-forest"
            } ${className}`}
            {...props}
          >
            {placeholder && (
              <option value="" disabled>
                {placeholder}
              </option>
            )}
            {options.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <ChevronDown
            className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 h-4 w-4 text-ink-tertiary"
            aria-hidden="true"
          />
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

Select.displayName = "Select";
