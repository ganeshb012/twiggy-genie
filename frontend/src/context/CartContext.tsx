import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../lib/apiClient";
import { useAuth } from "./AuthContext";
import type {
  CartAddItemRequest,
  CartItemResponse,
  CartResponse,
  PendingBudgetCartAction,
} from "../types/cart";

export interface CartActionError {
  dishId?: string;
  code?: string;
  message: string;
}

export interface StagedBudgetApproval {
  cartId: string;
  cartVersion: number;
  budgetLimit: number;
  originalProfileBudget: number | null;
  projectedTotal: number;
  extraAmount: number;
  dishName?: string;
  pendingAction: PendingBudgetCartAction;
}

interface ApplyCartOptions {
  /** Force replace even when incoming cart is empty (e.g. after clear or order_placed). */
  force?: boolean;
}

interface CartContextValue {
  cart: CartResponse | null;
  itemCount: number;
  isLoading: boolean;
  isClearing: boolean;
  isApprovingBudget: boolean;
  error: CartActionError | null;
  pendingBudgetApproval: StagedBudgetApproval | null;
  budgetApprovedNotice: string | null;
  clearError: () => void;
  clearBudgetApprovedNotice: () => void;
  dismissBudgetApproval: () => void;
  stageExternalBudgetApproval: (staged: StagedBudgetApproval) => void;
  approveBudgetIncrease: () => Promise<boolean>;
  isDishPending: (dishId: string) => boolean;
  getItemQuantity: (dishId: string) => number;
  getItem: (dishId: string) => CartItemResponse | undefined;
  refreshCart: (
    conversationIdOverride?: string | null,
    options?: { force?: boolean }
  ) => Promise<void>;
  setActiveConversationId: (conversationId: string | null) => void;
  applyAuthoritativeCart: (incoming: CartResponse, options?: ApplyCartOptions) => boolean;
  addItem: (payload: CartAddItemRequest, dishName?: string) => Promise<boolean>;
  updateItemQuantity: (dishId: string, quantity: number, dishName?: string) => Promise<boolean>;
  removeItem: (dishId: string) => Promise<boolean>;
  clearCart: () => Promise<boolean>;
}

const CartContext = createContext<CartContextValue | null>(null);

/**
 * Determine whether an incoming cart payload is at least as fresh as the current one.
 * Prevents stale SSE events or slower GET responses from overwriting newer state.
 */
export function shouldApplyCartUpdate(
  current: CartResponse | null,
  incoming: CartResponse,
  force = false
): boolean {
  if (force || !current) return true;

  if (!incoming.cart_id) {
    return !current.cart_id || incoming.cart_version >= current.cart_version;
  }

  if (current.cart_id && current.cart_id === incoming.cart_id) {
    return incoming.cart_version >= current.cart_version;
  }

  return true;
}

