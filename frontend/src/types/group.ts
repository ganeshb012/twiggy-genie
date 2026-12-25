import type { DecimalValue } from "./api";

export type GroupStatus = "open" | "closed" | "ordered" | "expired";

export interface GroupMemberItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: DecimalValue;
  line_total: DecimalValue;
  veg_type: string;
  jain_friendly: boolean;
  can_edit: boolean;
}

export interface GroupMember {
  user_id: string;
  display_name: string;
  initials: string;
  role: "host" | "member";
  is_you: boolean;
  subtotal: DecimalValue;
  items: GroupMemberItem[];
}

export interface GroupMenuItem {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: DecimalValue;
  prep_minutes: number;
  rating: DecimalValue;
}

export interface GroupOrderDetail {
  group_id: string;
  status: GroupStatus;
  cart_version: number;
  is_host: boolean;
  host_user_id: string;
  invite_revoked: boolean;
  invite_expires_at: string;
  placed_order_id: string | null;
  invite_token?: string;
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    open_hours: string;
    is_open: boolean;
  };
  members: GroupMember[];
  subtotal: DecimalValue;
  delivery_fee: DecimalValue;
  tax: DecimalValue;
  total: DecimalValue;
  item_count: number;
  group_diet_applied: string;
  has_combined_allergen_filter: boolean;
  requires_additional_confirmation: boolean;
  menu: GroupMenuItem[];
}

export interface GroupSummary {
  group_id: string;
  status: GroupStatus;
  is_host: boolean;
  restaurant_id: string;
  restaurant_name: string;
  member_count: number;
  item_count: number;
  total: DecimalValue;
  placed_order_id: string | null;
  updated_at: string;
}

export interface GroupCheckoutPreview {
  group_id: string;
  cart_version: number;
  stage: "initial" | "budget_approval" | "high_value";
  restaurant_name: string;
  delivery_address: string;
  delivery_city: string;
  payment_method: string;
  subtotal: DecimalValue;
  delivery_fee: DecimalValue;
  tax: DecimalValue;
  total: DecimalValue;
  requires_budget_approval: boolean;
  requires_additional_confirmation: boolean;
  expires_at: string;
}

export interface GroupCheckoutConfirmResponse {
  order_placed: boolean;
  stage: "budget_approval" | "high_value" | null;
  order_id?: string;
  payment_method?: string;
  total: DecimalValue;
  requires_budget_approval?: boolean;
  requires_additional_confirmation?: boolean;
  message: string;
}
