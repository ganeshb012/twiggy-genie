/**
 * Parse and validate a user-entered budget string (INR).
 * Accepts plain numbers, commas, optional ₹ / Rs prefix, and up to 2 decimals.
 * Returns:
 *   - `{ value: undefined }` when empty/whitespace
 *   - `{ value: number }` when valid and non-negative
 *   - `{ error: string }` when invalid
 */
export function parseBudgetInput(
  raw: string
): { value: number | undefined; error?: undefined } | { value?: undefined; error: string } {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { value: undefined };
  }

  // Strip optional leading currency symbol/prefix and thousands commas
  const normalized = trimmed
    .replace(/^(?:₹|INR|Rs\.?)\s*/i, "")
    .replace(/,/g, "")
    .replace(/\s+/g, "");

  if (!/^\d+(?:\.\d{1,2})?$/.test(normalized)) {
    return { error: "Enter a valid non-negative amount (up to 2 decimal places)." };
  }

  const parsed = Number(normalized);
  if (!Number.isFinite(parsed) || parsed < 0) {
    return { error: "Budget must be a non-negative number." };
  }

  return { value: parsed };
}

/**
 * Extract a safe same-origin relative redirect path from router location state.
 * Prevents open redirects (`//evil.com`, `https://...`, backslashes, control chars).
 * Keeps invite tokens strictly in-memory in router state instead of query strings/logs.
 */
export function getSafeRedirectPath(locationState: unknown, fallback = "/"): string {
  const from = (locationState as { from?: { pathname?: unknown } } | null)?.from;
  const pathname = typeof from?.pathname === "string" ? from.pathname.trim() : "";

  if (!pathname || !pathname.startsWith("/") || pathname.startsWith("//")) {
    return fallback;
  }
  if (pathname.includes("://") || pathname.includes("\\")) {
    return fallback;
  }
  // Reject ASCII control characters
  if (/[\u0000-\u001F\u007F]/.test(pathname)) {
    return fallback;
  }
  // Never bounce back to auth pages
  if (pathname === "/login" || pathname === "/register") {
    return fallback;
  }

  return pathname;
}
