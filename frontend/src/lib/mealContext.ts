/**
 * Deterministic Asia/Kolkata (IST) meal-period classification and contextual
 * suggestion cards for Twiggy Genie (Phase 5D2 — Refined POC Themes).
 */

export type MealPeriodKey =
  | "breakfast"
  | "lunch"
  | "evening_snacks"
  | "dinner"
  | "late_night";

export type MealPeriodIcon =
  | "sunrise"
  | "sun"
  | "sunset"
  | "moon"
  | "moon_star";

export type MealSuggestionIcon =
  | "coffee"
  | "utensils"
  | "flame"
  | "salad"
  | "sparkles"
  | "clock"
  | "moon"
  | "cookie"
  | "soup"
  | "sandwich";

export interface MealSuggestion {
  id: string;
  title: string;
  description: string;
  prompt: string;
  icon: MealSuggestionIcon;
}

export interface MealContextInfo {
  key: MealPeriodKey;
  label: string;
  hour: number;
  greeting: string;
  periodIcon: MealPeriodIcon;
  suggestions: MealSuggestion[];
}

export function getISTHour(now: Date = new Date()): number {
  const formatted = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    hour12: false,
  }).format(now);
  const parsed = Number.parseInt(formatted, 10);
  if (!Number.isFinite(parsed)) return now.getHours();
  return parsed === 24 ? 0 : parsed;
}

export function getMealPeriodKey(now: Date = new Date()): MealPeriodKey {
  const hour = getISTHour(now);
  if (hour >= 6 && hour <= 10) return "breakfast";
  if (hour >= 11 && hour <= 15) return "lunch";
  if (hour >= 16 && hour <= 18) return "evening_snacks";
  if (hour >= 19 && hour <= 22) return "dinner";
  return "late_night";
}

export function getMealGreeting(
  key: MealPeriodKey,
  firstName: string
): string {
  const cleanName = firstName.trim();
  if (key === "breakfast") {
    return cleanName ? `Good morning, ${cleanName}.` : "Good morning.";
  }
  if (key === "lunch") {
    return cleanName ? `Good afternoon, ${cleanName}.` : "Good afternoon.";
  }
  if (key === "evening_snacks") {
    return cleanName ? `Good evening, ${cleanName}.` : "Good evening.";
  }
  if (key === "dinner") {
    return cleanName ? `Dinner time, ${cleanName}?` : "Dinner time?";
  }
  return cleanName ? `Up late, ${cleanName}?` : "Up late?";
}

const PERIOD_ICON_MAP: Record<MealPeriodKey, MealPeriodIcon> = {
  breakfast: "sunrise",
  lunch: "sun",
  evening_snacks: "sunset",
  dinner: "moon",
  late_night: "moon_star",
};

const PERIOD_LABEL_MAP: Record<MealPeriodKey, string> = {
  breakfast: "Morning",
  lunch: "Afternoon",
  evening_snacks: "Evening",
  dinner: "Night",
  late_night: "Late night",
};

