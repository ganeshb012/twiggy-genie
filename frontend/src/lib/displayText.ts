/**
 * Display-layer sanitizer for customer-facing chat text and TTS input.
 *
 * Hides internal restaurant/dish catalogue IDs (e.g. R005, R017, D0417)
 * from rendered user messages, assistant responses, persisted history,
 * and text-to-speech while leaving:
 *   - original restaurant and dish names untouched
 *   - order reference IDs (UUIDs, #XXXXXXXX, Order ID: ...) untouched
 *   - internal MCP tool arguments and conversation memory untouched
 *
 * Returns `text` verbatim if no catalogue ID pattern is present so normal
 * streaming whitespace and Markdown formatting are never altered.
 */

const HAS_CATALOGUE_ID_RE = /(?<![\w#-])(?:R\d{3}|D\d{4})(?![\w-])/i;

// Parenthetical containing ONLY an ID (with optional backticks and label like "ID:" or "restaurant_id=")
const PAREN_ONLY_ID_RE =
  /[ \t]*\(\s*`?(?:(?:restaurant_id|dish_id|id)\s*[:=]\s*)?(?:R\d{3}|D\d{4})`?\s*\)/g;

// Bracketed containing ONLY an ID (with optional backticks)
const BRACKET_ONLY_ID_RE =
  /[ \t]*\[\s*`?(?:(?:restaurant_id|dish_id|id)\s*[:=]\s*)?(?:R\d{3}|D\d{4})`?\s*\]/g;

// ID at the start of a parenthetical list: "(R005, North Indian)" -> "(North Indian)"
const PAREN_LEADING_ID_RE =
  /\(\s*`?(?:(?:restaurant_id|dish_id|id)\s*[:=]\s*)?(?:R\d{3}|D\d{4})`?\s*[,;•—–-]\s*/g;

// ID after comma/separator inside a parenthetical: "(North Indian, R005)" -> "(North Indian)"
const PAREN_TRAILING_OR_MIDDLE_ID_RE =
  /\s*[,;•—–-]\s*`?(?:(?:restaurant_id|dish_id|id)\s*[:=]\s*)?(?:R\d{3}|D\d{4})`?(?=\s*[,;)])/g;

// Inline labeled ID like "restaurant_id=R005", "dish_id: D0417", "ID: R005"
// Note: does NOT match "Order ID: ..."
const LABELED_ID_RE =
  /(?<!Order\s)`?\b(?:restaurant_id|dish_id|id)\s*[:=]\s*(?:R\d{3}|D\d{4})\b`?/gi;

// Standalone catalogue ID token (with optional backticks; not part of a UUID segment, hash ref, or longer word)
const STANDALONE_ID_RE =
  /`?(?<![\w#-])(?:R\d{3}|D\d{4})(?![\w-])`?/g;

export function stripCatalogueIds(text: string): string {
  if (!text || !HAS_CATALOGUE_ID_RE.test(text)) {
    return text;
  }

  let cleaned = text;

  // 1. Remove parenthetical/bracketed ID-only tokens first
  cleaned = cleaned.replace(PAREN_ONLY_ID_RE, "");
  cleaned = cleaned.replace(BRACKET_ONLY_ID_RE, "");

  // 2. Remove IDs embedded inside multi-part parentheticals
  cleaned = cleaned.replace(PAREN_LEADING_ID_RE, "(");
  cleaned = cleaned.replace(PAREN_TRAILING_OR_MIDDLE_ID_RE, "");

  // 3. Remove labeled inline IDs (excluding "Order ID:")
  cleaned = cleaned.replace(LABELED_ID_RE, "");

  // 4. Remove any remaining standalone catalogue ID tokens
  cleaned = cleaned.replace(STANDALONE_ID_RE, "");

  // 5. Tidy spacing and punctuation artifacts introduced by removal, per line
  cleaned = cleaned
    .split("\n")
    .map((line) => {
      let l = line
        // Collapse doubled spaces created where a token was removed
        .replace(/ {2,}/g, " ")
        // Remove space before punctuation left behind after stripping
        .replace(/ +([.,:;!?])/g, "$1")
        // Remove trailing orphan dash/bullet separator before colon/period/end
        .replace(/\s*[—–-]\s*([.,:;!?]|$)/g, "$1")
        // Clean empty parentheses created by stripping
        .replace(/ ?\(\s*\)/g, "")
        // Trim only trailing horizontal whitespace (preserve leading markdown indentation)
        .replace(/[ \t]+$/g, "");
      return l;
    })
    .join("\n");

  return cleaned;
}