function roundMoney(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

function stageFromExplicitBudgetError(
  err: ApiError,
  currentCart: CartResponse | null,
  pendingAction: PendingBudgetCartAction,
  dishName?: string
): StagedBudgetApproval | null {
  if (err.code !== "EXPLICIT_BUDGET_EXCEEDED" || !currentCart?.cart_id) {
    return null;
  }
  const projectedRaw = Number(err.details?.projected_total);
  const limitRaw = Number(err.details?.explicit_max_budget);
  if (!Number.isFinite(projectedRaw) || !Number.isFinite(limitRaw)) {
    return null;
  }
  const extraAmount = roundMoney(Math.max(0, projectedRaw - limitRaw));
  if (extraAmount <= 0) return null;
  const origRaw = Number(currentCart.budget.default_profile_budget);
  return {
    cartId: currentCart.cart_id,
    cartVersion: currentCart.cart_version,
    budgetLimit: roundMoney(limitRaw),
    originalProfileBudget:
      currentCart.budget.default_profile_budget !== null && Number.isFinite(origRaw)
        ? roundMoney(origRaw)
        : null,
    projectedTotal: roundMoney(projectedRaw),
    extraAmount,
    dishName:
      dishName ||
      currentCart.items.find((i) => i.dish_id === pendingAction.dish_id)?.dish_name,
    pendingAction,
  };
}

export function CartProvider({ children }: { children: ReactNode }) {
  const { isAuthenticated, token } = useAuth();
  const [cart, setCart] = useState<CartResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isClearing, setIsClearing] = useState(false);
  const [isApprovingBudget, setIsApprovingBudget] = useState(false);
  const [pendingDishIds, setPendingDishIds] = useState<Set<string>>(() => new Set());
  const [error, setError] = useState<CartActionError | null>(null);
  const [pendingBudgetApproval, setPendingBudgetApproval] =
    useState<StagedBudgetApproval | null>(null);
  const [budgetApprovedNotice, setBudgetApprovedNotice] = useState<string | null>(null);

  const cartRef = useRef<CartResponse | null>(null);
  const activeConversationIdRef = useRef<string | null>(null);
  const pendingRef = useRef<Set<string>>(new Set());
  const clearingRef = useRef(false);
  const approvingRef = useRef(false);
  /** Monotonic counter incremented on every mutation or authoritative SSE update so stale GETs never overwrite newer state. */
  const mutationEpochRef = useRef(0);

  const setActiveConversationId = useCallback((convId: string | null) => {
    if (convId !== activeConversationIdRef.current) {
      activeConversationIdRef.current = convId;
      setPendingBudgetApproval(null);
      setBudgetApprovedNotice(null);
    }
  }, []);

  useEffect(() => {
    cartRef.current = cart;
  }, [cart]);

  const setDishPending = useCallback((dishId: string, active: boolean) => {
    if (active) {
      pendingRef.current.add(dishId);
    } else {
      pendingRef.current.delete(dishId);
    }
    setPendingDishIds(new Set(pendingRef.current));
  }, []);

  const applyAuthoritativeCart = useCallback(
    (incoming: CartResponse, options: ApplyCartOptions = {}): boolean => {
      if (!incoming || !Array.isArray(incoming.items)) return false;
      if (!shouldApplyCartUpdate(cartRef.current, incoming, Boolean(options.force))) {
        return false;
      }
      mutationEpochRef.current += 1;
      cartRef.current = incoming;
      setCart(incoming);
      if (!incoming.cart_id || incoming.items.length === 0) {
        if (options?.force) {
          setPendingBudgetApproval(null);
        }
        setBudgetApprovedNotice(null);
      } else {
        setPendingBudgetApproval((prev) => {
          if (!prev) return null;
          if (
            prev.cartId === incoming.cart_id &&
            incoming.cart_version !== prev.cartVersion
          ) {
            return null;
          }
          return prev;
        });
      }
      return true;
    },
    []
  );

  const refreshCart = useCallback(
    async (
      conversationIdOverride?: string | null,
      options?: { force?: boolean }
    ) => {
      if (!isAuthenticated || !token) {
        mutationEpochRef.current += 1;
        cartRef.current = null;
        setCart(null);
        setPendingBudgetApproval(null);
        setBudgetApprovedNotice(null);
        setIsLoading(false);
        return;
      }

      const convId =
        conversationIdOverride !== undefined
          ? conversationIdOverride
          : activeConversationIdRef.current;

      const forceSync = Boolean(options?.force);
      if (forceSync) {
        // Invalidate any slower in-flight GET/SSE responses started before order placement.
        mutationEpochRef.current += 1;
      }
      const startEpoch = mutationEpochRef.current;
      setIsLoading(true);
      try {
        const latest = await api.cart.get(convId);
        if (mutationEpochRef.current !== startEpoch) {
          return;
        }
        applyAuthoritativeCart(latest, { force: forceSync || !cartRef.current });
        setError((prev) => (prev?.code === "LOAD_ERROR" ? null : prev));
      } catch (err: unknown) {
        if (mutationEpochRef.current !== startEpoch) {
          return;
        }
        const message =
          err instanceof ApiError ? err.message : "Could not load your cart.";
        setError({ code: "LOAD_ERROR", message });
      } finally {
        setIsLoading(false);
      }
    },
    [applyAuthoritativeCart, isAuthenticated, token]
  );

  useEffect(() => {
    if (!isAuthenticated || !token) {
      mutationEpochRef.current += 1;
      activeConversationIdRef.current = null;
      pendingRef.current.clear();
      clearingRef.current = false;
      approvingRef.current = false;
      cartRef.current = null;
      setCart(null);
      setIsLoading(false);
      setIsClearing(false);
      setIsApprovingBudget(false);
      setPendingDishIds(new Set());
      setError(null);
      setPendingBudgetApproval(null);
      setBudgetApprovedNotice(null);
      pendingRef.current.clear();
      setPendingDishIds(new Set());
      return;
    }
    void refreshCart();
  }, [isAuthenticated, token, refreshCart]);

  const addItem = useCallback(
    async (payload: CartAddItemRequest, dishName?: string): Promise<boolean> => {
      const dishId = payload.dish_id;
      if (!dishId || pendingRef.current.has(dishId) || clearingRef.current || approvingRef.current) {
        return false;
      }

      setError(null);
      setBudgetApprovedNotice(null);
      setDishPending(dishId, true);
      try {
        const convId = payload.conversation_id ?? activeConversationIdRef.current;
        const updated = await api.cart.addItem(
          convId ? { ...payload, conversation_id: convId } : payload
        );
        setPendingBudgetApproval(null);
        applyAuthoritativeCart(updated, { force: true });
        return true;
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          const staged = stageFromExplicitBudgetError(
            err,
            cartRef.current,
            {
              action: "add_item",
              dish_id: payload.dish_id,
              restaurant_id: payload.restaurant_id ?? null,
              quantity: payload.quantity ?? 1,
            },
            dishName
          );
          if (staged) {
            setPendingBudgetApproval(staged);
            return false;
          }
          setError({ dishId, code: err.code, message: err.message });
        } else {
          setError({ dishId, message: "Could not add this dish to your cart." });
        }
        return false;
      } finally {
        setDishPending(dishId, false);
      }
    },
    [applyAuthoritativeCart, setDishPending]
  );

  const updateItemQuantity = useCallback(
    async (dishId: string, quantity: number, dishName?: string): Promise<boolean> => {
      if (!dishId || pendingRef.current.has(dishId) || clearingRef.current || approvingRef.current) {
        return false;
      }
      if (quantity < 1) {
        return false;
      }

      setError(null);
      setBudgetApprovedNotice(null);
      setDishPending(dishId, true);
      try {
        const convId = activeConversationIdRef.current;
        const updated = await api.cart.updateItem(
          dishId,
          convId ? { quantity, conversation_id: convId } : { quantity }
        );
        setPendingBudgetApproval(null);
        applyAuthoritativeCart(updated, { force: true });
        return true;
      } catch (err: unknown) {
        if (err instanceof ApiError) {
          const staged = stageFromExplicitBudgetError(
            err,
            cartRef.current,
            {
              action: "update_item",
              dish_id: dishId,
              quantity,
            },
            dishName
          );
          if (staged) {
            setPendingBudgetApproval(staged);
            return false;
          }
          setError({ dishId, code: err.code, message: err.message });
        } else {
          setError({ dishId, message: "Could not update item quantity." });
        }
        return false;
      } finally {
        setDishPending(dishId, false);
      }
    },
    [applyAuthoritativeCart, setDishPending]
  );

  const removeItem = useCallback(
    async (dishId: string): Promise<boolean> => {
      if (!dishId || pendingRef.current.has(dishId) || clearingRef.current || approvingRef.current) {
        return false;
      }

      setError(null);
      setPendingBudgetApproval(null);
      setBudgetApprovedNotice(null);
      setDishPending(dishId, true);
      try {
        const updated = await api.cart.removeItem(dishId);
        applyAuthoritativeCart(updated, { force: true });
        return true;
      } catch (err: unknown) {
        const message =
          err instanceof ApiError ? err.message : "Could not remove this item.";
        const code = err instanceof ApiError ? err.code : undefined;
        setError({ dishId, code, message });
        return false;
      } finally {
        setDishPending(dishId, false);
      }
    },
    [applyAuthoritativeCart, setDishPending]
  );

  const clearCart = useCallback(async (): Promise<boolean> => {
    if (clearingRef.current || approvingRef.current || pendingRef.current.size > 0) {
      return false;
    }

    setError(null);
    setPendingBudgetApproval(null);
    setBudgetApprovedNotice(null);
    clearingRef.current = true;
    setIsClearing(true);
    try {
      const updated = await api.cart.clear();
      applyAuthoritativeCart(updated, { force: true });
      return true;
    } catch (err: unknown) {
      const message =
        err instanceof ApiError ? err.message : "Could not clear your cart.";
      const code = err instanceof ApiError ? err.code : undefined;
      setError({ code, message });
      return false;
    } finally {
      clearingRef.current = false;
      setIsClearing(false);
    }
  }, [applyAuthoritativeCart]);

  const approveBudgetIncrease = useCallback(async (): Promise<boolean> => {
    if (approvingRef.current || clearingRef.current) {
      return false;
    }

    const current = cartRef.current;
    const staged = pendingBudgetApproval;

    if (staged) {
      setError(null);
      approvingRef.current = true;
      setIsApprovingBudget(true);
      try {
        const convId = activeConversationIdRef.current;
        const updated = await api.cart.approveBudget({
          cart_id: staged.cartId,
          cart_version: staged.cartVersion,
          approved_total: staged.projectedTotal,
          pending_action: staged.pendingAction,
          ...(convId ? { conversation_id: convId } : {}),
        });
        setPendingBudgetApproval(null);
        setBudgetApprovedNotice("Budget increase approved");
        applyAuthoritativeCart(updated, { force: true });
        return true;
      } catch (err: unknown) {
        if (err instanceof ApiError && err.code === "STALE_CART_VERSION") {
          setPendingBudgetApproval(null);
          void refreshCart();
        }
        setError({
          code: err instanceof ApiError ? err.code : undefined,
          message:
            err instanceof ApiError
              ? err.message
              : "Could not approve the budget increase.",
        });
        return false;
      } finally {
        approvingRef.current = false;
        setIsApprovingBudget(false);
      }
    }

    if (!current?.cart_id) {
      return false;
    }

    const totalNum = Number(current.total);
    if (!Number.isFinite(totalNum)) {
      return false;
    }

    setError(null);
    approvingRef.current = true;
    setIsApprovingBudget(true);
    try {
      const convId = activeConversationIdRef.current;
      const updated = await api.cart.approveBudget({
        cart_id: current.cart_id,
        cart_version: current.cart_version,
        approved_total: roundMoney(totalNum),
        ...(convId ? { conversation_id: convId } : {}),
      });
      setBudgetApprovedNotice("Budget increase approved");
      applyAuthoritativeCart(updated, { force: true });
      return true;
    } catch (err: unknown) {
      if (err instanceof ApiError && err.code === "STALE_CART_VERSION") {
        void refreshCart();
      }
      setError({
        code: err instanceof ApiError ? err.code : undefined,
        message:
          err instanceof ApiError
            ? err.message
            : "Could not approve the budget increase.",
      });
      return false;
    } finally {
      approvingRef.current = false;
      setIsApprovingBudget(false);
    }
  }, [applyAuthoritativeCart, pendingBudgetApproval, refreshCart]);

  const dismissBudgetApproval = useCallback(() => {
    setPendingBudgetApproval(null);
    setError((prev) =>
      prev?.code === "EXPLICIT_BUDGET_EXCEEDED" ? null : prev
    );
  }, []);

  const stageExternalBudgetApproval = useCallback((staged: StagedBudgetApproval) => {
    setBudgetApprovedNotice(null);
    setError(null);
    setPendingBudgetApproval(staged);
  }, []);

  const clearError = useCallback(() => setError(null), []);
  const clearBudgetApprovedNotice = useCallback(() => setBudgetApprovedNotice(null), []);

  const isDishPending = useCallback(
    (dishId: string) => pendingDishIds.has(dishId),
    [pendingDishIds]
  );

  const getItem = useCallback(
    (dishId: string) => cart?.items.find((item) => item.dish_id === dishId),
    [cart]
  );

  const getItemQuantity = useCallback(
    (dishId: string) =>
      cart?.items.find((item) => item.dish_id === dishId)?.quantity ?? 0,
    [cart]
  );

  const itemCount = useMemo(
    () => (cart?.items ?? []).reduce((sum, item) => sum + item.quantity, 0),
    [cart]
  );

  const value = useMemo<CartContextValue>(
    () => ({
      cart,
      itemCount,
      isLoading,
      isClearing,
      isApprovingBudget,
      error,
      pendingBudgetApproval,
      budgetApprovedNotice,
      clearError,
      clearBudgetApprovedNotice,
      dismissBudgetApproval,
      stageExternalBudgetApproval,
      approveBudgetIncrease,
      isDishPending,
      getItemQuantity,
      getItem,
      refreshCart,
      setActiveConversationId,
      applyAuthoritativeCart,
      addItem,
      updateItemQuantity,
      removeItem,
      clearCart,
    }),
    [
      cart,
      itemCount,
      isLoading,
      isClearing,
      isApprovingBudget,
      error,
      pendingBudgetApproval,
      budgetApprovedNotice,
      clearError,
      clearBudgetApprovedNotice,
      dismissBudgetApproval,
      stageExternalBudgetApproval,
      approveBudgetIncrease,
      isDishPending,
      getItemQuantity,
      getItem,
      refreshCart,
      setActiveConversationId,
      applyAuthoritativeCart,
      addItem,
      updateItemQuantity,
      removeItem,
      clearCart,
    ]
  );

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart(): CartContextValue {
  const ctx = useContext(CartContext);
  if (!ctx) {
    throw new Error("useCart must be used within a CartProvider.");
  }
  return ctx;
}
