import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { BackendHealthGate } from "../components/ui/BackendHealthGate";

describe("BackendHealthGate", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("renders children immediately when backend health check succeeds", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    render(
      <BackendHealthGate>
        <div data-testid="app-ready">App Ready</div>
      </BackendHealthGate>
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByTestId("app-ready")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/api\/health$/);
  });

  it("shows starting message, retries every 5s, and recovers automatically when healthy", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ status: "ok" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    render(
      <BackendHealthGate retryIntervalMs={5000} requestTimeoutMs={10000} maxWaitMs={180000}>
        <div data-testid="app-ready">App Ready</div>
      </BackendHealthGate>
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByText("Starting server, please wait...")).toBeInTheDocument();
    expect(screen.queryByTestId("app-ready")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // Advance 5 seconds -> automatic retry succeeds
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("app-ready")).toBeInTheDocument();
  });

  it("shows manual Retry button after 3 minutes and recovers when clicked", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValue(new TypeError("Service unavailable"));

    render(
      <BackendHealthGate retryIntervalMs={5000} requestTimeoutMs={10000} maxWaitMs={10000}>
        <div data-testid="app-ready">App Ready</div>
      </BackendHealthGate>
    );

    // First failure -> wait 5s -> second failure -> wait 5s -> reaches maxWaitMs
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });

    const retryBtn = screen.getByRole("button", { name: /retry/i });
    expect(retryBtn).toBeInTheDocument();

    // Backend recovers before manual retry
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "ok" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    await act(async () => {
      fireEvent.click(retryBtn);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByTestId("app-ready")).toBeInTheDocument();
  });

  it("aborts in-flight request and clears timers on unmount", async () => {
    let capturedSignal: AbortSignal | undefined;
    vi.spyOn(globalThis, "fetch").mockImplementationOnce((_url, init) => {
      capturedSignal = init?.signal as AbortSignal | undefined;
      return new Promise(() => {
        // intentionally pending
      });
    });

    const { unmount } = render(
      <BackendHealthGate>
        <div>App Ready</div>
      </BackendHealthGate>
    );

    expect(capturedSignal?.aborted).toBe(false);
    unmount();
    expect(capturedSignal?.aborted).toBe(true);
  });
});
