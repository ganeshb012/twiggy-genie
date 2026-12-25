import type { DecimalValue, DietType } from "./api";
import type { OrderDetailResponse } from "./order";

export interface MCPRestaurantItem {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: DecimalValue;
  open_hours: string;
  is_open: boolean;
  is_deliverable: boolean;
  unavailable_reason?: string | null;
  price_band: number;
  distance_km: number;
  travel_minutes: number;
  estimated_eta_minutes: number | null;
  min_matching_price: DecimalValue;
  matching_dish_count: number;
  summary_text?: string;
}

export interface MCPRestaurantSearchOutput {
  items: MCPRestaurantItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  applied_city?: string;
  applied_diet?: DietType;
  applied_excluded_allergens?: string[];
  include_closed?: boolean;
}

export interface MCPDishItem {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg" | string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: DecimalValue;
  prep_minutes: number;
  travel_minutes: number;
  eta_minutes: number;
  rating: DecimalValue;
}

export interface MCPMenuOutput {
  restaurant: MCPRestaurantItem;
  items: MCPDishItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  applied_diet?: DietType;
  applied_excluded_allergens?: string[];
}

export interface ToolActivity {
  id: string;
  tool: string;
  status: "running" | "completed" | "failed";
  errorCode?: string;
}

export interface CataloguePayload {
  tool: "search_restaurants" | "get_menu" | string;
  kind: "restaurants" | "menu";
  data: MCPRestaurantSearchOutput | MCPMenuOutput;
}

export interface ConfirmationNoticeData {
  stage: string;
  total: string;
  expires_at?: string | null;
  requires_budget_approval?: boolean;
  requires_additional_confirmation?: boolean;
  restaurant_name?: string;
  item_count?: number;
}

export interface OrderPlacedData {
  order_id?: string;
  status?: string;
  total?: DecimalValue;
  estimated_eta_minutes?: number | null;
}

export interface ChatTurnMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  isStreaming?: boolean;
  toolActivities?: ToolActivity[];
  restaurants?: MCPRestaurantItem[];
  menu?: MCPMenuOutput | null;
  confirmation?: ConfirmationNoticeData | null;
  orderPlaced?: OrderPlacedData | null;
  trackedOrder?: OrderDetailResponse | null;
  error?: { code?: string; message: string } | null;
}

export interface ParsedSSEFrame {
  event: string;
  data: unknown;
}

export type SSEEventType =
  | "turn_started"
  | "tool_started"
  | "tool_completed"
  | "catalogue_results"
  | "order_tracking"
  | "text_delta"
  | "cart_updated"
  | "budget_approval_required"
  | "confirmation_required"
  | "order_placed"
  | "error"
  | "done";

export interface StreamChatOptions {
  conversationId: string;
  message: string;
  clientRequestId: string;
  token: string;
  signal?: AbortSignal;
  onEvent: (frame: ParsedSSEFrame) => void;
  onUnauthorized?: () => void;
}
