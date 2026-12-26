import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AppShell } from "../layouts/AppShell";
import { ChatComposer } from "../components/chat/ChatComposer";
import { ChatMessageItem } from "../components/chat/ChatMessageItem";
import { EmptyChatScreen } from "../components/chat/EmptyChatScreen";
import { CheckoutFlowCard, type CheckoutStep } from "../components/checkout/CheckoutFlowCard";
import { InlineBudgetApprovalCard } from "../components/checkout/InlineBudgetApprovalCard";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { Skeleton } from "../components/ui/Skeleton";
import { useAuth } from "../context/AuthContext";
import { useCart } from "../context/CartContext";
import { api, ApiError } from "../lib/apiClient";
import { generateClientRequestId, streamChatTurn } from "../lib/sseClient";
import type { ConversationSummary } from "../types/api";
import type { CartResponse } from "../types/cart";
import type { OrderDetailResponse } from "../types/order";
import type {
  CataloguePayload,
  ChatTurnMessage,
  MCPMenuOutput,
  MCPRestaurantItem,
  MCPRestaurantSearchOutput,
} from "../types/chat";

function mapPersistedMessages(
  raw: Array<{
    id: string;
    role: string;
    content: string;
    metadata?: Record<string, unknown> | null;
    created_at: string;
  }>
): ChatTurnMessage[] {
  return raw
    .filter((m) => m.role === "user" || m.role === "assistant")
    .map((m) => {
      const catList = Array.isArray(m.metadata?.catalogue_results)
        ? (m.metadata!.catalogue_results as CataloguePayload[])
        : [];
      let restaurants: MCPRestaurantItem[] | undefined;
      let menu: MCPMenuOutput | null | undefined;
      for (const entry of catList) {
        if (entry?.kind === "restaurants") {
          const items = (entry.data as MCPRestaurantSearchOutput)?.items;
          if (Array.isArray(items) && items.length > 0) {
            restaurants = items;
          }
        } else if (entry?.kind === "menu") {
          const mData = entry.data as MCPMenuOutput;
          if (mData?.restaurant && Array.isArray(mData?.items)) {
            menu = mData;
          }
        }
      }
      const rawTracked = m.metadata?.tracked_order;
      const trackedOrder =
        rawTracked &&
        typeof rawTracked === "object" &&
        typeof (rawTracked as Record<string, unknown>).order_id === "string"
          ? (rawTracked as OrderDetailResponse)
          : undefined;
      return {
        id: m.id,
        role: m.role === "user" ? "user" : "assistant",
        content: m.content,
        createdAt: m.created_at,
        restaurants,
        menu,
        trackedOrder,
      };
    });
}

