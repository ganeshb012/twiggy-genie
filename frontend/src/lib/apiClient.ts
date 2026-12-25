import type {
  AuthResponse,
  ConversationCreateRequest,
  ConversationDetailResponse,
  ConversationListResponse,
  ConversationSummary,
  LoginRequest,
  ProfileResponse,
  ProfileUpdateRequest,
  RegisterRequest,
} from "../types/api";
import type {
  CartAddItemRequest,
  CartBudgetApprovalRequest,
  CartResponse,
  CartUpdateItemRequest,
} from "../types/cart";
import type {
  CheckoutConfirmRequest,
  CheckoutConfirmResponse,
  CheckoutPreviewRequest,
  CheckoutPreviewResponse,
} from "../types/checkout";
import type {
  OrderDetailResponse,
  OrderFeedbackResponse,
  OrderListResponse,
  ReorderResponse,
} from "../types/order";
import type {
  GroupCheckoutConfirmResponse,
  GroupCheckoutPreview,
  GroupOrderDetail,
  GroupSummary,
} from "../types/group";

const RAW_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";

/**
 * Normalize API base URL:
 * - Uses VITE_API_BASE_URL when configured (e.g. http://localhost:8000)
 * - Falls back to relative path so Vite dev proxy handles /api seamlessly
 */
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, "");

const TOKEN_STORAGE_KEY = "twiggy_genie_access_token";

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors (e.g. private browsing restrictions)
  }
}

export class ApiError extends Error {
  status: number;
  code?: string;
  details?: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    code?: string,
    details?: Record<string, unknown>
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

let onUnauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorizedHandler = handler;
}

interface ValidationErrorItem {
  loc?: Array<string | number>;
  msg?: string;
}

