import { useState, type ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  LogOut,
  Menu,
  MessageSquare,
  Plus,
  Receipt,
  ShoppingBag,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { BrandMark } from "../components/ui/BrandMark";
import { Button } from "../components/ui/Button";
import { Skeleton } from "../components/ui/Skeleton";
import { CartPanel, type ActiveCheckoutStep } from "../components/cart/CartPanel";
import { useAuth } from "../context/AuthContext";
import { useCart } from "../context/CartContext";
import type { ConversationSummary } from "../types/api";

interface AppShellProps {
  conversations: ConversationSummary[];
  activeConversationId?: string;
  isLoadingConversations: boolean;
  conversationsError: string | null;
  onRetryConversations: () => void;
  onCreateConversation: () => void;
  isCreatingConversation: boolean;
  pageTitle?: string;
  onReviewOrder?: () => void;
  activeCheckoutStep?: ActiveCheckoutStep;
  isCartOpen?: boolean;
  onCartOpenChange?: (open: boolean) => void;
  children: ReactNode;
}

function formatShortDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  const isSameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();
  if (isSameDay) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

export function AppShell({
  conversations,
  activeConversationId,
  isLoadingConversations,
  conversationsError,
  onRetryConversations,
  onCreateConversation,
  isCreatingConversation,
  pageTitle = "Workspace",
  onReviewOrder,
  activeCheckoutStep = null,
  isCartOpen,
  onCartOpenChange,
  children,
}: AppShellProps) {
  const { profile, logout } = useAuth();
  const { itemCount } = useCart();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [internalCartOpen, setInternalCartOpen] = useState(false);
  const cartOpen = isCartOpen !== undefined ? isCartOpen : internalCartOpen;
  const setCartOpen = (open: boolean) => {
    if (onCartOpenChange) {
      onCartOpenChange(open);
    } else {
      setInternalCartOpen(open);
    }
  };

  const handleSignOut = () => {
    navigate("/login", { replace: true, state: null });
    logout();
  };

  const sidebarContent = (
    <div className="flex flex-col h-full bg-ivory border-r border-border">
      {/* Brand header */}
      <div className="h-14 px-4 flex items-center justify-between border-b border-border shrink-0">
        <NavLink
          to="/"
          onClick={() => setSidebarOpen(false)}
          className="focus-visible:rounded-sm"
        >
          <BrandMark />
        </NavLink>
        <button
          type="button"
          onClick={() => setSidebarOpen(false)}
          className="lg:hidden p-1.5 rounded-md text-ink-secondary hover:bg-ivory-hover hover:text-ink cursor-pointer"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Primary action */}
      <div className="p-3 shrink-0">
        <Button
          fullWidth
          variant="primary"
          size="md"
          isLoading={isCreatingConversation}
          onClick={() => {
            onCreateConversation();
            setSidebarOpen(false);
          }}
        >
          {!isCreatingConversation && <Plus className="h-4 w-4" aria-hidden="true" />}
          New conversation
        </Button>
      </div>

      {/* Conversations list */}
      <div className="flex-1 overflow-y-auto px-2.5 pb-3">
        <div className="px-2 py-1.5 flex items-center justify-between">
          <span className="text-[11.5px] font-medium uppercase tracking-[0.06em] text-ink-tertiary">
            Conversations
          </span>
          {!isLoadingConversations && conversations.length > 0 && (
            <span className="text-[11.5px] text-ink-tertiary tabular-nums">
              {conversations.length}
            </span>
          )}
        </div>

        {isLoadingConversations && (
          <div className="space-y-2 px-2 py-2" aria-label="Loading conversations">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-11/12" />
            <Skeleton className="h-9 w-4/5" />
          </div>
        )}

        {!isLoadingConversations && conversationsError && (
          <div className="mx-1.5 mt-1 p-3 rounded-md bg-surface border border-danger-border text-[12.5px] text-danger space-y-2">
            <p className="leading-4">{conversationsError}</p>
            <Button variant="secondary" size="sm" onClick={onRetryConversations}>
              Retry
            </Button>
          </div>
        )}

        {!isLoadingConversations && !conversationsError && conversations.length === 0 && (
          <div className="px-2.5 py-5 text-[12.5px] text-ink-tertiary leading-5">
            No conversations yet. Create one to start a saved ordering thread.
          </div>
        )}

        {!isLoadingConversations && !conversationsError && conversations.length > 0 && (
          <nav aria-label="Saved conversations" className="space-y-0.5 mt-0.5">
            {conversations.map((conv) => {
              const isActive = conv.id === activeConversationId;
              const title = conv.title?.trim() || "Untitled conversation";
              return (
                <NavLink
                  key={conv.id}
                  to={`/conversations/${conv.id}`}
                  onClick={() => setSidebarOpen(false)}
                  className={`group flex items-start gap-2.5 px-2.5 py-2 rounded-md text-[13.5px] leading-5 ${
                    isActive
                      ? "bg-surface text-ink border border-border shadow-subtle"
                      : "text-ink-secondary border border-transparent hover:bg-ivory-hover hover:text-ink"
                  }`}
                >
                  <MessageSquare
                    className={`h-4 w-4 shrink-0 mt-0.5 ${
                      isActive ? "text-forest" : "text-ink-tertiary"
                    }`}
                    strokeWidth={1.6}
                    aria-hidden="true"
                  />
                  <div className="min-w-0 flex-1">
                    <p className={`truncate ${isActive ? "font-medium" : "font-normal"}`}>
                      {title}
                    </p>
                    <p className="text-[11.5px] text-ink-tertiary flex items-center justify-between gap-2 mt-0.5">
                      <span className="tabular-nums">
                        {conv.message_count}{" "}
                        {conv.message_count === 1 ? "message" : "messages"}
                      </span>
                      <span>{formatShortDate(conv.updated_at)}</span>
                    </p>
                  </div>
                </NavLink>
              );
            })}
          </nav>
        )}
      </div>

      {/* Bottom account & navigation */}
      <div className="border-t border-border p-2.5 space-y-1 shrink-0 bg-ivory">
        <NavLink
          to="/orders"
          onClick={() => setSidebarOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-2.5 px-2.5 py-2 rounded-md text-[13.5px] font-medium ${
              isActive
                ? "bg-surface text-ink border border-border shadow-subtle"
                : "text-ink-secondary border border-transparent hover:bg-ivory-hover hover:text-ink"
            }`
          }
        >
          <Receipt className="h-4 w-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
          Orders
        </NavLink>

        <NavLink
          to="/profile"
          onClick={() => setSidebarOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-2.5 px-2.5 py-2 rounded-md text-[13.5px] font-medium ${
              isActive
                ? "bg-surface text-ink border border-border shadow-subtle"
                : "text-ink-secondary border border-transparent hover:bg-ivory-hover hover:text-ink"
            }`
          }
        >
          <SlidersHorizontal className="h-4 w-4 shrink-0" strokeWidth={1.6} aria-hidden="true" />
          Profile &amp; preferences
        </NavLink>

        <div className="flex items-center justify-between gap-2 px-2.5 py-2 rounded-md">
          <div className="min-w-0">
            <p className="text-[13px] font-medium text-ink truncate">
              {profile?.name ?? "Account"}
            </p>
            <p className="text-[11.5px] text-ink-tertiary truncate">
              {profile?.city} · {profile?.email}
            </p>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            title="Sign out"
            aria-label="Sign out"
            className="p-1.5 rounded-md text-ink-secondary hover:bg-ivory-hover hover:text-ink shrink-0 cursor-pointer"
          >
            <LogOut className="h-4 w-4" strokeWidth={1.6} aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="h-dvh w-full overflow-hidden flex bg-canvas">
      {/* Desktop Left Sidebar */}
      <aside className="hidden lg:block w-[272px] shrink-0 h-full">
        {sidebarContent}
      </aside>

      {/* Mobile / Tablet Left Sidebar Drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div
            className="fixed inset-0 bg-ink/25"
            aria-hidden="true"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="relative z-50 w-[280px] max-w-[85vw] h-full shadow-drawer">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Center Column */}
      <div className="flex-1 min-w-0 flex flex-col h-full overflow-x-clip">
        {/* Top bar — permanently visible on mobile/tablet while only chat scrolls */}
        <header className="sticky top-0 z-30 lg:static h-14 px-3.5 sm:px-6 border-b border-border bg-canvas flex items-center justify-between gap-2 sm:gap-3 shrink-0 min-w-0">
          <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden p-1.5 -ml-1 rounded-md text-ink-secondary hover:bg-ivory hover:text-ink cursor-pointer shrink-0"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" strokeWidth={1.6} />
            </button>
            <h1 className="text-[13.5px] sm:text-[14.5px] font-medium text-ink truncate">
              {pageTitle}
            </h1>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <span className="hidden sm:inline-flex items-center px-2.5 py-1 rounded-md bg-ivory border border-border text-[12px] text-ink-secondary">
              {profile?.city}
            </span>
            <button
              type="button"
              onClick={() => setCartOpen(true)}
              className="xl:hidden inline-flex items-center gap-1.5 h-8 px-2.5 rounded-md border border-border bg-surface text-[12.5px] font-medium text-ink-secondary hover:bg-ivory hover:text-ink cursor-pointer"
              aria-label={`Open order summary${itemCount > 0 ? `, ${itemCount} items` : ""}`}
            >
              <ShoppingBag className="h-3.5 w-3.5" strokeWidth={1.6} />
              <span className="hidden sm:inline">Cart</span>
              {itemCount > 0 && (
                <span className="inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded bg-forest-soft text-forest text-[11px] font-medium tabular-nums">
                  {itemCount}
                </span>
              )}
            </button>
          </div>
        </header>

        {/* Scrollable central content */}
        <main className="flex-1 min-h-0 min-w-0 overflow-y-auto overflow-x-clip">{children}</main>
      </div>

      {/* Desktop Right Cart Panel */}
      <aside className="hidden xl:block w-[312px] shrink-0 h-full">
        <CartPanel
          onReviewOrder={onReviewOrder}
          activeCheckoutStep={activeCheckoutStep}
        />
      </aside>

      {/* Tablet / Mobile Right Cart Drawer */}
      {cartOpen && (
        <div className="fixed inset-0 z-40 xl:hidden flex justify-end">
          <div
            className="fixed inset-0 bg-ink/25"
            aria-hidden="true"
            onClick={() => setCartOpen(false)}
          />
          <aside className="relative z-50 w-[312px] max-w-[90vw] h-full shadow-drawer">
            <CartPanel
              onCloseMobile={() => setCartOpen(false)}
              onReviewOrder={onReviewOrder}
              activeCheckoutStep={activeCheckoutStep}
            />
          </aside>
        </div>
      )}
    </div>
  );
}