export function WorkspacePage() {
  const { conversationId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();
  const { profile, token, logout } = useAuth();
  const {
    itemCount,
    applyAuthoritativeCart,
    refreshCart,
    setActiveConversationId,
    clearBudgetApprovedNotice,
    stageExternalBudgetApproval,
  } = useCart();

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);

  const [activeTitle, setActiveTitle] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatTurnMessage[]>([]);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [draft, setDraft] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const [checkoutStep, setCheckoutStep] = useState<CheckoutStep | null>(null);
  const [checkoutSessionKey, setCheckoutSessionKey] = useState(0);
  const [cartDrawerOpen, setCartDrawerOpen] = useState(false);

  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const checkoutSectionRef = useRef<HTMLDivElement | null>(null);
  const shouldAutoScrollRef = useRef(true);
  const abortControllerRef = useRef<AbortController | null>(null);
  const skipNextFetchIdRef = useRef<string | null>(null);

  const loadConversations = useCallback(async () => {
    setIsLoadingList(true);
    setListError(null);
    try {
      const response = await api.conversations.list(1, 40);
      setConversations(response.items);
    } catch (err: unknown) {
      setListError(
        err instanceof ApiError ? err.message : "Could not load conversations."
      );
    } finally {
      setIsLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  // Abort any active stream on unmount
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  // Load messages and synchronize cart when conversationId changes
  useEffect(() => {
    setActiveConversationId(conversationId ?? null);

    if (!conversationId) {
      setActiveTitle(null);
      setMessages([]);
      setDetailError(null);
      setStreamError(null);
      setIsLoadingDetail(false);
      return;
    }

    if (skipNextFetchIdRef.current === conversationId) {
      skipNextFetchIdRef.current = null;
      return;
    }

    abortControllerRef.current?.abort();
    setIsStreaming(false);
    setCheckoutOpen(false);
    setCheckoutStep(null);
    void refreshCart(conversationId);

    let cancelled = false;
    setIsLoadingDetail(true);
    setDetailError(null);
    setStreamError(null);

    api.conversations
      .get(conversationId, 1, 100)
      .then((detail) => {
        if (cancelled) return;
        setActiveTitle(detail.title);
        setMessages(mapPersistedMessages(detail.messages));
        shouldAutoScrollRef.current = true;
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setMessages([]);
        setDetailError(
          err instanceof ApiError ? err.message : "Could not load this conversation."
        );
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoadingDetail(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [conversationId, refreshCart, setActiveConversationId]);

  // Smart auto-scroll that respects users reading older messages
  const handleScroll = useCallback(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    shouldAutoScrollRef.current = distanceFromBottom < 120;
  }, []);

  useEffect(() => {
    if (!shouldAutoScrollRef.current) return;
    const el = scrollContainerRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, isStreaming]);

  useEffect(() => {
    if (!checkoutOpen) return;
    const target = checkoutSectionRef.current;
    if (target && typeof target.scrollIntoView === "function") {
      target.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    const el = scrollContainerRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [checkoutOpen, checkoutSessionKey]);

  const handleCreateConversation = async () => {
    setStreamError(null);
    setIsCreating(true);
    try {
      const created = await api.conversations.create({});
      setActiveConversationId(created.id);
      setConversations((prev) => [created, ...prev]);
      setActiveTitle(created.title);
      setMessages([]);
      skipNextFetchIdRef.current = created.id;
      navigate(`/conversations/${created.id}`);
    } catch (err: unknown) {
      setStreamError(
        err instanceof ApiError ? err.message : "Could not create a new conversation."
      );
    } finally {
      setIsCreating(false);
    }
  };

  const handleStopStreaming = () => {
    abortControllerRef.current?.abort();
    abortControllerRef.current = null;
    setIsStreaming(false);
    setMessages((prev) =>
      prev.map((m) => (m.isStreaming ? { ...m, isStreaming: false } : m))
    );
  };

  const sendMessage = useCallback(
    async (rawText: string) => {
      const text = rawText.trim();
      if (!text || isStreaming || !token) return;

      setStreamError(null);
      setDraft("");
      shouldAutoScrollRef.current = true;

      let targetConversationId = conversationId;
      if (!targetConversationId) {
        setIsCreating(true);
        try {
          const created = await api.conversations.create({
            title: text.slice(0, 64),
          });
          targetConversationId = created.id;
          setActiveConversationId(created.id);
          setConversations((prev) => [created, ...prev]);
          setActiveTitle(created.title);
          skipNextFetchIdRef.current = created.id;
          navigate(`/conversations/${created.id}`, { replace: true });
        } catch (err: unknown) {
          setStreamError(
            err instanceof ApiError
              ? err.message
              : "Could not start a new conversation."
          );
          setDraft(text);
          setIsCreating(false);
          return;
        } finally {
          setIsCreating(false);
        }
      }

      const clientRequestId = generateClientRequestId();
      const userMessageId = `user-${clientRequestId}`;
      const assistantMessageId = `assistant-${clientRequestId}`;
      const nowIso = new Date().toISOString();

      setMessages((prev) => [
        ...prev,
        {
          id: userMessageId,
          role: "user",
          content: text,
          createdAt: nowIso,
        },
        {
          id: assistantMessageId,
          role: "assistant",
          content: "",
          createdAt: nowIso,
          isStreaming: true,
          toolActivities: [],
          restaurants: [],
          menu: null,
        },
      ]);

      const controller = new AbortController();
      abortControllerRef.current = controller;
      setIsStreaming(true);

      const updateAssistant = (
        updater: (msg: ChatTurnMessage) => ChatTurnMessage
      ) => {
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantMessageId ? updater(m) : m))
        );
      };

      try {
        await streamChatTurn({
          conversationId: targetConversationId,
          message: text,
          clientRequestId,
          token,
          signal: controller.signal,
          onUnauthorized: () => {
            logout();
            navigate("/login", { replace: true });
          },
          onEvent: ({ event, data }) => {
            const payload = (data && typeof data === "object"
              ? data
              : {}) as Record<string, unknown>;

            if (event === "tool_started") {
              const toolName = String(payload.tool ?? "tool");
              updateAssistant((m) => ({
                ...m,
                toolActivities: [
                  ...(m.toolActivities ?? []),
                  {
                    id: `${toolName}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
                    tool: toolName,
                    status: "running",
                  },
                ],
              }));
              return;
            }

            if (event === "tool_completed") {
              const toolName = String(payload.tool ?? "tool");
              const ok = payload.ok !== false;
              const errorCode =
                typeof payload.error_code === "string"
                  ? payload.error_code
                  : undefined;
              updateAssistant((m) => {
                const list = [...(m.toolActivities ?? [])];
                for (let i = list.length - 1; i >= 0; i--) {
                  if (list[i].tool === toolName && list[i].status === "running") {
                    list[i] = {
                      ...list[i],
                      status: ok ? "completed" : "failed",
                      errorCode,
                    };
                    return { ...m, toolActivities: list };
                  }
                }
                return {
                  ...m,
                  toolActivities: [
                    ...list,
                    {
                      id: `${toolName}-${Date.now()}`,
                      tool: toolName,
                      status: ok ? "completed" : "failed",
                      errorCode,
                    },
                  ],
                };
              });
              return;
            }

            if (event === "catalogue_results") {
              const cat = payload as unknown as CataloguePayload;
              if (cat.kind === "restaurants") {
                const searchData = cat.data as MCPRestaurantSearchOutput;
                if (Array.isArray(searchData?.items)) {
                  updateAssistant((m) => ({
                    ...m,
                    restaurants: searchData.items,
                  }));
                }
              } else if (cat.kind === "menu") {
                const menuData = cat.data as MCPMenuOutput;
                if (menuData?.restaurant && Array.isArray(menuData?.items)) {
                  updateAssistant((m) => ({
                    ...m,
                    menu: menuData,
                  }));
                }
              }
              return;
            }

            if (event === "text_delta") {
              const delta = typeof payload.delta === "string" ? payload.delta : "";
              if (delta) {
                updateAssistant((m) => ({
                  ...m,
                  content: m.content + delta,
                }));
              }
              return;
            }

            if (event === "confirmation_required") {
              const preview =
                payload.preview && typeof payload.preview === "object"
                  ? (payload.preview as Record<string, unknown>)
                  : undefined;
              updateAssistant((m) => ({
                ...m,
                confirmation: {
                  stage: String(payload.stage ?? "initial"),
                  total: String(payload.total ?? "0"),
                  expires_at:
                    typeof payload.expires_at === "string"
                      ? payload.expires_at
                      : null,
                  requires_budget_approval: Boolean(
                    payload.requires_budget_approval
                  ),
                  requires_additional_confirmation: Boolean(
                    payload.requires_additional_confirmation
                  ),
                  restaurant_name:
                    typeof preview?.restaurant_name === "string"
                      ? preview.restaurant_name
                      : undefined,
                },
              }));
              return;
            }

            if (event === "order_tracking") {
              const tracked =
                payload.order && typeof payload.order === "object"
                  ? (payload.order as OrderDetailResponse)
                  : undefined;
              if (tracked?.order_id) {
                updateAssistant((m) => ({ ...m, trackedOrder: tracked }));
              }
              return;
            }

            if (event === "cart_updated") {
              const incomingCart = payload.cart as CartResponse | undefined;
              if (incomingCart && Array.isArray(incomingCart.items)) {
                applyAuthoritativeCart(incomingCart);
              } else {
                void refreshCart();
              }
              return;
            }

            if (event === "budget_approval_required") {
              const cartId = typeof payload.cart_id === "string" ? payload.cart_id : "";
              const cartVersion = Number(payload.cart_version);
              const budgetLimit = Number(payload.budget_limit);
              const projectedTotal = Number(payload.projected_total);
              const extraAmount = Number(payload.extra_amount);
              const dishId = typeof payload.dish_id === "string" ? payload.dish_id : "";
              const quantity = Number(payload.quantity) || 1;
              if (
                cartId &&
                dishId &&
                Number.isFinite(cartVersion) &&
                Number.isFinite(budgetLimit) &&
                Number.isFinite(projectedTotal) &&
                Number.isFinite(extraAmount)
              ) {
                stageExternalBudgetApproval({
                  cartId,
                  cartVersion,
                  budgetLimit,
                  originalProfileBudget:
                    payload.original_profile_budget !== null &&
                    payload.original_profile_budget !== undefined &&
                    Number.isFinite(Number(payload.original_profile_budget))
                      ? Number(payload.original_profile_budget)
                      : null,
                  projectedTotal,
                  extraAmount,
                  dishName:
                    typeof payload.dish_name === "string" ? payload.dish_name : undefined,
                  pendingAction: {
                    action: payload.action === "update_item" ? "update_item" : "add_item",
                    dish_id: dishId,
                    restaurant_id:
                      typeof payload.restaurant_id === "string"
                        ? payload.restaurant_id
                        : undefined,
                    quantity,
                  },
                });
              }
              return;
            }

            if (event === "order_placed") {
              const order =
                payload.order && typeof payload.order === "object"
                  ? (payload.order as Record<string, unknown>)
                  : payload;
              updateAssistant((m) => ({
                ...m,
                orderPlaced: {
                  order_id:
                    typeof order.order_id === "string"
                      ? order.order_id
                      : undefined,
                  status:
                    typeof order.status === "string" ? order.status : "PLACED",
                  total:
                    typeof order.total === "string" || typeof order.total === "number"
                      ? order.total
                      : undefined,
                  estimated_eta_minutes:
                    typeof order.estimated_eta_minutes === "number"
                      ? order.estimated_eta_minutes
                      : null,
                },
              }));
              void refreshCart(undefined, { force: true });
              return;
            }

            if (event === "error") {
              const errMsg =
                typeof payload.message === "string"
                  ? payload.message
                  : "Something went wrong while processing your request.";
              const errCode =
                typeof payload.error_code === "string"
                  ? payload.error_code
                  : undefined;
              updateAssistant((m) => ({
                ...m,
                error: { code: errCode, message: errMsg },
              }));
              return;
            }

            if (event === "done") {
              updateAssistant((m) => ({ ...m, isStreaming: false }));
            }
          },
        });

        // Refresh conversation list metadata in background after completed turn
        void api.conversations
          .list(1, 40)
          .then((res) => setConversations(res.items))
          .catch(() => {});
      } catch (err: unknown) {
        if (err instanceof DOMException && err.name === "AbortError") {
          updateAssistant((m) => ({ ...m, isStreaming: false }));
          return;
        }
        const messageText =
          err instanceof ApiError
            ? err.message
            : "The response could not be completed.";
        const errCode = err instanceof ApiError ? err.code : undefined;
        updateAssistant((m) => ({
          ...m,
          isStreaming: false,
          error: { code: errCode, message: messageText },
        }));
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
        }
        setIsStreaming(false);
        updateAssistant((m) => ({ ...m, isStreaming: false }));
      }
    },
    [applyAuthoritativeCart, conversationId, isStreaming, logout, navigate, refreshCart, stageExternalBudgetApproval, token]
  );

  const handleViewMenu = useCallback(
    (restaurant: MCPRestaurantItem) => {
      void sendMessage(`Show the menu for ${restaurant.name} (${restaurant.id}).`);
    },
    [sendMessage]
  );

  const handleReviewOrder = useCallback(async () => {
    setStreamError(null);
    shouldAutoScrollRef.current = true;
    if (!conversationId) {
      setIsCreating(true);
      try {
        const created = await api.conversations.create({ title: "Order checkout" });
        setActiveConversationId(created.id);
        setConversations((prev) => [created, ...prev]);
        setActiveTitle(created.title);
        skipNextFetchIdRef.current = created.id;
        navigate(`/conversations/${created.id}`);
        setCheckoutSessionKey((k) => k + 1);
        setCheckoutStep("review");
        setCheckoutOpen(true);
      } catch (err: unknown) {
        setStreamError(
          err instanceof ApiError ? err.message : "Could not start checkout."
        );
      } finally {
        setIsCreating(false);
      }
      return;
    }
    setCheckoutSessionKey((k) => k + 1);
    setCheckoutStep("review");
    setCheckoutOpen(true);
  }, [conversationId, navigate, setActiveConversationId]);

  const pageTitle = conversationId
    ? activeTitle?.trim() || "Conversation"
    : "Twiggy Genie";

  const showEmptyScreen =
    !isLoadingDetail && !detailError && messages.length === 0 && !checkoutOpen;

  return (
    <AppShell
      conversations={conversations}
      activeConversationId={conversationId}
      isLoadingConversations={isLoadingList}
      conversationsError={listError}
      onRetryConversations={() => void loadConversations()}
      onCreateConversation={() => void handleCreateConversation()}
      isCreatingConversation={isCreating}
      onReviewOrder={() => void handleReviewOrder()}
      activeCheckoutStep={checkoutOpen ? checkoutStep : null}
      isCartOpen={cartDrawerOpen}
      onCartOpenChange={setCartDrawerOpen}
      pageTitle={pageTitle}
    >
      <div className="h-full flex flex-col min-h-0 min-w-0">
        {/* Scrollable message area */}
        <div
          ref={scrollContainerRef}
          onScroll={handleScroll}
          className="flex-1 min-h-0 overflow-y-auto overflow-x-clip"
        >
          {streamError && (
            <div className="w-full max-w-[740px] mx-auto px-4 sm:px-6 pt-4">
              <Alert variant="error">{streamError}</Alert>
            </div>
          )}

          {isLoadingDetail && (
            <div
              className="w-full max-w-[740px] mx-auto px-4 sm:px-6 py-8 space-y-5"
              aria-label="Loading conversation"
            >
              <Skeleton className="h-12 w-2/3 ml-auto rounded-xl" />
              <Skeleton className="h-24 w-11/12 rounded-lg" />
              <Skeleton className="h-16 w-4/5 rounded-lg" />
            </div>
          )}

          {!isLoadingDetail && detailError && (
            <div className="w-full max-w-[600px] mx-auto px-4 sm:px-6 py-12 space-y-4">
              <Alert variant="error" title="Conversation unavailable">
                {detailError}
              </Alert>
              <Button variant="secondary" onClick={() => navigate("/")}>
                Start a new conversation
              </Button>
            </div>
          )}

          {showEmptyScreen && (
            <EmptyChatScreen
              profile={profile}
              draft={draft}
              onDraftChange={setDraft}
              onSend={(msg) => void sendMessage(msg)}
              isStreaming={isStreaming}
            />
          )}

          {!isLoadingDetail && !detailError && (messages.length > 0 || checkoutOpen) && (
            <div
              className="w-full max-w-[740px] mx-auto px-4 sm:px-6 py-6 sm:py-8 space-y-7"
              aria-label="Conversation messages"
            >
              {messages.map((msg) => (
                <ChatMessageItem
                  key={msg.id}
                  message={msg}
                  disableActions={isStreaming}
                  onViewMenu={handleViewMenu}
                />
              ))}

              <InlineBudgetApprovalCard />

              {checkoutOpen && conversationId && (
                <div ref={checkoutSectionRef} className="scroll-mt-4">
                  <CheckoutFlowCard
                    key={checkoutSessionKey}
                    conversationId={conversationId}
                    onStepChange={setCheckoutStep}
                    onClose={() => {
                      setCheckoutOpen(false);
                      setCheckoutStep(null);
                    }}
                    onOrderPlaced={(order) => {
                      clearBudgetApprovedNotice();
                      setCheckoutOpen(false);
                      setCheckoutStep(null);
                      setMessages((prev) => [
                        ...prev,
                        {
                          id: `placed-${order.order_id}`,
                          role: "assistant",
                          content: "Your order has been placed.",
                          createdAt: order.created_at,
                          orderPlaced: {
                            order_id: order.order_id,
                            status: order.status,
                            total: order.total,
                            estimated_eta_minutes: order.estimated_eta_minutes,
                          },
                        },
                      ]);
                    }}
                  />
                </div>
              )}
            </div>
          )}
        </div>

        {/* Sticky composer when conversation has messages */}
        {!showEmptyScreen && !detailError && (
          <div className="shrink-0 border-t border-border bg-canvas/95 backdrop-blur-xs px-3.5 sm:px-6 py-3">
            <div className="w-full max-w-[740px] mx-auto">
              <ChatComposer
                value={draft}
                onChange={setDraft}
                onSubmit={(msg) => void sendMessage(msg)}
                onStop={handleStopStreaming}
                isStreaming={isStreaming}
                conversationId={conversationId ?? null}
                onOpenCart={() => setCartDrawerOpen(true)}
                cartItemCount={itemCount}
              />
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
