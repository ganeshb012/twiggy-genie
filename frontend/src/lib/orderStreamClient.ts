import { API_BASE_URL } from "./apiClient";
import type { OrderStreamFrame } from "../types/order";

export interface StreamOrderOptions {
  orderId: string;
  token: string;
  lastEventId?: string | null;
  signal?: AbortSignal;
  onEvent: (frame: OrderStreamFrame) => void;
  onUnauthorized?: () => void;
}

/**
 * Stateful SSE parser supporting `id:`, `event:`, and `data:` lines
 * for `GET /api/orders/{order_id}/stream` reconnect recovery.
 */
export function createOrderSSEParser(onFrame: (frame: OrderStreamFrame) => void) {
  let buffer = "";

  const emitBlock = (rawBlock: string) => {
    if (!rawBlock.trim()) return;
    let id: string | undefined;
    let eventName = "message";
    const dataLines: string[] = [];

    for (const rawLine of rawBlock.split("\n")) {
      const line = rawLine.replace(/\r$/, "");
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("id:")) {
        id = line.slice(3).trim();
      } else if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const val = line.slice(5);
        dataLines.push(val.startsWith(" ") ? val.slice(1) : val);
      }
    }

    if (dataLines.length === 0) return;
    let data: Record<string, unknown> = {};
    try {
      const parsed = JSON.parse(dataLines.join("\n"));
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        data = parsed as Record<string, unknown>;
      }
    } catch {
      data = {};
    }
    onFrame({ id, event: eventName, data });
  };

  return {
    push(chunk: string) {
      buffer += chunk.replace(/\r\n/g, "\n");
      let sep = buffer.indexOf("\n\n");
      while (sep !== -1) {
        emitBlock(buffer.slice(0, sep));
        buffer = buffer.slice(sep + 2);
        sep = buffer.indexOf("\n\n");
      }
    },
    flush() {
      if (buffer.trim()) emitBlock(buffer);
      buffer = "";
    },
  };
}

/**
 * Authenticated fetch-based SSE reader for GET /api/orders/{order_id}/stream.
 * Sends Bearer token in Authorization header only (never in URL query string).
 * Passes Last-Event-ID on reconnect for zero duplicate transitions.
 */
export async function streamOrderTracking({
  orderId,
  token,
  lastEventId,
  signal,
  onEvent,
  onUnauthorized,
}: StreamOrderOptions): Promise<string | null> {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    Accept: "text/event-stream",
  };
  if (lastEventId) {
    headers["Last-Event-ID"] = lastEventId;
  }

  const response = await fetch(
    `${API_BASE_URL}/api/orders/${encodeURIComponent(orderId)}/stream`,
    { method: "GET", headers, signal }
  );

  if (response.status === 401) {
    onUnauthorized?.();
    throw new Error("Session expired.");
  }
  if (!response.ok) {
    throw new Error(`Order stream failed (${response.status}).`);
  }
  if (!response.body) {
    throw new Error("Streaming response body is unavailable.");
  }

  let latestId: string | null = lastEventId ?? null;
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  const parser = createOrderSSEParser((frame) => {
    if (frame.id) latestId = frame.id;
    onEvent(frame);
  });

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        parser.push(decoder.decode());
        parser.flush();
        break;
      }
      if (value) {
        parser.push(decoder.decode(value, { stream: true }));
      }
    }
  } finally {
    reader.releaseLock();
  }

  return latestId;
}
