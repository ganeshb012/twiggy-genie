import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  MapPin,
  MessageSquare,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  Wallet,
} from "lucide-react";
import { AppShell } from "../layouts/AppShell";
import { Alert } from "../components/ui/Alert";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, formatCurrency } from "../lib/apiClient";
import {
  SUPPORTED_ALLERGENS,
  SUPPORTED_DIETS,
  type ConversationDetailResponse,
  type ConversationSummary,
} from "../types/api";

function getDietLabel(value: string | undefined): string {
  return SUPPORTED_DIETS.find((d) => d.value === value)?.label ?? value ?? "—";
}

function getAllergenLabel(value: string): string {
  return SUPPORTED_ALLERGENS.find((a) => a.value === value)?.label ?? value;
}

export function WorkspacePage() {
  const { conversationId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();
  const { profile } = useAuth();

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const [activeDetail, setActiveDetail] = useState<ConversationDetailResponse | null>(null);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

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

  useEffect(() => {
    if (!conversationId) {
      setActiveDetail(null);
      setDetailError(null);
      setIsLoadingDetail(false);
      return;
    }

    let cancelled = false;
    setIsLoadingDetail(true);
    setDetailError(null);

    api.conversations
      .get(conversationId, 1, 100)
      .then((detail) => {
        if (!cancelled) {
          setActiveDetail(detail);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setActiveDetail(null);
          setDetailError(
            err instanceof ApiError ? err.message : "Could not load this conversation."
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoadingDetail(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  const handleCreateConversation = async () => {
    setCreateError(null);
    setIsCreating(true);
    try {
      const created = await api.conversations.create({});
      setConversations((prev) => [created, ...prev]);
      navigate(`/conversations/${created.id}`);
    } catch (err: unknown) {
      setCreateError(
        err instanceof ApiError ? err.message : "Could not create a new conversation."
      );
    } finally {
      setIsCreating(false);
    }
  };

  const pageTitle = conversationId
    ? activeDetail?.title?.trim() || "Conversation"
    : "Workspace";

  return (
    <AppShell
      conversations={conversations}
      activeConversationId={conversationId}
      isLoadingConversations={isLoadingList}
      conversationsError={listError}
      onRetryConversations={() => void loadConversations()}
      onCreateConversation={() => void handleCreateConversation()}
      isCreatingConversation={isCreating}
      pageTitle={pageTitle}
    >
      <div className="w-full max-w-[780px] mx-auto px-3.5 sm:px-8 py-6 sm:py-10 space-y-6 min-w-0">
        {createError && <Alert variant="error">{createError}</Alert>}

        {!conversationId && (
          <div className="space-y-8 min-w-0">
            <div className="space-y-2.5">
              <p className="text-[12.5px] font-medium text-forest uppercase tracking-[0.06em]">
                Welcome back{profile?.name ? `, ${profile.name.split(" ")[0]}` : ""}
              </p>
              <h2 className="font-serif text-[26px] sm:text-[34px] leading-[1.2] tracking-[-0.02em] text-ink font-normal">
                Your ordering workspace is ready.
              </h2>
              <p className="text-[14.5px] text-ink-secondary leading-6 max-w-[560px]">
                Conversations, dietary safeguards, and delivery preferences are synced
                with your account. Start a conversation thread or review your saved
                preferences before ordering.
              </p>
            </div>

            <div className="flex flex-col sm:flex-row sm:flex-wrap items-stretch sm:items-center gap-3">
              <Button
                variant="primary"
                size="md"
                isLoading={isCreating}
                className="w-full sm:w-auto"
                onClick={() => void handleCreateConversation()}
              >
                {!isCreating && <Plus className="h-4 w-4" aria-hidden="true" />}
                Start new conversation
              </Button>
              <Link
                to="/profile"
                className="inline-flex items-center justify-center gap-2 h-10 px-4 w-full sm:w-auto text-[14px] font-medium rounded-md border border-border bg-surface text-ink hover:bg-ivory hover:border-border-strong"
              >
                <SlidersHorizontal className="h-4 w-4 text-ink-secondary" aria-hidden="true" />
                Edit preferences
              </Link>
            </div>

            {/* Active profile summary cards */}
            <section aria-label="Active account preferences" className="pt-2">
              <h3 className="text-[12px] font-medium uppercase tracking-[0.06em] text-ink-tertiary mb-3">
                Active safeguards
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
                <div className="p-4 rounded-lg bg-surface border border-border space-y-1.5">
                  <div className="flex items-center gap-2 text-ink-secondary text-[12.5px]">
                    <MapPin className="h-3.5 w-3.5 text-forest" strokeWidth={1.7} aria-hidden="true" />
                    Delivery city
                  </div>
                  <p className="text-[15px] font-medium text-ink">
                    {profile?.city ?? "—"}
                  </p>
                  <p className="text-[12px] text-ink-tertiary truncate">
                    {profile?.address || "No street address saved"}
                  </p>
                </div>

                <div className="p-4 rounded-lg bg-surface border border-border space-y-1.5">
                  <div className="flex items-center gap-2 text-ink-secondary text-[12.5px]">
                    <ShieldCheck className="h-3.5 w-3.5 text-forest" strokeWidth={1.7} aria-hidden="true" />
                    Diet &amp; exclusions
                  </div>
                  <p className="text-[15px] font-medium text-ink">
                    {getDietLabel(profile?.diet)}
                  </p>
                  <p className="text-[12px] text-ink-tertiary truncate">
                    {profile?.allergens && profile.allergens.length > 0
                      ? `Excludes: ${profile.allergens.map(getAllergenLabel).join(", ")}`
                      : "No allergens excluded"}
                  </p>
                </div>

                <div className="p-4 rounded-lg bg-surface border border-border space-y-1.5">
                  <div className="flex items-center gap-2 text-ink-secondary text-[12.5px]">
                    <Wallet className="h-3.5 w-3.5 text-forest" strokeWidth={1.7} aria-hidden="true" />
                    Default budget
                  </div>
                  <p className="text-[15px] font-medium text-ink tabular-nums">
                    {formatCurrency(profile?.default_budget)}
                  </p>
                  <p className="text-[12px] text-ink-tertiary">
                    Separate approval above limit
                  </p>
                </div>
              </div>
            </section>

            <Alert variant="info" title="Foundation phase (5A)">
              Real-time streaming chat and tool execution arrive in Phase 5B. Live cart
              sync, order preview, confirmation, and tracking arrive in Phase 5C.
            </Alert>
          </div>
        )}

        {conversationId && isLoadingDetail && (
          <div className="space-y-4 py-4" aria-label="Loading conversation messages">
            <Skeleton className="h-6 w-56" />
            <Skeleton className="h-20 w-full rounded-lg" />
            <Skeleton className="h-24 w-11/12 rounded-lg" />
          </div>
        )}

        {conversationId && !isLoadingDetail && detailError && (
          <div className="space-y-4">
            <Alert variant="error" title="Conversation unavailable">
              {detailError}
            </Alert>
            <Button variant="secondary" onClick={() => navigate("/")}>
              Back to workspace
            </Button>
          </div>
        )}

        {conversationId && !isLoadingDetail && !detailError && activeDetail && (
          <div className="space-y-6">
            <div className="border-b border-border pb-4 flex flex-wrap items-baseline justify-between gap-2">
              <div className="space-y-0.5 min-w-0">
                <h2 className="text-[20px] font-medium text-ink tracking-[-0.015em] truncate">
                  {activeDetail.title?.trim() || "Untitled conversation"}
                </h2>
                <p className="text-[12.5px] text-ink-tertiary tabular-nums">
                  {activeDetail.total_messages}{" "}
                  {activeDetail.total_messages === 1 ? "message" : "messages"} · Created{" "}
                  {new Date(activeDetail.created_at).toLocaleDateString([], {
                    month: "short",
                    day: "numeric",
                    year: "numeric",
                  })}
                </p>
              </div>
            </div>

            {activeDetail.messages.length === 0 ? (
              <div className="rounded-lg bg-surface border border-border">
                <EmptyState
                  icon={MessageSquare}
                  title="Conversation created"
                  description="This thread is saved to your account. Interactive streaming chat will be connected here in Phase 5B."
                />
              </div>
            ) : (
              <div className="space-y-4" aria-label="Conversation history">
                {activeDetail.messages.map((msg) => {
                  const isUser = msg.role === "user";
                  return (
                    <article
                      key={msg.id}
                      className={`flex ${isUser ? "justify-end" : "justify-start"}`}
                    >
                      <div
                        className={`max-w-[85%] rounded-lg px-4 py-3 text-[14px] leading-6 border whitespace-pre-wrap break-words ${
                          isUser
                            ? "bg-forest-soft border-forest/20 text-ink"
                            : "bg-surface border-border text-ink"
                        }`}
                      >
                        <p className="text-[11.5px] font-medium text-ink-tertiary mb-1 uppercase tracking-[0.04em]">
                          {isUser ? "You" : msg.role === "assistant" ? "Twiggy Genie" : msg.role}
                        </p>
                        <div>{msg.content}</div>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}

            <div className="rounded-lg bg-ivory border border-border px-4 py-3 text-[13px] text-ink-secondary">
              Interactive message composer and live SSE tool execution are scheduled for
              Phase 5B. This view currently displays persisted conversation history from
              the backend.
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
