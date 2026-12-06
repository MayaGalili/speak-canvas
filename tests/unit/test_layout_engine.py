import random
from pathlib import Path

import pytest

from speak_canvas.layout_engine import build_layout
from speak_canvas.models import (
    AlbumLayout,
    AlbumSettings,
    ApprovedPhoto,
    Box,
    FlowDirection,
    PageLayout,
)
from speak_canvas.rtl_text import RLM

PAGES = [(794, 794), (1123, 794), (794, 1123)]


def _photos(count: int, *, captions: bool = False, seed: int = 1) -> list[ApprovedPhoto]:
    rng = random.Random(seed)
    sizes = [(4000, 3000), (3000, 4000), (3000, 3000), (1600, 900)]
    return [
        ApprovedPhoto(
            Path(f"p{i:03d}.jpg"), *rng.choice(sizes), caption=f"Day {i}" if captions else ""
        )
        for i in range(count)
    ]


def _boxes(page: PageLayout) -> list[Box]:
    boxes: list[Box] = []
    for placement in page.placements:
        boxes.append(placement.box)
        if placement.caption:
            boxes.append(placement.caption.box)
    return boxes


def _assert_invariants(layout: AlbumLayout, photos: list[ApprovedPhoto], per_page: int) -> None:
    ordered = [pl.photo_path for page in layout.pages for pl in page.placements]
    assert ordered == [p.path for p in photos]
    sizes = {p.path: p for p in photos}
    for page in layout.pages:
        assert len(page.placements) <= per_page
        boxes = _boxes(page)
        for index, box in enumerate(boxes):
            assert box.x >= 0 and box.y >= 0
            assert box.right <= layout.page_width and box.bottom <= layout.page_height
            for other in boxes[index + 1 :]:
                assert not box.overlaps(other)
        for placement in page.placements:
            photo = sizes[placement.photo_path]
            expected = photo.width / photo.height
            actual = placement.box.width / placement.box.height
            # Within one pixel of rounding.
            assert abs(placement.box.width - placement.box.height * expected) <= 1.5
            assert actual > 0


@pytest.mark.parametrize("page_size", PAGES)
@pytest.mark.parametrize("per_page", [1, 2, 3])
@pytest.mark.parametrize("direction", list(FlowDirection))
def test_invariants(page_size: tuple[int, int], per_page: int, direction: FlowDirection) -> None:
    photos = _photos(7, captions=True)
    settings = AlbumSettings(name="Album", direction=direction, photos_per_page=per_page)
    layout = build_layout(photos, settings, *page_size)
    _assert_invariants(layout, photos, per_page)
    assert layout.pages[0].title is not None and layout.pages[0].page_number == 1
    assert [p.page_number for p in layout.pages] == list(range(1, len(layout.pages) + 1))


def test_golden_single_photo_ltr() -> None:
    photos = [ApprovedPhoto(Path("a.jpg"), 4000, 3000)]
    settings = AlbumSettings(name="A", direction=FlowDirection.LTR, photos_per_page=1)
    layout = build_layout(photos, settings, 800, 800)
    # margin = round(800 * 0.06) = 48; content is 704 x 704; 4:3 photo is width-bound.
    assert layout.pages[1].placements[0].box == Box(48, 48 + (704 - 528) // 2, 704, 528)


def test_golden_two_photos_landscape_page() -> None:
    photos = [ApprovedPhoto(Path(f"{i}.jpg"), 1000, 1000) for i in range(2)]
    settings = AlbumSettings(name="A", direction=FlowDirection.LTR, photos_per_page=2)
    layout = build_layout(photos, settings, 1000, 600)
    first, second = (p.box for p in layout.pages[1].placements)
    # margin 36, gutter 18, content 928 x 528, cells (928 - 18) // 2 = 455 wide.
    assert first == Box(36 + (455 - 455) // 2, 36 + (528 - 455) // 2, 455, 455)
    assert second.x > first.x


def test_rtl_mirrors_ltr_exactly() -> None:
    photos = _photos(5, captions=True)
    ltr = build_layout(
        photos, AlbumSettings(name="A", direction=FlowDirection.LTR, photos_per_page=3), 1123, 794
    )
    rtl = build_layout(
        photos, AlbumSettings(name="A", direction=FlowDirection.RTL, photos_per_page=3), 1123, 794
    )
    for page_l, page_r in zip(ltr.pages[1:], rtl.pages[1:], strict=True):
        for pl, pr in zip(page_l.placements, page_r.placements, strict=True):
            assert pr.box == Box(1123 - pl.box.right, pl.box.y, pl.box.width, pl.box.height)


def test_rtl_first_photo_starts_on_the_right() -> None:
    photos = [ApprovedPhoto(Path(f"{i}.jpg"), 1000, 1000) for i in range(2)]
    layout = build_layout(photos, AlbumSettings(name="A", photos_per_page=2), 1123, 794)
    first, second = (p.box for p in layout.pages[1].placements)
    assert first.x > second.x


def test_last_page_holds_remainder() -> None:
    layout = build_layout(_photos(5), AlbumSettings(name="A", photos_per_page=2), 794, 794)
    counts = [len(p.placements) for p in layout.pages[1:]]
    assert counts == [2, 2, 1]


def test_hebrew_captions_and_title_are_prepared() -> None:
    photos = [ApprovedPhoto(Path("a.jpg"), 4000, 3000, caption="אוסטרליה 2026 - יום 3")]
    layout = build_layout(photos, AlbumSettings(name="אוסטרליה 2026"), 794, 794)
    caption = layout.pages[1].placements[0].caption
    assert caption is not None
    assert caption.text.startswith(RLM) and caption.align == "end"
    assert layout.pages[0].title is not None
    assert layout.pages[0].title.text.startswith(RLM)


def test_english_caption_in_ltr_album_aligns_to_start() -> None:
    photos = [ApprovedPhoto(Path("a.jpg"), 4000, 3000, caption="Beach day")]
    settings = AlbumSettings(name="Trip", direction=FlowDirection.LTR)
    caption = build_layout(photos, settings, 794, 794).pages[1].placements[0].caption
    assert caption is not None and caption.align == "start" and caption.text == "Beach day"


def test_layout_is_deterministic() -> None:
    photos = _photos(11, captions=True)
    settings = AlbumSettings(name="A", photos_per_page=3)
    assert build_layout(photos, settings, 794, 1123) == build_layout(photos, settings, 794, 1123)


def test_layout_depends_only_on_page_size() -> None:
    photos = _photos(4)
    settings = AlbumSettings(name="A", photos_per_page=2)
    for width, height in PAGES:
        layout = build_layout(photos, settings, width, height)
        assert layout.page_width == width and layout.page_height == height


def test_no_photos_gives_only_the_title_page() -> None:
    layout = build_layout([], AlbumSettings(name="A"), 794, 794)
    assert len(layout.pages) == 1


def test_invalid_page_size_rejected() -> None:
    with pytest.raises(ValueError):
        build_layout([], AlbumSettings(name="A"), 0, 794)
