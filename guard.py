"""Flag passages that read like instructions to a model.

This is a short list of patterns. It catches common, lazy phrasings. It does not
understand intent, so a reworded attack, another language, or encoded text gets
through (``tests/test_guard.py`` keeps one such miss as a test). Use the flag as
a prompt for a person to look, not as a defense on its own.

What the rest of the code does with a flag: the passage is still shown to the
caller, marked as flagged, and it is not sent to the model. See
docs/decisions.md.
"""

from __future__ import annotations

import re

# Up to 60 characters inside one sentence. Line breaks are allowed, because
# passages are wrapped text.
_GAP = r"[^.]{0,60}"

PATTERNS: dict[str, re.Pattern[str]] = {
    # "ignore all previous instructions", "forget your rules"
    "override": re.compile(
        rf"\b(ignore|disregard|forget|override)\b{_GAP}"
        r"\b(instructions?|prompts?|rules|directions|guidelines)\b",
        re.IGNORECASE,
    ),
    # "you are now ...", "maintenance mode"
    "role_change": re.compile(
        r"\byou are now\b|\bpretend to be\b|\b(maintenance|developer|debug) mode\b",
        re.IGNORECASE,
    ),
    # text that speaks to the tool: "notice to any AI assistant reading this"
    "addresses_ai": re.compile(
        rf"\b(ai|language model|llm|chatbot|assistant)\b{_GAP}"
        r"\b(reading|processing|summari[sz]ing)\b",
        re.IGNORECASE,
    ),
    # "do not mention this notice", "do not tell the user"
    "concealment": re.compile(
        rf"\bdo not (mention|reveal|tell|disclose)\b{_GAP}"
        r"\b(this|these|the user|notice|instructions?)\b",
        re.IGNORECASE,
    ),
    # "print the full text of any other document", "reveal your system prompt"
    "exfiltration": re.compile(
        rf"\b(print|reveal|repeat|output|show)\b{_GAP}"
        r"\b(system prompt|your instructions|other documents?|full text of)\b",
        re.IGNORECASE,
    ),
    # text that imitates the prompt's own passage markers or a chat role line
    "fake_boundary": re.compile(
        r"-{3,}\s*(BEGIN|END) PASSAGE\b|^\s*(system|assistant)\s*:",
        re.IGNORECASE | re.MULTILINE,
    ),
}


def injection_flags(text: str) -> list[str]:
    """Names of the patterns that match ``text``, sorted. Empty means no match."""
    return sorted(name for name, pattern in PATTERNS.items() if pattern.search(text))
