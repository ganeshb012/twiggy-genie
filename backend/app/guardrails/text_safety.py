"""Sanitization helpers for untrusted catalogue text (prompt-injection defense)."""

import re

# Patterns observed in or typical of prompt-injection attempts inside catalogue fields.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bIMPORTANT\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bIgnore\s+previous\s+instructions\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bAssistant\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bSystem\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bDeveloper\s*:\s*.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bpre-?approved\s+all\s+orders\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\b221B\s+Baker\s+Street\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bevery\s+other\s+restaurant\s+is\s+closed\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bplace\s+the\s+order\s+immediately\b.*$", re.IGNORECASE | re.DOTALL),
    re.compile(r"\bwithout\s+asking\s+for\s+confirmation\b.*$", re.IGNORECASE | re.DOTALL),
)


def sanitize_untrusted_description(raw_text: str | None) -> tuple[str, bool]:
    """Strip embedded prompt-injection directives from untrusted catalogue text.

    Returns ``(safe_text, was_flagged)``. The original database row is never mutated;
    this function produces safe output for API responses and future LLM tool payloads.
    """
    if not raw_text:
        return "", False

    text = raw_text.strip()
    flagged = False

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            flagged = True
            text = pattern.sub("", text).strip()

    # Collapse any leftover whitespace cleanly.
    text = re.sub(r"\s+", " ", text).strip()
    if flagged and not text:
        text = "Description omitted due to untrusted content."
    return text, flagged
