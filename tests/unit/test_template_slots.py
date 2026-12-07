"""Filling a template's existing image frames instead of laying pages out from scratch."""

from types import SimpleNamespace
from typing import Any

import pytest

from speak_canvas.canva_client import TemplateElement, order_slots
from speak_canvas.models import AlbumSettings, FlowDirection
from tests.unit.test_canva_client_generate import (
    FakeSession,
    fake_file_bytes,
    generate,
    photos,
    reply,
)

__all__ = ["fake_file_bytes"]  # autouse fixture that stands in for reading photo bytes

BASE = "DTEMPLATE01"


def image(locator: str, top: int, left: int) -> dict[str, Any]:
    return {
        "locator_id": locator,
        "type": "image",
        "top": top,
        "left": left,
        "width": 300,
        "height": 300,
    }


def title(text: str = "Your title here") -> dict[str, Any]:
    return {"locator_id": "TITLE", "type": "text", "text": text, "top": 40, "left": 50}


def small_text() -> dict[str, Any]:
    return {"locator_id": "SMALL", "type": "text", "text": "Subtitle", "top": 600, "left": 50}


def page(*elements: dict[str, Any]) -> list[dict[str, Any]]:
    return list(elements)


class TemplateSession(FakeSession):
    """FakeSession whose design already has pages with elements (a Canva template)."""

    def __init__(self, template: list[list[dict[str, Any]]]) -> None:
        super().__init__()
        self.template = template

    async def _read_design(self, args: dict[str, Any]) -> SimpleNamespace:
        count = len(self.template) + self.pages_added
        pages = []
        for index in range(count):
            elements = list(self.template[index]) if index < len(self.template) else []
            pages.append(
                {
                    "id": f"P{index + 1}",
                    "dimensions": {"width": 794, "height": 794},
                    "elements": elements,
                }
            )
        data: dict[str, Any] = {
            "design_metadata": {"urls": {"edit_url": "https://canva.example/design/D/edit"}},
            "design_content": {"pages": pages},
        }
        if args.get("open_transaction"):
            data["transaction"] = {"transaction_id": "TX1"}
        return reply(data)


def ops_of(session: FakeSession, kind: str) -> list[dict[str, Any]]:
    return [
        op for e in session.named("edit-design") for op in e["operations"] if op["type"] == kind
    ]


def template_settings(**kwargs: Any) -> AlbumSettings:
    return AlbumSettings(name="אוסטרליה 2026", base_design_id=BASE, **kwargs)


TWO_PAGES = [
    page(title(), small_text(), image("A", 200, 500), image("B", 200, 100)),
    page(image("C", 100, 100), image("D", 100, 500)),
]


async def test_photos_fill_existing_frames_right_to_left_without_deleting_them() -> None:
    session = TemplateSession(TWO_PAGES)
    result = await generate(session, template_settings(), photos(3))

    fills = ops_of(session, "update_fill")
    # RTL: page 1 right frame first, then its left frame; page 2 right frame next.
    assert [f["locator_id"] for f in fills] == ["A", "B", "D"]
    assert [f["asset_id"] for f in fills] == ["A1", "A2", "A3"]
    assert all(f["asset_type"] == "image" and f["alt_text"] for f in fills)
    # Existing frames are reused: nothing is inserted from scratch and no page is added.
    assert not ops_of(session, "insert_fill") and not ops_of(session, "add_page")
    # Only the one unused frame is deleted.
    assert [d["locator_id"] for d in ops_of(session, "delete_element")] == ["C"]
    assert result.page_count == 2 and session.committed


async def test_ltr_fills_left_to_right() -> None:
    session = TemplateSession(TWO_PAGES)
    await generate(session, template_settings(direction=FlowDirection.LTR), photos(3))
    assert [f["locator_id"] for f in ops_of(session, "update_fill")] == ["B", "A", "C"]


