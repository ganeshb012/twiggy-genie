/**
 * TypeScript interfaces derived directly from the verified backend schemas:
 * - backend/app/constants.py
 * - backend/app/schemas/auth.py
 * - backend/app/schemas/conversation.py
 */

export type DietType = "veg" | "jain" | "eggetarian" | "nonveg";

export type AllergenType =
  | "peanut"
  | "tree_nut"
  | "dairy"
  | "gluten"
  | "soy"
  | "egg"
  | "shellfish";

export const SUPPORTED_DIETS: ReadonlyArray<{
  value: DietType;
  label: string;
  description: string;
}> = [
  { value: "veg", label: "Vegetarian", description: "No meat, poultry, fish, or egg" },
  { value: "jain", label: "Jain", description: "Vegetarian, Jain-friendly dishes" },
  { value: "eggetarian", label: "Eggetarian", description: "Vegetarian plus egg dishes" },
  { value: "nonveg", label: "Non-vegetarian", description: "All dishes permitted" },
];

export const SUPPORTED_ALLERGENS: ReadonlyArray<{
  value: AllergenType;
  label: string;
}> = [
  { value: "peanut", label: "Peanut" },
  { value: "tree_nut", label: "Tree nut" },
  { value: "dairy", label: "Dairy" },
  { value: "gluten", label: "Gluten" },
  { value: "soy", label: "Soy" },
  { value: "egg", label: "Egg" },
  { value: "shellfish", label: "Shellfish" },
];

export const SUPPORTED_CITIES: ReadonlyArray<string> = [
  "Bengaluru",
  "Chennai",
  "Delhi",
  "Hyderabad",
  "Mumbai",
  "Pune",
];

/** Decimal fields from FastAPI/Pydantic may serialize as string or number. */
export type DecimalValue = string | number | null;

export interface ProfileResponse {
  user_id: string;
  name: string;
  email: string;
  city: string;
  address: string | null;
  latitude: DecimalValue;
  longitude: DecimalValue;
  diet: DietType;
  allergens: AllergenType[];
  default_budget: DecimalValue;
  is_eval: boolean;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  profile: ProfileResponse;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  name: string;
  email: string;
  password: string;
  city: string;
  address?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  diet?: DietType;
  allergens?: AllergenType[];
  default_budget?: number | null;
}

export interface ProfileUpdateRequest {
  name?: string;
  city?: string;
  address?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  diet?: DietType;
  allergens?: AllergenType[];
  default_budget?: number | null;
}

export interface ConversationCreateRequest {
  title?: string | null;
}

export interface ConversationSummary {
  id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ConversationListResponse {
  items: ConversationSummary[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ConversationMessage {
  id: string;
  sequence_num: number;
  role: "user" | "assistant" | "tool" | string;
  content: string;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ConversationDetailResponse {
  id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
  messages: ConversationMessage[];
  total_messages: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface HealthResponse {
  status: string;
  [key: string]: unknown;
}
