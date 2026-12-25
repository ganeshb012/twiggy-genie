import type { DecimalValue, DietType } from "./api";

export interface CartAddItemRequest {
  dish_id: string;
  restaurant_id?: string | null;
  quantity?: number;
  requested_diet?: DietType | null;
  exclude_allergens?: string[];
  max_budget?: number | null;
  replace_cart?: boolean;
  conversation_id?: string | null;
}

export interface CartUpdateItemRequest {
  quantity: number;
  requested_diet?: DietType | null;
  exclude_allergens?: string[] | null;
  max_budget?: number | null;
  conversation_id?: string | null;
}

export interface PendingBudgetCartAction {
  action: "add_item" | "update_item";
  dish_id: string;
  restaurant_id?: string | null;
  quantity: number;
}

export interface CartBudgetApprovalRequest {
  cart_id: string;
  cart_version: number;
  approved_total: number;
  pending_action?: PendingBudgetCartAction | null;
  conversation_id?: string | null;
}

export interface CartRestaurantInfo {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  is_open: boolean;
  open_hours: string;
}

export interface CartItemResponse {
  dish_id: string;
  dish_name: string;
  veg_type: "veg" | "egg" | "nonveg" | string;
  jain_friendly: boolean;
  allergens: string[];
  quantity: number;
  unit_price: DecimalValue;
  line_total: DecimalValue;
  prep_minutes: number;
  guardrail_valid: boolean;
  guardrail_error_code: string | null;
  guardrail_message: string | null;
}

export interface CartValidationIssue {
  dish_id: string;
  error_code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface CartBudgetStatus {
  explicit_max_budget: DecimalValue;
  default_profile_budget: DecimalValue;
  applicable_budget: DecimalValue;
  budget_source: "explicit" | "profile_default" | string | null;
  budget_compliant: boolean;
  requires_budget_override_approval: boolean;
  budget_override_approved: boolean;
  budget_message: string | null;
}

export interface CartResponse {
  cart_id: string | null;
  cart_version: number;
  restaurant: CartRestaurantInfo | null;
  items: CartItemResponse[];
  subtotal: DecimalValue;
  delivery_fee: DecimalValue;
  tax: DecimalValue;
  total: DecimalValue;
  estimated_eta_minutes: number | null;
  travel_minutes: number | null;
  distance_km: number | null;
  applied_diet: DietType;
  applied_excluded_allergens: string[];
  budget: CartBudgetStatus;
  guardrail_valid: boolean;
  validation_issues: CartValidationIssue[];
  requires_additional_confirmation: boolean;
  confirmation_threshold: DecimalValue;
}
