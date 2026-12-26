import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Loader2, RefreshCw } from "lucide-react";
import { API_BASE_URL } from "../../lib/apiClient";
import { BrandMark } from "./BrandMark";
import { Button } from "./Button";

export const HEALTH_RETRY_INTERVAL_MS = 5_000;
export const HEALTH_REQUEST_TIMEOUT_MS = 10_000;
export const HEALTH_MAX_WAIT_MS = 180_000; // 3 minutes

type GateState = "checking" | "starting" | "healthy" | "timeout";

interface BackendHealthGateProps {
  children: ReactNode;
  retryIntervalMs?: number;
  requestTimeoutMs?: number;
  maxWaitMs?: number;
}

/**
 * Probes GET /api/health on startup so Render Free Tier cold starts show a calm
 * "Starting server, please wait..." screen and automatically recover when healthy.
 *
 * Only performs idempotent GET /api/health requests; never retries mutations.
 */
export function BackendHealthGate({
  children,
  retryIntervalMs = HEALTH_RETRY_INTERVAL_MS,
  requestTimeoutMs = HEALTH_REQUEST_TIMEOUT_MS,
  maxWaitMs = HEALTH_MAX_WAIT_MS,
}: BackendHealthGateProps) {
  const [state, setState] = useState<GateState>("checking");

  const mountedRef = useRef(true);
  const inFlightRef = useRef(false);
  const retryTimerRef = useRef<number | null>(null);
  const timeoutTimerRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const startedAtRef = useRef<number>(Date.now());

  const clearTimers = useCallback(() => {
    if (retryTimerRef.current !== null) {
      window.clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    if (timeoutTimerRef.current !== null) {
      window.clearTimeout(timeoutTimerRef.current);
      timeoutTimerRef.current = null;
    }
  }, []);

  const abortPending = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
  }, []);

  const runCheck = useCallback(async () => {
    if (!mountedRef.current || inFlightRef.current) return;

    clearTimers();
    inFlightRef.current = true;

    const controller = new AbortController();
    abortRef.current = controller;

    let timedOut = false;
    timeoutTimerRef.current = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, requestTimeoutMs);

    let healthy = false;
    try {
      const response = await fetch(`${API_BASE_URL}/api/health`, {
        method: "GET",
        cache: "no-store",
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      if (response.ok) {
        const data = (await response.json().catch(() => null)) as
          | { status?: unknown }
          | null;
        healthy = !data || data.status === "ok" || data.status === undefined;
      }
    } catch {
      healthy = false;
    } finally {
      if (timeoutTimerRef.current !== null) {
        window.clearTimeout(timeoutTimerRef.current);
        timeoutTimerRef.current = null;
      }
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
      inFlightRef.current = false;
    }

    if (!mountedRef.current) return;

    if (healthy) {
      setState("healthy");
      return;
    }

    const elapsed = Date.now() - startedAtRef.current;
    if (elapsed >= maxWaitMs) {
      setState("timeout");
      return;
    }

    setState("starting");
    // Avoid unused variable warning while keeping timeout semantics explicit
    void timedOut;
    retryTimerRef.current = window.setTimeout(() => {
      void runCheck();
    }, retryIntervalMs);
  }, [clearTimers, maxWaitMs, requestTimeoutMs, retryIntervalMs]);

  const handleManualRetry = useCallback(() => {
    abortPending();
    clearTimers();
    startedAtRef.current = Date.now();
    setState("starting");
    void runCheck();
  }, [abortPending, clearTimers, runCheck]);

  useEffect(() => {
    mountedRef.current = true;
    startedAtRef.current = Date.now();
    void runCheck();

    return () => {
      mountedRef.current = false;
      clearTimers();
      abortPending();
    };
  }, [abortPending, clearTimers, runCheck]);

  if (state === "healthy") {
    return <>{children}</>;
  }

  return (
    <div
      className="min-h-screen bg-canvas flex flex-col items-center justify-center gap-5 px-4 text-center"
      role="status"
      aria-live="polite"
    >
      <BrandMark />

      {state === "timeout" ? (
        <div className="space-y-3 max-w-sm">
          <p className="text-[15px] font-medium text-ink">
            The server is taking longer than expected to respond.
          </p>
          <p className="text-[13px] text-ink-secondary leading-5">
            Please check your connection or try again.
          </p>
          <div className="pt-1">
            <Button type="button" onClick={handleManualRetry}>
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Retry
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-2.5 max-w-sm">
          <div className="flex items-center justify-center gap-2.5 text-forest">
            <Loader2
              className="h-5 w-5 animate-spin shrink-0"
              strokeWidth={1.75}
              aria-hidden="true"
            />
            <p className="text-[15px] font-medium text-ink">
              Starting server, please wait...
            </p>
          </div>
          {state === "starting" && (
            <p className="text-[13px] text-ink-secondary leading-5">
              Waking up the backend service. Normal access will resume automatically.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
