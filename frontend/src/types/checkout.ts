import type { DecimalValue } from "./api";

export type ConfirmationStage = "initial" | "budget_approval" | "high_value";
export type PaymentMethod = "cod";

export interface DeliveryAddressInput {
  address: string;
  city: string;
}

export interface DeliveryAddressSnapshot {
  city: string;
  address: string;
  latitude: DecimalValue;
  longitude: DecimalValue;
}

export interface CheckoutPreviewItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: DecimalValue;
  line_total: DecimalValue;
}

export interface CheckoutPreviewRequest {
  conversation_id: string;
  delivery_address?: DeliveryAddressInput | null;
  payment_method?: PaymentMethod;
}

export interface CheckoutPreviewResponse {
  stage: ConfirmationStage;
  cart_id: string;
  cart_version: number;
  restaurant_id: string;
  restaurant_name: string;
  items: CheckoutPreviewItem[];
  subtotal: DecimalValue;
  delivery_fee: DecimalValue;
  tax: DecimalValue;
  total: DecimalValue;
  estimated_eta_minutes: number;
  delivery_address: DeliveryAddressSnapshot;
  payment_method?: PaymentMethod | string;
  expires_at: string;
  requires_budget_approval: boolean;
  requires_additional_confirmation: boolean;
  budget_override_approved: boolean;
  budget_message: string | null;
}

export interface CheckoutConfirmRequest {
  conversation_id: string;
  stage: ConfirmationStage;
  payment_method?: PaymentMethod;
}

export interface PlacedOrderSummary {
  order_id: string;
  status: string;
  restaurant_id: string;
  subtotal: DecimalValue;
  delivery_fee: DecimalValue;
  tax: DecimalValue;
  total: DecimalValue;
  delivery_address: DeliveryAddressSnapshot;
  payment_method?: PaymentMethod | string;
  estimated_eta_minutes: number;
  created_at: string;
}

export interface CheckoutConfirmResponse {
  order_placed: boolean;
  stage: ConfirmationStage | null;
  message: string;
  order: PlacedOrderSummary | null;
  expires_at: string | null;
  total: DecimalValue | null;
  requires_budget_approval: boolean;
  requires_additional_confirmation: boolean;
}
