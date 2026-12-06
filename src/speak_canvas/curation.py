"""Pure curation helpers: include, exclude, captions, page counts, and readiness checks."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from speak_canvas.models import (
    AlbumSettings,
    ApprovedPhoto,
    CanvaConnection,
    PhotoRecord,
    PhotoStatus,
    RejectReason,
    ScanResult,
)


def _update(scan: ScanResult, path: Path, **changes: object) -> ScanResult:
    found = False
    photos: list[PhotoRecord] = []
    for photo in scan.photos:
        if photo.path == path:
            found = True
            photo = replace(photo, **changes)  # type: ignore[arg-type]
        photos.append(photo)
    if not found:
        raise KeyError(f"Photo not in scan result: {path}")
    return replace(scan, photos=tuple(sorted(photos, key=lambda p: p.sort_key)))


def include_photo(scan: ScanResult, path: Path) -> ScanResult:
    """Move a rejected or duplicate photo into the keepers (kept in chronological order)."""
    return _update(scan, path, status=PhotoStatus.KEEPER, reason=None)


def exclude_photo(scan: ScanResult, path: Path) -> ScanResult:
    """Move a keeper out of the album."""
    return _update(scan, path, status=PhotoStatus.REJECTED, reason=RejectReason.USER_EXCLUDED)


def set_caption(scan: ScanResult, path: Path, caption: str) -> ScanResult:
    """Store a caption exactly as typed."""
    return _update(scan, path, caption=caption)


def expected_pages(photo_count: int, photos_per_page: int) -> int:
    """Pages needed for the photos, plus the title page when there is at least one photo."""
    if photo_count <= 0:
        return 0
    return math.ceil(photo_count / photos_per_page) + 1


def approved_photos(scan: ScanResult) -> tuple[ApprovedPhoto, ...]:
    """The keepers as ApprovedPhoto records, in chronological order."""
    return tuple(
        ApprovedPhoto(p.path, p.width, p.height, p.caption)
        for p in sorted(scan.keepers, key=lambda p: p.sort_key)
    )


def validate_for_generation(
    scan: ScanResult | None,
    settings_name: str,
    connection: CanvaConnection,
) -> list[str]:
    """Human-readable list of what is still missing before an album can be created."""
    missing: list[str] = []
    if connection.state != "connected":
        missing.append("Connect your Canva account.")
    if scan is None or not scan.keepers:
        missing.append("Select at least one photo to include.")
    if not settings_name.strip():
        missing.append("Enter an album name.")
    return missing


def settings_or_error(**values: object) -> tuple[AlbumSettings | None, str]:
    """Build AlbumSettings, returning a friendly error message instead of raising."""
    try:
        return AlbumSettings(**values), ""  # type: ignore[arg-type]
    except (ValueError, TypeError) as error:
        return None, str(error)


def keeper_paths(photos: Sequence[PhotoRecord]) -> list[Path]:
    return [p.path for p in photos if p.status is PhotoStatus.KEEPER]
