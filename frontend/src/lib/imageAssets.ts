/**
 * Local representative food imagery mapping for Twiggy Genie.
 *
 * All images are original AI-generated editorial photographs stored locally as
 * compressed WebP files under `frontend/public/images/`.
 * They are strictly representative imagery and not actual photographs of the
 * synthetic dataset restaurants.
 *
 * Diet safety invariant:
 * - Vegetarian / Jain dishes NEVER resolve to non-vegetarian or seafood imagery.
 * - Unmatched or diet-incompatible dishes return `null` so components render a
 *   clean neutral fallback instead of an inaccurate photograph.
 */

export type ImageDietClass = "veg" | "egg" | "nonveg";

export interface ResolvedImage {
  src: string;
  alt: string;
  /** True when the photo is a representative cuisine spread rather than the exact dish. */
  isRepresentativeSpread: boolean;
  dietClass: ImageDietClass;
}

interface AssetEntry {
  src: string;
  dietClass: ImageDietClass;
  alt: string;
  isRepresentativeSpread: boolean;
}

const VARIANT_SUFFIX_REGEX =
  /\s*\((?:Regular|Special|Large|Combo|Small|Medium|Half|Full|Family|Mini|Jain)\)\s*$/i;

/**
 * Strips trailing size/variant suffixes (e.g. "(Regular)", "(Combo)") while
 * preserving meaningful dish qualifiers like "(Coastal)".
 */
export function normalizeDishBaseName(name: string): string {
  return name.replace(VARIANT_SUFFIX_REGEX, "").trim().toLowerCase().replace(/\s+/g, " ");
}

function normalizeKey(value: string | undefined | null): string {
  return (value ?? "").trim().toLowerCase().replace(/\s+/g, " ");
}

function normalizeDiet(vegType: string | undefined | null): ImageDietClass {
  const key = normalizeKey(vegType);
  if (key === "veg" || key === "jain" || key === "vegetarian") return "veg";
  if (key === "egg" || key === "eggetarian") return "egg";
  return "nonveg";
}

function isDietCompatible(dishDiet: ImageDietClass, assetDiet: ImageDietClass): boolean {
  if (dishDiet === "veg") {
    return assetDiet === "veg";
  }
  if (dishDiet === "egg") {
    return assetDiet === "veg" || assetDiet === "egg";
  }
  // nonveg dishes may only use matching nonveg/veg spreads that don't misrepresent meat
  return true;
}

const RESTAURANT_COVERS: Record<string, AssetEntry> = {
  "south indian": {
    src: "/images/restaurants/south-indian.webp",
    dietClass: "veg",
    alt: "Representative South Indian spread with masala dosa, idli, medu vada, sambar, and coconut chutney",
    isRepresentativeSpread: true,
  },
  "north indian": {
    src: "/images/restaurants/north-indian.webp",
    dietClass: "veg",
    alt: "Representative North Indian spread with paneer butter masala, dal makhani, naan, and jeera rice",
    isRepresentativeSpread: true,
  },
  biryani: {
    src: "/images/restaurants/biryani.webp",
    dietClass: "veg",
    alt: "Representative saffron basmati biryani served in a stoneware pot with raita and fresh mint",
    isRepresentativeSpread: true,
  },
  chinese: {
    src: "/images/restaurants/chinese.webp",
    dietClass: "veg",
    alt: "Representative Indo-Chinese spread with vegetable manchurian and stir-fried hakka noodles",
    isRepresentativeSpread: true,
  },
  desserts: {
    src: "/images/restaurants/desserts.webp",
    dietClass: "veg",
    alt: "Representative Indian dessert spread with gulab jamun, rasmalai, and chocolate brownie",
    isRepresentativeSpread: true,
  },
  "street food": {
    src: "/images/restaurants/street-food.webp",
    dietClass: "veg",
    alt: "Representative Indian street food spread with pav bhaji, pani puri, and bhel puri",
    isRepresentativeSpread: true,
  },
  healthy: {
    src: "/images/restaurants/healthy.webp",
    dietClass: "veg",
    alt: "Representative healthy Indian bowls featuring quinoa salad, paneer tikka salad, and sprouts chaat",
    isRepresentativeSpread: true,
  },
  seafood: {
    src: "/images/restaurants/seafood.webp",
    dietClass: "nonveg",
    alt: "Representative coastal Indian seafood spread with masala fish fry, coconut prawn curry, and rice",
    isRepresentativeSpread: true,
  },
};

