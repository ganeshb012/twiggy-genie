import { afterEach, describe, expect, it, vi } from "vitest";
import { createSSEParser, streamChatTurn } from "../lib/sseClient";
import type { ParsedSSEFrame } from "../types/chat";

function makeStream(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
}

describe("createSSEParser", () => {
  it("parses partial chunks split mid-frame and normalizes CRLF", () => {
    const frames: ParsedSSEFrame[] = [];
    const parser = createSSEParser((f) => frames.push(f));

    parser.push("event: text_");
    parser.push('delta\r\ndata: {"delta":"Hel');
    parser.push('lo"}\r\n\r\nevent: done\ndata: {"status":"ok"}\n\n');
    parser.flush();

    expect(frames).toEqual([
      { event: "text_delta", data: { delta: "Hello" } },
      { event: "done", data: { status: "ok" } },
    ]);
  });

  it("handles multilingual UTF-8 text (Hindi & Marathi) split across byte boundaries", async () => {
    const encoder = new TextEncoder();
    const payload =
      'event: text_delta\ndata: {"delta":"नमस्ते, आज काय खायचे आहे?"}\n\nevent: done\ndata: {"status":"ok"}\n\n';
    const bytes = encoder.encode(payload);
    // Split right through a multi-byte UTF-8 character
    const splitPoint = bytes.indexOf(0xe0) + 1;

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, splitPoint));
        controller.enqueue(bytes.slice(splitPoint));
        controller.close();
      },
    });

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(stream, {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        })
      )
    );

    const frames: ParsedSSEFrame[] = [];
    await streamChatTurn({
      conversationId: "conv-1",
      message: "आज काय खायचे आहे?",
      clientRequestId: "req-12345678",
      token: "jwt-token",
      onEvent: (f) => frames.push(f),
    });

    expect(frames[0]).toEqual({
      event: "text_delta",
      data: { delta: "नमस्ते, आज काय खायचे आहे?" },
    });
    expect(frames[1]).toEqual({ event: "done", data: { status: "ok" } });
  });
});

describe("streamChatTurn error handling", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("triggers onUnauthorized on 401 without retrying", async () => {
    const onUnauthorized = vi.fn();
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Token expired" }), { status: 401 })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      streamChatTurn({
        conversationId: "conv-1",
        message: "hi",
        clientRequestId: "req-unauth-1",
        token: "expired",
        onEvent: () => {},
        onUnauthorized,
      })
    ).rejects.toThrow(/session has expired/i);

    expect(onUnauthorized).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("maps 409 DUPLICATE_REQUEST and 429 RATE_LIMITED accurately without retry", async () => {
    const dupFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "DUPLICATE_REQUEST" }), { status: 409 })
    );
    vi.stubGlobal("fetch", dupFetch);

    await expect(
      streamChatTurn({
        conversationId: "conv-1",
        message: "add dosa",
        clientRequestId: "req-dup-1234",
        token: "tok",
        onEvent: () => {},
      })
    ).rejects.toThrow(/already submitted/i);
    expect(dupFetch).toHaveBeenCalledTimes(1);

    const rateFetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: "Too many requests" }), { status: 429 })
    );
    vi.stubGlobal("fetch", rateFetch);

    await expect(
      streamChatTurn({
        conversationId: "conv-1",
        message: "search",
        clientRequestId: "req-429-1234",
        token: "tok",
        onEvent: () => {},
      })
    ).rejects.toThrow(/too many requests/i);
    expect(rateFetch).toHaveBeenCalledTimes(1);
  });

  it("streams incremental events in order", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          makeStream([
            'event: turn_started\ndata: {"conversation_id":"c1"}\n\n',
            'event: tool_started\ndata: {"tool":"search_restaurants"}\n\n',
            'event: tool_completed\ndata: {"tool":"search_restaurants","ok":true}\n\n',
            'event: done\ndata: {"status":"ok"}\n\n',
          ]),
          { status: 200, headers: { "Content-Type": "text/event-stream" } }
        )
      )
    );

    const names: string[] = [];
    await streamChatTurn({
      conversationId: "c1",
      message: "Find veg food",
      clientRequestId: "req-order-123",
      token: "tok",
      onEvent: (f) => names.push(f.event),
    });

    expect(names).toEqual([
      "turn_started",
      "tool_started",
      "tool_completed",
      "done",
    ]);
  });

  it("preserves exact leading and trailing whitespace across text_delta chunks", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          makeStream([
            'event: text_delta\ndata: {"delta":"Here are open vegetarian"}\n\n',
            'event: text_delta\ndata: {"delta":" restaurants"}\n\n',
            'event: text_delta\ndata: {"delta":" at Coastal Point 47"}\n\n',
            'event: text_delta\ndata: {"delta":"."}\n\n',
            'event: done\ndata: {"status":"ok"}\n\n',
          ]),
          { status: 200, headers: { "Content-Type": "text/event-stream" } }
        )
      )
    );

    let assembled = "";
    await streamChatTurn({
      conversationId: "c1",
      message: "Find veg food",
      clientRequestId: "req-ws-1234",
      token: "tok",
      onEvent: (f) => {
        if (f.event === "text_delta") {
          assembled += String((f.data as { delta: string }).delta);
        }
      },
    });

    expect(assembled).toBe("Here are open vegetarian restaurants at Coastal Point 47.");
  });
});
