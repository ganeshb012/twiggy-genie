import type { DecimalValue } from "./api";
import type { DeliveryAddressSnapshot } from "./checkout";

export type OrderStatusType =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export const ORDER_LIFECYCLE_STEPS: ReadonlyArray<{
  status: OrderStatusType;
  label: string;
}> = [
  { status: "PLACED", label: "Placed" },
  { status: "ACCEPTED", label: "Accepted" },
  { status: "PREPARING", label: "Preparing" },
  { status: "OUT_FOR_DELIVERY", label: "Out for delivery" },
  { status: "DELIVERED", label: "Delivered" },
];

export const TERMINAL_ORDER_STATUSES: ReadonlySet<string> = new Set([
  "DELIVERED",
  "CANCELLED",
]);

export interface OrderRestaurantInfo {
  id: string;
  name: string;
  city: string;
  cuisine: string;
}

export interface OrderItemDetail {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: DecimalValue;
  line_total: DecimalValue;
}

export interface OrderStatusHistoryEntry {
  from_status: string | null;
  to_status: string;
  note: string | null;
  created_at: string;
}

export interface OrderDetailResponse {
  order_id: string;
  user_id: string;
  restaurant: OrderRestaurantInfo;
  items: OrderItemDetail[];
  subtotal: DecimalValue;
  delivery_fee: DecimalValue;
  tax: DecimalValue;
  total: DecimalValue;
  delivery_address: DeliveryAddressSnapshot;
  payment_method?: string;
  estimated_eta_minutes: number;
  status: OrderStatusType | string;
  can_cancel: boolean;
  status_updated_at: string;
  cancelled_at: string | null;
  cancellation_reason: string | null;
  created_at: string;
  status_history: OrderStatusHistoryEntry[];
}

export interface OrderListResponse {
  items: OrderDetailResponse[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface OrderStreamFrame {
  id?: string;
  event: string;
  data: Record<string, unknown>;
}

export interface OrderFeedbackResponse {
  submitted: boolean;
  order_id: string;
  rating: number | null;
  created_at: string | null;
}

export interface ReorderSkippedItem {
  dish_id: string;
  dish_name: string;
  error_code: string;
  message: string;
}

export interface ReorderResponse {
  order_id: string;
  added_count: number;
  skipped_items: ReorderSkippedItem[];
  requires_review: boolean;
  cart: Record<string, unknown>;
}
