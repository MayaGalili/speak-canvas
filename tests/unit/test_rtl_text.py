from speak_canvas.models import FlowDirection
from speak_canvas.rtl_text import RLM, align_for, contains_hebrew, prepare_text


def test_contains_hebrew() -> None:
    assert contains_hebrew("אוסטרליה")
    assert contains_hebrew("Trip אוסטרליה 2026")
    assert not contains_hebrew("Australia 2026")
    assert not contains_hebrew("")


def test_prepare_text_hebrew_only() -> None:
    assert prepare_text("אוסטרליה") == RLM + "אוסטרליה"


def test_prepare_text_mixed_hebrew_and_digits() -> None:
    text = "אוסטרליה 2026 - יום 3"
    assert prepare_text(text) == RLM + text


def test_prepare_text_english_is_untouched() -> None:
    assert prepare_text("Day 3 at the beach") == "Day 3 at the beach"


def test_prepare_text_is_idempotent() -> None:
    once = prepare_text("שלום")
    assert prepare_text(once) == once
    assert once.count(RLM) == 1


def test_prepare_text_empty() -> None:
    assert prepare_text("") == ""


def test_alignment() -> None:
    assert align_for(FlowDirection.RTL, "Day 3") == "end"
    assert align_for(FlowDirection.RTL, "שלום") == "end"
    assert align_for(FlowDirection.LTR, "Day 3") == "start"
    assert align_for(FlowDirection.LTR, "שלום") == "end"