function extractErrorDetail(body: unknown, fallback: string): {
  message: string;
  code?: string;
  details?: Record<string, unknown>;
} {
  if (!body || typeof body !== "object") {
    return { message: fallback };
  }

  const record = body as Record<string, unknown>;

  if (typeof record.detail === "string") {
    return { message: record.detail };
  }

  if (record.detail && typeof record.detail === "object" && !Array.isArray(record.detail)) {
    const nested = record.detail as Record<string, unknown>;
    const message =
      typeof nested.message === "string"
        ? nested.message
        : typeof nested.error === "string"
          ? nested.error
          : fallback;
    const code = typeof nested.error_code === "string" ? nested.error_code : undefined;
    const details =
      nested.details && typeof nested.details === "object" && !Array.isArray(nested.details)
        ? (nested.details as Record<string, unknown>)
        : undefined;
    return { message, code, details };
  }

  if (Array.isArray(record.detail)) {
    const items = record.detail as ValidationErrorItem[];
    const formatted = items
      .map((item) => {
        const field = Array.isArray(item.loc)
          ? item.loc.filter((part) => part !== "body").join(".")
          : "";
        return field ? `${field}: ${item.msg ?? "invalid value"}` : item.msg ?? "";
      })
      .filter(Boolean)
      .join(" · ");
    if (formatted) {
      return { message: formatted };
    }
  }

  if (typeof record.message === "string") {
    const code = typeof record.error_code === "string" ? record.error_code : undefined;
    return { message: record.message, code };
  }

  return { message: fallback };
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  auth?: boolean;
  /** Suppress global 401 session-expiry redirect (used on login/register). */
  skipUnauthorizedHandler?: boolean;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const {
    body,
    auth = true,
    skipUnauthorizedHandler = false,
    headers: customHeaders,
    ...rest
  } = options;

  const headers = new Headers(customHeaders);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  if (body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (auth) {
    const token = getStoredToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(
      "Unable to reach the Twiggy Genie server. Please check that the backend is running.",
      0,
      "NETWORK_ERROR"
    );
  }

  if (response.status === 401 && auth && !skipUnauthorizedHandler) {
    onUnauthorizedHandler?.();
  }

  const contentType = response.headers.get("content-type") ?? "";
  let parsedBody: unknown = null;
  if (contentType.includes("application/json")) {
    try {
      parsedBody = await response.json();
    } catch {
      parsedBody = null;
    }
  } else {
    try {
      const text = await response.text();
      parsedBody = text ? { detail: text } : null;
    } catch {
      parsedBody = null;
    }
  }

  if (!response.ok) {
    const fallback =
      response.status === 401
        ? "Your session has expired. Please sign in again."
        : response.status === 404
          ? "The requested resource could not be found."
          : `Request failed with status ${response.status}.`;
    const { message, code, details } = extractErrorDetail(parsedBody, fallback);
    throw new ApiError(message, response.status, code, details);
  }

  return parsedBody as T;
}

export const api = {
  auth: {
    register: (payload: RegisterRequest) =>
      apiRequest<AuthResponse>("/api/auth/register", {
        method: "POST",
        body: payload,
        auth: false,
        skipUnauthorizedHandler: true,
      }),
    login: (payload: LoginRequest) =>
      apiRequest<AuthResponse>("/api/auth/login", {
        method: "POST",
        body: payload,
        auth: false,
        skipUnauthorizedHandler: true,
      }),
  },

  profile: {
    get: () => apiRequest<ProfileResponse>("/api/profile"),
    update: (payload: ProfileUpdateRequest) =>
      apiRequest<ProfileResponse>("/api/profile", {
        method: "PATCH",
        body: payload,
      }),
  },

  conversations: {
    list: (page = 1, pageSize = 30) =>
      apiRequest<ConversationListResponse>(
        `/api/conversations?page=${encodeURIComponent(page)}&page_size=${encodeURIComponent(pageSize)}`
      ),
    create: (payload: ConversationCreateRequest = {}) =>
      apiRequest<ConversationSummary>("/api/conversations", {
        method: "POST",
        body: payload,
      }),
    get: (conversationId: string, page = 1, pageSize = 50) =>
      apiRequest<ConversationDetailResponse>(
        `/api/conversations/${encodeURIComponent(conversationId)}?page=${encodeURIComponent(page)}&page_size=${encodeURIComponent(pageSize)}`
      ),
  },

  cart: {
    get: (conversationId?: string | null) =>
      apiRequest<CartResponse>(
        conversationId
          ? `/api/cart?conversation_id=${encodeURIComponent(conversationId)}`
          : "/api/cart"
      ),
    addItem: (payload: CartAddItemRequest) =>
      apiRequest<CartResponse>("/api/cart/items", {
        method: "POST",
        body: payload,
      }),
    updateItem: (dishId: string, payload: CartUpdateItemRequest) =>
      apiRequest<CartResponse>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
        method: "PATCH",
        body: payload,
      }),
    removeItem: (dishId: string) =>
      apiRequest<CartResponse>(`/api/cart/items/${encodeURIComponent(dishId)}`, {
        method: "DELETE",
      }),
    clear: () =>
      apiRequest<CartResponse>("/api/cart", {
        method: "DELETE",
      }),
    approveBudget: (payload: CartBudgetApprovalRequest) =>
      apiRequest<CartResponse>("/api/cart/budget-approval", {
        method: "POST",
        body: payload,
      }),
  },

  checkout: {
    preview: (payload: CheckoutPreviewRequest) =>
      apiRequest<CheckoutPreviewResponse>("/api/checkout/preview", {
        method: "POST",
        body: payload,
      }),
    confirm: (payload: CheckoutConfirmRequest) =>
      apiRequest<CheckoutConfirmResponse>("/api/checkout/confirm", {
        method: "POST",
        body: payload,
      }),
    cancel: (conversationId: string) =>
      apiRequest<{ cancelled: boolean }>("/api/checkout/cancel", {
        method: "POST",
        body: { conversation_id: conversationId },
      }),
  },

  voice: {
    transcribe: async (
      audioBlob: Blob,
      conversationId?: string | null
    ): Promise<{
      transcript: string;
      detected_language: string;
      script: string;
      empty: boolean;
    }> => {
      const form = new FormData();
      const mime = (audioBlob.type || "audio/webm").split(";")[0].trim() || "audio/webm";
      const ext = mime.includes("wav")
        ? "wav"
        : mime.includes("ogg")
          ? "ogg"
          : mime.includes("mp4") || mime.includes("m4a")
            ? "m4a"
            : mime.includes("mpeg") || mime.includes("mp3")
              ? "mp3"
              : "webm";
      form.append("audio", audioBlob, `recording.${ext}`);
      if (conversationId) {
        form.append("conversation_id", conversationId);
      }
      const token = getStoredToken();
      const headers: Record<string, string> = {};
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }
      const res = await fetch(`${API_BASE_URL}/api/voice/transcribe`, {
        method: "POST",
        headers,
        body: form,
      });
      const text = await res.text();
      let payload: unknown = null;
      if (text) {
        try {
          payload = JSON.parse(text);
        } catch {
          payload = null;
        }
      }
      if (!res.ok) {
        const parsed = extractErrorDetail(payload, `Request failed (${res.status})`);
        if (res.status === 401) {
          onUnauthorizedHandler?.();
        }
        throw new ApiError(parsed.message, res.status, parsed.code, parsed.details);
      }
      return payload as {
        transcript: string;
        detected_language: string;
        script: string;
        empty: boolean;
      };
    },
    prepareSpeech: (text: string) =>
      apiRequest<{
        spoken_text: string;
        lang: string;
        detected_language: string;
        transliterated: boolean;
      }>("/api/voice/prepare-speech", {
        method: "POST",
        body: { text },
      }),
  },

  groups: {
    create: (restaurantId: string) =>
      apiRequest<GroupOrderDetail>("/api/groups", {
        method: "POST",
        body: { restaurant_id: restaurantId },
      }),
    list: () => apiRequest<{ items: GroupSummary[] }>("/api/groups"),
    get: (groupId: string) =>
      apiRequest<GroupOrderDetail>(`/api/groups/${encodeURIComponent(groupId)}`),
    join: (token: string) =>
      apiRequest<GroupOrderDetail>(`/api/groups/join/${encodeURIComponent(token)}`, {
        method: "POST",
      }),
    addItem: (groupId: string, dishId: string, quantity = 1) =>
      apiRequest<GroupOrderDetail>(`/api/groups/${encodeURIComponent(groupId)}/items`, {
        method: "POST",
        body: { dish_id: dishId, quantity },
      }),
    updateItem: (groupId: string, dishId: string, quantity: number) =>
      apiRequest<GroupOrderDetail>(
        `/api/groups/${encodeURIComponent(groupId)}/items/${encodeURIComponent(dishId)}`,
        {
          method: "PATCH",
          body: { quantity },
        }
      ),
    removeItem: (groupId: string, dishId: string) =>
      apiRequest<GroupOrderDetail>(
        `/api/groups/${encodeURIComponent(groupId)}/items/${encodeURIComponent(dishId)}`,
        {
          method: "DELETE",
        }
      ),
    close: (groupId: string) =>
      apiRequest<GroupOrderDetail>(`/api/groups/${encodeURIComponent(groupId)}/close`, {
        method: "POST",
      }),
    revokeInvite: (groupId: string) =>
      apiRequest<GroupOrderDetail>(
        `/api/groups/${encodeURIComponent(groupId)}/revoke-invite`,
        { method: "POST" }
      ),
    previewCheckout: (
      groupId: string,
      payload: { delivery_address?: string; delivery_city?: string; payment_method?: string }
    ) =>
      apiRequest<GroupCheckoutPreview>(
        `/api/groups/${encodeURIComponent(groupId)}/checkout/preview`,
        {
          method: "POST",
          body: payload,
        }
      ),
    confirmCheckout: (
      groupId: string,
      payload: { stage: string; payment_method?: string }
    ) =>
      apiRequest<GroupCheckoutConfirmResponse>(
        `/api/groups/${encodeURIComponent(groupId)}/checkout/confirm`,
        {
          method: "POST",
          body: payload,
        }
      ),
  },

  orders: {
    list: (page = 1, pageSize = 20, status?: string) => {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
      });
      if (status) params.set("status", status);
      return apiRequest<OrderListResponse>(`/api/orders?${params.toString()}`);
    },
    get: (orderId: string) =>
      apiRequest<OrderDetailResponse>(`/api/orders/${encodeURIComponent(orderId)}`),
    cancel: (orderId: string, reason?: string) =>
      apiRequest<OrderDetailResponse>(
        `/api/orders/${encodeURIComponent(orderId)}/cancel`,
        {
          method: "POST",
          body: reason ? { reason } : {},
        }
      ),
    getFeedback: (orderId: string) =>
      apiRequest<OrderFeedbackResponse>(
        `/api/orders/${encodeURIComponent(orderId)}/feedback`
      ),
    submitFeedback: (orderId: string, rating: number) =>
      apiRequest<OrderFeedbackResponse>(
        `/api/orders/${encodeURIComponent(orderId)}/feedback`,
        {
          method: "POST",
          body: { rating },
        }
      ),
    reorder: (orderId: string) =>
      apiRequest<ReorderResponse>(
        `/api/orders/${encodeURIComponent(orderId)}/reorder`,
        {
          method: "POST",
        }
      ),
  },
};

export function formatDecimalInput(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") {
    return "";
  }
  const num = Number(value);
  return Number.isFinite(num) ? String(num) : "";
}

export function formatCurrency(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") {
    return "No default limit";
  }
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return "No default limit";
  }
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: num % 1 === 0 ? 0 : 2,
  }).format(num);
}
