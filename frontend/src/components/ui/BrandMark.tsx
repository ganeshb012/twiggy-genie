interface BrandMarkProps {
  compact?: boolean;
  className?: string;
}

/**
 * Original minimal geometric brand mark: a clean botanical leaf nestled inside
 * a refined dining cloche curve. No cartoon mascots or emojis.
 */
export function BrandMark({ compact = false, className = "" }: BrandMarkProps) {
  return (
    <div className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      <svg
        width="26"
        height="26"
        viewBox="0 0 28 28"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect
          x="1"
          y="1"
          width="26"
          height="26"
          rx="6"
          fill="#2D5A45"
        />
        <path
          d="M7.5 18.5C7.5 14.3579 10.4101 11 14 11C17.5899 11 20.5 14.3579 20.5 18.5"
          stroke="#FAF9F6"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <path
          d="M6.5 19.25H21.5"
          stroke="#FAF9F6"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <path
          d="M14 11V8.5"
          stroke="#FAF9F6"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <path
          d="M14 8.5C15.8 7 17.5 7.2 18.2 8.2C17.2 9.4 15.6 9.5 14 8.5Z"
          fill="#A9C2B3"
        />
      </svg>
      {!compact && (
        <span className="font-serif text-[19px] font-medium tracking-[-0.015em] text-ink leading-none">
          Twiggy Genie
        </span>
      )}
    </div>
  );
}
