"""Pure, deterministic page layout math.

Turns approved photos and album settings into exact integer pixel boxes. No I/O, no randomness,
no dependency on Canva: the page size is an input (read back from `read-design`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from speak_canvas.models import (
    AlbumLayout,
    AlbumSettings,
    ApprovedPhoto,
    Box,
    CaptionPlacement,
    FlowDirection,
    PageLayout,
    PhotoPlacement,
    StylePreset,
    TitlePlacement,
)
from speak_canvas.rtl_text import align_for, prepare_text


@dataclass(frozen=True, slots=True)
class StyleSpec:
    background: str
    text_color: str
    margin_ratio: float
    gutter_ratio: float
    brief: str


STYLE_SPECS: dict[StylePreset, StyleSpec] = {
    StylePreset.MINIMALIST: StyleSpec(
        "#FFFFFF", "#222222", 0.06, 0.03, "minimalist, clean white background, lots of space"
    ),
    StylePreset.WARM_TRAVEL: StyleSpec(
        "#FFF4E5", "#5B3A29", 0.06, 0.03, "warm travel journal, sandy cream tones, cozy feel"
    ),
    StylePreset.CLASSIC_FAMILY: StyleSpec(
        "#F7F3EC", "#3A3A3A", 0.07, 0.035, "classic family album, soft ivory, timeless look"
    ),
    StylePreset.VIBRANT: StyleSpec(
        "#FFF8CC", "#1F2933", 0.05, 0.025, "vibrant, cheerful, colorful and energetic"
    ),
}


def _split(total: int, parts: int, gap: int) -> list[tuple[int, int]]:
    """Split a length into `parts` (offset, size) pieces; the remainder goes to the last."""
    size = (total - gap * (parts - 1)) // parts
    pieces = [(i * (size + gap), size) for i in range(parts)]
    last_offset = pieces[-1][0]
    pieces[-1] = (last_offset, total - last_offset)
    return pieces


def _cells(area: Box, count: int, gutter: int) -> list[Box]:
    """Cells for `count` photos in left-to-right, top-to-bottom reading order."""
    landscape = area.width >= area.height
    if count == 1:
        return [area]
    if count == 2:
        if landscape:
            return [
                Box(area.x + o, area.y, s, area.height) for o, s in _split(area.width, 2, gutter)
            ]
        return [Box(area.x, area.y + o, area.width, s) for o, s in _split(area.height, 2, gutter)]
    # Three photos: one large cell followed by two smaller ones.
    if landscape:
        (lx, lw), (rx, rw) = _split_weighted(area.width, 0.6, gutter)
        top = _split(area.height, 2, gutter)
        return [
            Box(area.x + lx, area.y, lw, area.height),
            Box(area.x + rx, area.y + top[0][0], rw, top[0][1]),
            Box(area.x + rx, area.y + top[1][0], rw, top[1][1]),
        ]
    (ty, th), (by, bh) = _split_weighted(area.height, 0.55, gutter)
    bottom = _split(area.width, 2, gutter)
    return [
        Box(area.x, area.y + ty, area.width, th),
        Box(area.x + bottom[0][0], area.y + by, bottom[0][1], bh),
        Box(area.x + bottom[1][0], area.y + by, bottom[1][1], bh),
    ]


def _split_weighted(total: int, first_ratio: float, gap: int) -> list[tuple[int, int]]:
    first = round((total - gap) * first_ratio)
    return [(0, first), (first + gap, total - first - gap)]


def _fit(cell: Box, width: int, height: int) -> Box:
    """Largest box with the photo's proportions that fits the cell, centered (never cropped)."""
    if cell.width * height <= cell.height * width:  # width-bound
        fit_w = cell.width
        fit_h = max(1, min(cell.height, round(cell.width * height / width)))
    else:
        fit_h = cell.height
        fit_w = max(1, min(cell.width, round(cell.height * width / height)))
    return Box(
        cell.x + (cell.width - fit_w) // 2,
        cell.y + (cell.height - fit_h) // 2,
        fit_w,
        fit_h,
    )


def _mirror(box: Box, page_width: int) -> Box:
    return Box(page_width - box.right, box.y, box.width, box.height)


def build_layout(
    photos: Sequence[ApprovedPhoto],
    settings: AlbumSettings,
    page_width: int,
    page_height: int,
) -> AlbumLayout:
    """Compute the title page and photo pages for an album.

    Page 1 is the title page; photo pages follow in chronological (input) order. For RTL
    albums every box is mirrored horizontally so the first photo sits on the right.
    """
    if page_width <= 0 or page_height <= 0:
        raise ValueError("Page dimensions must be positive.")
    style = STYLE_SPECS[settings.style]
    rtl = settings.direction is FlowDirection.RTL
    short_edge = min(page_width, page_height)
    margin = round(short_edge * style.margin_ratio)
    gutter = round(short_edge * style.gutter_ratio)
    font_size = settings.base_font_size
    caption_height = round(font_size * 1.8)

    content = Box(margin, margin, page_width - 2 * margin, page_height - 2 * margin)

    title_text = prepare_text(settings.name)
    title_size = font_size * 2
    title_box = Box(
        content.x, content.y + content.height // 3, content.width, round(title_size * 2)
    )
    pages: list[PageLayout] = [
        PageLayout(
            page_number=1,
            title=TitlePlacement(title_text, title_box, "center", title_size),
            background_color=style.background,
        )
    ]

    per_page = settings.photos_per_page
    for page_index in range(math.ceil(len(photos) / per_page)):
        chunk = photos[page_index * per_page : (page_index + 1) * per_page]
        placements: list[PhotoPlacement] = []
        for photo, cell in zip(chunk, _cells(content, len(chunk), gutter), strict=True):
            has_caption = bool(photo.caption.strip())
            photo_area = cell
            caption_box: Box | None = None
            if has_caption and cell.height > caption_height * 2:
                photo_area = Box(
                    cell.x, cell.y, cell.width, cell.height - caption_height - gutter // 2
                )
            photo_box = _fit(photo_area, photo.width, photo.height)
            caption: CaptionPlacement | None = None
            if has_caption and photo_area is not cell:
                caption_box = Box(
                    photo_box.x, photo_box.bottom + gutter // 2, photo_box.width, caption_height
                )
                text = prepare_text(photo.caption)
                caption = CaptionPlacement(
                    text=text,
                    box=_mirror(caption_box, page_width) if rtl else caption_box,
                    align=align_for(settings.direction, photo.caption),
                    font_size=font_size,
                )
            placements.append(
                PhotoPlacement(
                    photo_path=photo.path,
                    box=_mirror(photo_box, page_width) if rtl else photo_box,
                    caption=caption,
                )
            )
        pages.append(
            PageLayout(
                page_number=page_index + 2,
                placements=tuple(placements),
                background_color=style.background,
            )
        )
    return AlbumLayout(pages=tuple(pages), page_width=page_width, page_height=page_height)