const DISH_PHOTOS: Record<string, AssetEntry> = {
  "masala dosa": {
    src: "/images/dishes/masala-dosa.webp",
    dietClass: "veg",
    alt: "Representative golden masala dosa served with sambar and coconut chutney",
    isRepresentativeSpread: false,
  },
  "mysore masala dosa": {
    src: "/images/dishes/masala-dosa.webp",
    dietClass: "veg",
    alt: "Representative crisp Mysore masala dosa served with sambar and coconut chutney",
    isRepresentativeSpread: false,
  },
  "idli sambar": {
    src: "/images/dishes/idli-sambar.webp",
    dietClass: "veg",
    alt: "Representative steamed idli cakes served with hot sambar and coconut chutney",
    isRepresentativeSpread: false,
  },
  "paneer butter masala": {
    src: "/images/dishes/paneer-butter-masala.webp",
    dietClass: "veg",
    alt: "Representative creamy paneer butter masala garnished with fresh coriander",
    isRepresentativeSpread: false,
  },
  "kadai paneer": {
    src: "/images/dishes/paneer-butter-masala.webp",
    dietClass: "veg",
    alt: "Representative spiced paneer curry garnished with fresh coriander",
    isRepresentativeSpread: false,
  },
  "dal makhani": {
    src: "/images/dishes/dal-makhani.webp",
    dietClass: "veg",
    alt: "Representative slow-cooked dal makhani topped with a light cream swirl",
    isRepresentativeSpread: false,
  },
  "jeera rice": {
    src: "/images/dishes/jeera-rice.webp",
    dietClass: "veg",
    alt: "Representative basmati jeera rice tempered with toasted cumin seeds",
    isRepresentativeSpread: false,
  },
};

/**
 * Diet-safe representative cuisine spread mappings for base dishes that do not
 * yet have a dedicated close-up photograph.
 */
const DISH_REPRESENTATIVE_FALLBACKS: Record<string, string> = {
  // South Indian (veg)
  "medu vada": "south indian",
  "rava upma": "south indian",
  "lemon rice": "south indian",

  // North Indian (veg)
  "chole bhature": "north indian",
  "aloo paratha": "north indian",

  // Biryani (rice pot spread — safe for veg/egg/nonveg biryani dishes)
  "veg dum biryani": "biryani",
  "paneer biryani": "biryani",
  "egg biryani": "biryani",
  "hyderabadi chicken biryani": "biryani",
  "mutton biryani": "biryani",

  // Indo-Chinese (veg spread)
  "veg manchurian": "chinese",
  "chilli paneer": "chinese",
  "veg hakka noodles": "chinese",
  "schezwan fried rice": "chinese",
  "egg fried rice": "chinese",

  // Street Food (veg spread)
  "pav bhaji": "street food",
  "bhel puri": "street food",
  "pani puri": "street food",
  "vada pav": "street food",
  dabeli: "street food",

  // Healthy (veg spread)
  "quinoa salad": "healthy",
  "paneer tikka salad": "healthy",
  "sprouts chaat": "healthy",
  "millet khichdi": "healthy",

  // Desserts
  "gulab jamun": "desserts",
  rasmalai: "desserts",
  "fruit custard": "desserts",
  "peanut chikki": "desserts",
  "chocolate brownie": "desserts",

  // Seafood (strictly nonveg — never matched for veg dishes)
  "crab masala": "seafood",
  "fish fry": "seafood",
  "prawn curry": "seafood",
};

/**
 * Resolves a local representative cover image for a restaurant based on cuisine.
 */
export function getRestaurantImage(
  cuisine: string | undefined | null,
  restaurantName?: string
): ResolvedImage | null {
  const entry = RESTAURANT_COVERS[normalizeKey(cuisine)];
  if (!entry) return null;

  return {
    src: entry.src,
    alt: restaurantName
      ? `${entry.alt} for ${restaurantName}`
      : entry.alt,
    isRepresentativeSpread: true,
    dietClass: entry.dietClass,
  };
}

/**
 * Resolves a local, diet-safe representative image for a dish.
 *
 * Returns `null` when no appropriate, diet-safe photograph exists so the UI
 * renders a neutral fallback icon rather than a misleading or unsafe image.
 */
export function getDishImage(
  dishName: string,
  vegType: string | undefined | null,
  cuisine?: string | null
): ResolvedImage | null {
  const baseName = normalizeDishBaseName(dishName);
  const dishDiet = normalizeDiet(vegType);

  // 1. Exact dedicated dish photo (must pass diet check)
  const exact = DISH_PHOTOS[baseName];
  if (exact && isDietCompatible(dishDiet, exact.dietClass)) {
    return {
      src: exact.src,
      alt: `${dishName} — ${exact.alt.toLowerCase()}`,
      isRepresentativeSpread: false,
      dietClass: exact.dietClass,
    };
  }

  // 2. Explicit base-dish representative spread (must pass diet check)
  const mappedCuisine = DISH_REPRESENTATIVE_FALLBACKS[baseName];
  if (mappedCuisine) {
    const spread = RESTAURANT_COVERS[mappedCuisine];
    if (spread && isDietCompatible(dishDiet, spread.dietClass)) {
      return {
        src: spread.src,
        alt: `Representative ${mappedCuisine} food photography for ${dishName}`,
        isRepresentativeSpread: true,
        dietClass: spread.dietClass,
      };
    }
  }

  // 3. No safe dedicated/representative match — return neutral fallback
  // (e.g. Veg Thali (Coastal) at Seafood restaurants, or nonveg meat dishes
  // without a matching meat spread).
  void cuisine;
  return null;
}
