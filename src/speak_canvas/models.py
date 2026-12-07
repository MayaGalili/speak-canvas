"""Shared data types for SpeakCanvas.

All types are plain, immutable dataclasses. Validation of constrained fields follows
specs/001-photo-album-builder/data-model.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

# Tunable defaults (see research.md).
BLUR_THRESHOLD = 100.0
HASH_DISTANCE = 6
UPLOAD_SIZE_CAP_BYTES = 25 * 1024 * 1024
ASPECT_WARNING_TOLERANCE = 0.02

MIN_FONT_SIZE = 10
MAX_FONT_SIZE = 72
DEFAULT_FONT_SIZE = 18
MIN_PHOTOS_PER_PAGE = 1
MAX_PHOTOS_PER_PAGE = 3
DEFAULT_PHOTOS_PER_PAGE = 2

# Links that help the user get a base design without spending Canva AI credits.
BASE_DESIGN_LINKS: tuple[tuple[str, str], ...] = (
    (
        "Create blank Square 21x21 cm canvas in Canva",
        "https://www.canva.com/design/new?width=2480&height=2480&units=px",
    ),
    (
        "Create blank Landscape A4 canvas in Canva",
        "https://www.canva.com/design/new?width=3508&height=2480&units=px",
    ),
    (
        "Browse Canva Photo Book templates",
        "https://www.canva.com/templates/?query=photo+book",
    ),
)

_DESIGN_ID_PATTERN = re.compile(r"D[A-Za-z0-9_-]{6,}")
_DESIGN_URL_PATTERN = re.compile(r"canva\.com/design/(D[A-Za-z0-9_-]{6,})(?:[/?#]|$)")


def parse_design_id(text: str | None) -> str | None:
    """Extract a Canva design id from a bare id or a canva.com/design/<id>/... URL.

    Returns None for blank input and raises ValueError for anything else unrecognized.
    """
    value = (text or "").strip()
    if not value:
        return None
    if _DESIGN_ID_PATTERN.fullmatch(value):
        return value
    match = _DESIGN_URL_PATTERN.search(value)
    if match:
        return match.group(1)
    raise ValueError(
        "That does not look like a Canva design link or ID. Paste a link like "
        "https://www.canva.com/design/D.../edit, or leave the field empty."
    )


class PhotoStatus(StrEnum):
    KEEPER = "keeper"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"
    SKIPPED = "skipped"


class RejectReason(StrEnum):
    BLURRY = "blurry"
    DUPLICATE = "duplicate"
    UNREADABLE = "unreadable"
    UNSUPPORTED = "unsupported"
    USER_EXCLUDED = "user_excluded"
    NOT_SELECTED = "not_selected"


class TimestampSource(StrEnum):
    EXIF = "exif"
    FILE_MTIME = "file_mtime"


class FlowDirection(StrEnum):
    RTL = "rtl"
    LTR = "ltr"


class AlbumSize(StrEnum):
    SQUARE_21 = "square_21"
    LANDSCAPE_A4 = "landscape_a4"
    PORTRAIT_A4 = "portrait_a4"

    @property
    def label(self) -> str:
        return _ALBUM_SIZE_INFO[self][0]

    @property
    def description(self) -> str:
        """Size in words, used in the create-design brief."""
        return _ALBUM_SIZE_INFO[self][1]

    @property
    def canva_format(self) -> str | None:
        """Optional named `format` for create-design; None means describe it in the brief."""
        return _ALBUM_SIZE_INFO[self][2]

    @property
    def aspect_ratio(self) -> float:
        """Requested width divided by height."""
        return _ALBUM_SIZE_INFO[self][3]


_ALBUM_SIZE_INFO: dict[AlbumSize, tuple[str, str, str | None, float]] = {
    AlbumSize.SQUARE_21: ("Square 21x21 cm", "square 21 x 21 cm", None, 1.0),
    AlbumSize.LANDSCAPE_A4: (
        "Landscape A4",
        "landscape A4 (297 x 210 mm)",
        "Flyer (Landscape A4)",
        297 / 210,
    ),
    AlbumSize.PORTRAIT_A4: (
        "Portrait A4",
        "portrait A4 (210 x 297 mm)",
        "Flyer (Portrait A4)",
        210 / 297,
    ),
}


class StylePreset(StrEnum):
    MINIMALIST = "minimalist"
    WARM_TRAVEL = "warm_travel"
    CLASSIC_FAMILY = "classic_family"
    VIBRANT = "vibrant"

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").title()


class FontChoice(StrEnum):
    ASSISTANT = "Assistant"
    HEEBO = "Heebo"
    RUBIK = "Rubik"
    ALEF = "Alef"


@dataclass(frozen=True, slots=True)
class PhotoRecord:
    path: Path
    captured_at: datetime
    timestamp_source: TimestampSource
    width: int
    height: int
    blur_score: float = 0.0
    is_blurry: bool = False
    phash: str = ""
    duplicate_group: int | None = None
    face_count: int = 0
    status: PhotoStatus = PhotoStatus.KEEPER
    reason: RejectReason | None = None
    caption: str = ""

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Photo width and height must be positive.")
        if self.status is PhotoStatus.KEEPER and self.reason is not None:
            raise ValueError("A keeper must not have a reject reason.")

    @property
    def sort_key(self) -> tuple[datetime, str]:
        return (self.captured_at, self.path.name)


@dataclass(frozen=True, slots=True)
class SkippedFile:
    path: Path
    reason: RejectReason


@dataclass(frozen=True, slots=True)
class DuplicateGroup:
    group_id: int
    members: tuple[Path, ...]
    best: Path


@dataclass(frozen=True, slots=True)
class ScanRequest:
    folder: Path
    target_count: int | None = None

    def __post_init__(self) -> None:
        if self.target_count is not None and self.target_count < 1:
            raise ValueError("The target photo count must be a whole number of at least 1.")


@dataclass(frozen=True, slots=True)
class ScanResult:
    folder: Path
    photos: tuple[PhotoRecord, ...]
    skipped: tuple[SkippedFile, ...] = ()
    groups: tuple[DuplicateGroup, ...] = ()
    requested_count: int | None = None
    available_count: int = 0
    thumbnail_dir: Path | None = None

    @property
    def keepers(self) -> tuple[PhotoRecord, ...]:
        return tuple(p for p in self.photos if p.status is PhotoStatus.KEEPER)

    @property
    def candidates(self) -> tuple[PhotoRecord, ...]:
        return tuple(p for p in self.photos if p.status is not PhotoStatus.KEEPER)


@dataclass(frozen=True, slots=True)
class AlbumSettings:
    name: str
    direction: FlowDirection = FlowDirection.RTL
    style: StylePreset = StylePreset.MINIMALIST
    font: FontChoice = FontChoice.ASSISTANT
    base_font_size: int = DEFAULT_FONT_SIZE
    photos_per_page: int = DEFAULT_PHOTOS_PER_PAGE
    album_size: AlbumSize = AlbumSize.SQUARE_21
    base_design_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_design_id", parse_design_id(self.base_design_id))
        if not self.name.strip():
            raise ValueError("The album name is required.")
        if not MIN_FONT_SIZE <= self.base_font_size <= MAX_FONT_SIZE:
            raise ValueError(f"Base font size must be {MIN_FONT_SIZE} to {MAX_FONT_SIZE}.")
        if not MIN_PHOTOS_PER_PAGE <= self.photos_per_page <= MAX_PHOTOS_PER_PAGE:
            raise ValueError(
                f"Photos per page must be {MIN_PHOTOS_PER_PAGE} to {MAX_PHOTOS_PER_PAGE}."
            )


@dataclass(frozen=True, slots=True)
class ApprovedPhoto:
    """A photo the user approved for upload, with the size needed for layout."""

    path: Path
    width: int
    height: int
    caption: str = ""


@dataclass(frozen=True, slots=True)
class Box:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def overlaps(self, other: Box) -> bool:
        return not (
            self.right <= other.x
            or other.right <= self.x
            or self.bottom <= other.y
            or other.bottom <= self.y
        )


@dataclass(frozen=True, slots=True)
class CaptionPlacement:
    text: str
    box: Box
    align: Literal["start", "end"]
    font_size: int


@dataclass(frozen=True, slots=True)
class PhotoPlacement:
    photo_path: Path
    box: Box
    caption: CaptionPlacement | None = None


@dataclass(frozen=True, slots=True)
class TitlePlacement:
    text: str
    box: Box
    align: Literal["start", "end", "center"]
    font_size: int


@dataclass(frozen=True, slots=True)
class PageLayout:
    page_number: int
    placements: tuple[PhotoPlacement, ...] = ()
    title: TitlePlacement | None = None
    background_color: str = "#FFFFFF"


@dataclass(frozen=True, slots=True)
class AlbumLayout:
    pages: tuple[PageLayout, ...]
    page_width: int
    page_height: int


@dataclass(frozen=True, slots=True)
class CanvaConnection:
    state: Literal["connected", "not_connected", "expired"]
    token_path: Path = Path(".canva_mcp_tokens.json")


@dataclass(frozen=True, slots=True)
class GeneratedAlbum:
    design_id: str
    edit_url: str
    uploaded_count: int
    page_count: int
    warnings: tuple[str, ...] = field(default_factory=tuple)


GenerationStep = Literal["create_design", "upload_photos", "layout_pages", "commit"]


@dataclass(frozen=True, slots=True)
class GenerationProgress:
    step: GenerationStep
    done: int
    total: int
    message: str = ""


class GenerationError(Exception):
    """A failed generation step. Never carries tokens or URLs."""

    def __init__(self, step: GenerationStep, message: str, retryable: bool = True) -> None:
        super().__init__(f"{step}: {message}")
        self.step = step
        self.message = message
        self.retryable = retryable


class ReconnectRequired(Exception):
    """Canva access expired or was revoked; the user must connect again."""
