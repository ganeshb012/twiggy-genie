import { API_BASE_URL, ApiError } from "./apiClient";
import type { ParsedSSEFrame, StreamChatOptions } from "../types/chat";

export function generateClientRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `req-${crypto.randomUUID()}`;
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

/**
 * Stateful incremental SSE frame parser.
 * Handles chunk splits anywhere (mid-UTF-8 handled by TextDecoder stream mode,
 * mid-line, mid-frame, CRLF/LF).
 */
export function createSSEParser(onFrame: (frame: ParsedSSEFrame) => void) {
  let buffer = "";

  const emitBlock = (rawBlock: string) => {
    const trimmed = rawBlock.trim();
    if (!trimmed) return;

    let eventName = "message";
    const dataLines: string[] = [];

    for (const rawLine of rawBlock.split("\n")) {
      const line = rawLine.replace(/\r$/, "");
      if (!line || line.startsWith(":")) {
        continue;
      }
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const raw = line.slice(5);
        dataLines.push(raw.startsWith(" ") ? raw.slice(1) : raw);
      }
    }

    if (dataLines.length === 0) return;

    const rawData = dataLines.join("\n");
    let parsed: unknown = rawData;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      parsed = rawData;
    }

    onFrame({ event: eventName, data: parsed });
  };

  return {
    push(chunk: string) {
      buffer += chunk.replace(/\r\n/g, "\n");
      let separatorIndex = buffer.indexOf("\n\n");
      while (separatorIndex !== -1) {
        const block = buffer.slice(0, separatorIndex);
        buffer = buffer.slice(separatorIndex + 2);
        emitBlock(block);
        separatorIndex = buffer.indexOf("\n\n");
      }
    },
    flush() {
      if (buffer.trim()) {
        emitBlock(buffer);
      }
      buffer = "";
    },
  };
}

function mapStreamHttpError(status: number, detail: string): ApiError {
  if (status === 401) {
    return new ApiError(
      "Your session has expired. Please sign in again.",
      401,
      "UNAUTHORIZED"
    );
  }
  if (status === 409) {
    if (detail.includes("DUPLICATE_REQUEST")) {
      return new ApiError(
        "This message was already submitted. Please wait or send a new message.",
        409,
        "DUPLICATE_REQUEST"
      );
    }
    return new ApiError(
      "A response is already in progress for this conversation. Please wait a moment.",
      409,
      "CONCURRENT_TURN_IN_PROGRESS"
    );
  }
  if (status === 429) {
    return new ApiError(
      "Too many requests right now. Please wait a few seconds before trying again.",
      429,
      "RATE_LIMITED"
    );
  }
  if (status === 404) {
    return new ApiError("Conversation not found.", 404, "NOT_FOUND");
  }
  return new ApiError(
    detail || `Unable to stream response (status ${status}).`,
    status,
    "HTTP_ERROR"
  );
}

/**
 * Authenticated fetch-based SSE client for POST /api/chat/stream.
 * Never retries automatically so uncertain cart/order mutations cannot duplicate.
 */
export async function streamChatTurn({
  conversationId,
  message,
  clientRequestId,
  token,
  signal,
  onEvent,
  onUnauthorized,
}: StreamChatOptions): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify({
        conversation_id: conversationId,
        message,
        client_request_id: clientRequestId,
      }),
      signal,
    });
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError(
      "Connection interrupted. Please check your network and verify your cart or order history before retrying.",
      0,
      "NETWORK_ERROR"
    );
  }

  if (!response.ok) {
    if (response.status === 401) {
      onUnauthorized?.();
    }
    let detail = "";
    try {
      const json = (await response.json()) as Record<string, unknown>;
      if (typeof json.detail === "string") {
        detail = json.detail;
      } else if (typeof json.message === "string") {
        detail = json.message;
      }
    } catch {
      detail = "";
    }
    throw mapStreamHttpError(response.status, detail);
  }

  if (!response.body) {
    throw new ApiError(
      "Streaming is not supported by this browser response.",
      0,
      "NO_STREAM_BODY"
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  const parser = createSSEParser(onEvent);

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
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError(
      "The response stream was interrupted. Please avoid retrying cart or order actions without checking your history first.",
      0,
      "STREAM_INTERRUPTED"
    );
  } finally {
    reader.releaseLock();
  }
}

export function getFriendlyToolLabel(
  tool: string,
  status: "running" | "completed" | "failed"
): string {
  const labels: Record<string, { running: string; done: string; fail: string }> = {
    search_restaurants: {
      running: "Searching restaurants",
      done: "Searched restaurants",
      fail: "Restaurant search failed",
    },
    get_menu: {
      running: "Checking menu",
      done: "Checked menu",
      fail: "Menu lookup failed",
    },
    add_to_cart: {
      running: "Updating cart",
      done: "Added to cart",
      fail: "Could not add to cart",
    },
    update_cart_item: {
      running: "Updating cart",
      done: "Updated cart quantity",
      fail: "Could not update cart",
    },
    remove_from_cart: {
      running: "Updating cart",
      done: "Removed from cart",
      fail: "Could not remove item",
    },
    clear_cart: {
      running: "Clearing cart",
      done: "Cleared cart",
      fail: "Could not clear cart",
    },
    view_cart: {
      running: "Checking cart",
      done: "Checked cart",
      fail: "Could not view cart",
    },
    preview_order: {
      running: "Preparing order preview",
      done: "Prepared order preview",
      fail: "Order preview failed",
    },
    place_order: {
      running: "Confirming order",
      done: "Order processed",
      fail: "Order confirmation failed",
    },
    track_order: {
      running: "Checking order details",
      done: "Checked order details",
      fail: "Could not check order",
    },
    cancel_order: {
      running: "Updating order",
      done: "Cancellation processed",
      fail: "Could not cancel order",
    },
  };

  const entry = labels[tool];
  if (!entry) {
    const readable = tool.replace(/_/g, " ");
    if (status === "running") return `Running ${readable}`;
    if (status === "completed") return `Completed ${readable}`;
    return `Failed ${readable}`;
  }
  if (status === "running") return entry.running;
  if (status === "completed") return entry.done;
  return entry.fail;
}
