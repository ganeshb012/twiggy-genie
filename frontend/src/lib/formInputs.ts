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
 * Extract a safe post-authentication redirect path from router location state.
 * Only preserves same-origin group invitation links (`/groups/join/<token>`) so
 * a fresh login or registration never lands on a previous user's conversation or
 * private route. Prevents open redirects (`//evil.com`, `https://...`, backslashes).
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
  if (/[\u0000-\u001F\u007F]/.test(pathname)) {
    return fallback;
  }
  // Only resume group invitation links after fresh login/registration
  if (!/^\/groups\/join\/[^/]+$/.test(pathname)) {
    return fallback;
  }

  return pathname;
}