export function getMealContext(
  options: {
    firstName?: string;
    city?: string | null;
    defaultBudget?: string | number | null;
    now?: Date;
  } = {}
): MealContextInfo {
  const now = options.now ?? new Date();
  const hour = getISTHour(now);
  const key = getMealPeriodKey(now);
  const firstName = options.firstName?.trim() ?? "";
  const city = options.city?.trim() || "my city";
  const budgetNum = Number(options.defaultBudget);
  const budgetHint =
    options.defaultBudget !== null &&
    options.defaultBudget !== undefined &&
    Number.isFinite(budgetNum) &&
    budgetNum > 0
      ? ` under ₹${Math.round(budgetNum)}`
      : "";

  let suggestions: MealSuggestion[];
  if (key === "breakfast") {
    suggestions = [
      {
        id: "bf-favs",
        title: "Breakfast favourites",
        description: `Freshly prepared morning picks open in ${city}.`,
        prompt: `Suggest popular breakfast favourites open right now in ${city}${budgetHint}`,
        icon: "sparkles",
      },
      {
        id: "bf-south",
        title: "South Indian",
        description: "Crisp dosa, soft idli, and hot sambar.",
        prompt: `Show me open South Indian breakfast options in ${city}${budgetHint}`,
        icon: "coffee",
      },
      {
        id: "bf-quick",
        title: "Quick breakfast",
        description: "Fast-delivery bites to start your day.",
        prompt: `Find fast-delivery breakfast dishes in ${city}${budgetHint}`,
        icon: "clock",
      },
      {
        id: "bf-warm",
        title: "Something warm",
        description: "Comforting hot plates and homestyle staples.",
        prompt: `Suggest something warm and comforting for breakfast in ${city}${budgetHint}`,
        icon: "soup",
      },
    ];
  } else if (key === "lunch") {
    suggestions = [
      {
        id: "ln-specials",
        title: "Lunch specials",
        description: `Top-rated midday meals available in ${city}.`,
        prompt: `Suggest top-rated lunch specials open now in ${city}${budgetHint}`,
        icon: "utensils",
      },
      {
        id: "ln-thali",
        title: "Thali and combos",
        description: "Complete balanced plates made to satisfy.",
        prompt: `Show me thali and combo lunch options in ${city}${budgetHint}`,
        icon: "salad",
      },
      {
        id: "ln-rice",
        title: "Rice and biryani",
        description: "Fragrant basmati bowls and spiced favourites.",
        prompt: `Find fresh rice and biryani options for lunch in ${city}${budgetHint}`,
        icon: "flame",
      },
      {
        id: "ln-quick",
        title: "Quick lunch",
        description: "Speedy delivery for busy afternoons.",
        prompt: `Find quick-delivery lunch restaurants in ${city}${budgetHint}`,
        icon: "clock",
      },
    ];
  } else if (key === "evening_snacks") {
    suggestions = [
      {
        id: "ev-snacks",
        title: "Evening snacks",
        description: "Crisp light bites to bridge the evening.",
        prompt: `Suggest tasty evening snacks open right now in ${city}${budgetHint}`,
        icon: "sparkles",
      },
      {
        id: "ev-street",
        title: "Street food",
        description: "Chaat, pav bhaji, and local crowd favourites.",
        prompt: `Show me open street food places in ${city}${budgetHint}`,
        icon: "sandwich",
      },
      {
        id: "ev-spicy",
        title: "Something spicy",
        description: "Bold, tangy flavours with an extra kick.",
        prompt: `Find something spicy for evening snacks in ${city}${budgetHint}`,
        icon: "flame",
      },
      {
        id: "ev-tea",
        title: "Tea-time treats",
        description: "Sweet and savoury picks for your chai break.",
        prompt: `Suggest tea-time treats and desserts open in ${city}${budgetHint}`,
        icon: "cookie",
      },
    ];
  } else if (key === "dinner") {
    suggestions = [
      {
        id: "dn-favs",
        title: "Dinner favourites",
        description: `Hearty, well-loved meals open in ${city}.`,
        prompt: `Suggest top dinner favourites open right now in ${city}${budgetHint}`,
        icon: "utensils",
      },
      {
        id: "dn-north",
        title: "North Indian",
        description: "Rich curries, dal, paneer, and warm breads.",
        prompt: `Show me open North Indian restaurants for dinner in ${city}${budgetHint}`,
        icon: "soup",
      },
      {
        id: "dn-biryani",
        title: "Biryani and rice",
        description: "Aromatic pots and comforting rice dishes.",
        prompt: `Find biryani and rice dishes for dinner in ${city}${budgetHint}`,
        icon: "flame",
      },
      {
        id: "dn-light",
        title: "Something light",
        description: "Balanced salads, bowls, and gentle spice.",
        prompt: `Show me light and wholesome dinner options in ${city}${budgetHint}`,
        icon: "salad",
      },
    ];
  } else {
    suggestions = [
      {
        id: "lnight-open",
        title: "Open late",
        description: `Verified restaurants still serving in ${city}.`,
        prompt: `Show me restaurants open late right now in ${city}${budgetHint}`,
        icon: "moon",
      },
      {
        id: "lnight-cravings",
        title: "Late-night cravings",
        description: "Comfort food for quiet midnight hours.",
        prompt: `Suggest comforting late-night food in ${city}${budgetHint}`,
        icon: "sparkles",
      },
      {
        id: "lnight-sweet",
        title: "Sweet midnight treat",
        description: "Warm desserts and late-hour sweets.",
        prompt: `Find desserts open right now in ${city}${budgetHint}`,
        icon: "cookie",
      },
      {
        id: "lnight-fast",
        title: "Fastest delivery",
        description: "Quickest open kitchens near you.",
        prompt: `Find the fastest open food options right now in ${city}${budgetHint}`,
        icon: "clock",
      },
    ];
  }

  return {
    key,
    label: PERIOD_LABEL_MAP[key],
    hour,
    greeting: getMealGreeting(key, firstName),
    periodIcon: PERIOD_ICON_MAP[key],
    suggestions,
  };
}