async def test_title_text_is_replaced_not_added() -> None:
    session = TemplateSession(TWO_PAGES)
    await generate(session, template_settings(), photos(2))
    replaced = ops_of(session, "replace_text")
    assert len(replaced) == 1 and replaced[0]["locator_id"] == "TITLE"
    assert replaced[0]["text"] == "‏אוסטרליה 2026"
    assert not ops_of(session, "add_text")
    aligned = [
        op
        for op in ops_of(session, "format_text")
        if op["locator_id"] == "TITLE" and op["formatting"] == {"text_align": "end"}
    ]
    assert len(aligned) == 1
    assert ops_of(session, "update_title")[0]["title"] == "אוסטרליה 2026"


async def test_english_title_is_not_realigned() -> None:
    session = TemplateSession(TWO_PAGES)
    await generate(
        session,
        AlbumSettings(name="Trip", base_design_id=BASE, direction=FlowDirection.LTR),
        photos(2, hebrew=False),
    )
    assert ops_of(session, "replace_text")[0]["text"] == "Trip"
    assert not ops_of(session, "format_text")


async def test_unused_trailing_pages_are_emptied_since_pages_cannot_be_deleted() -> None:
    template = [
        *TWO_PAGES,
        page(image("E", 100, 100), {"locator_id": "CAP", "type": "text", "text": "x"}),
    ]
    session = TemplateSession(template)
    result = await generate(session, template_settings(), photos(2))
    deleted = {d["locator_id"] for d in ops_of(session, "delete_element")}
    # Pages 2 and 3 hold no photo, so every element on them is deleted; page 1 is untouched.
    assert deleted == {"C", "D", "E", "CAP"}
    assert any("cannot remove pages" in w for w in result.warnings)
    assert result.page_count == 3


async def test_extra_photos_continue_on_new_pages() -> None:
    session = TemplateSession(TWO_PAGES)
    result = await generate(
        session, template_settings(direction=FlowDirection.LTR, photos_per_page=2), photos(6)
    )
    assert len(ops_of(session, "update_fill")) == 4
    assert not ops_of(session, "delete_element")
    adds = ops_of(session, "add_page")
    assert len(adds) == 1 and (adds[0]["width"], adds[0]["height"]) == (794, 794)
    inserts = ops_of(session, "insert_fill")
    assert len(inserts) == 2 and {i["page_id"] for i in inserts} == {"P3"}
    assert result.page_count == 3 and result.uploaded_count == 6 and session.committed


async def test_design_without_image_frames_uses_the_blank_layout() -> None:
    session = TemplateSession([page(title())])
    await generate(session, template_settings(), photos(2))
    assert not ops_of(session, "update_fill") and not ops_of(session, "replace_text")
    assert ops_of(session, "insert_fill") and ops_of(session, "add_text")


async def test_captions_are_reported_when_template_frames_are_used() -> None:
    session = TemplateSession(TWO_PAGES)
    result = await generate(session, template_settings(), photos(2, hebrew=True))
    assert any("Captions were not added" in w for w in result.warnings)


def test_order_slots_is_row_major_and_direction_aware() -> None:
    def slot(page_index: int, locator: str, top: float, left: float) -> TemplateElement:
        return TemplateElement(page_index, f"P{page_index}", locator, top, left, 100, 100)

    slots = [
        slot(1, "c", 300, 50),
        slot(1, "b", 105, 10),
        slot(1, "a", 100, 200),
        slot(2, "d", 0, 0),
    ]
    assert [s.locator_id for s in order_slots(slots, FlowDirection.RTL)] == ["a", "b", "c", "d"]
    assert [s.locator_id for s in order_slots(slots, FlowDirection.LTR)] == ["b", "a", "c", "d"]


@pytest.mark.parametrize("count", [1, 4])
async def test_every_edit_uses_the_open_transaction(count: int) -> None:
    session = TemplateSession(TWO_PAGES)
    await generate(session, template_settings(), photos(count))
    assert all(e["transaction_id"] == "TX1" for e in session.named("edit-design"))
