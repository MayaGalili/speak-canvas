"""Pure helpers for Hebrew / right-to-left text."""

from __future__ import annotations

from typing import Literal

from speak_canvas.models import FlowDirection

RLM = "‏"  # Right-to-Left Mark


def contains_hebrew(text: str) -> bool:
    """Return True if the text has at least one Hebrew letter or mark (U+0590 to U+05FF)."""
    return any("֐" <= ch <= "׿" for ch in text)


def prepare_text(text: str) -> str:
    """Prepend a Right-to-Left Mark once when the text contains Hebrew."""
    if not text or not contains_hebrew(text) or text.startswith(RLM):
        return text
    return RLM + text


def align_for(direction: FlowDirection, text: str) -> Literal["start", "end"]:
    """Return the `text_align` value for a caption.

    RTL albums and any text containing Hebrew align to the end (the right edge).
    Pure English text in an LTR album aligns to the start.
    """
    if direction is FlowDirection.RTL or contains_hebrew(text):
        return "end"
    return "start"
