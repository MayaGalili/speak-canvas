from datetime import datetime, timedelta
from pathlib import Path

import pytest

from speak_canvas.curation import (
    approved_photos,
    exclude_photo,
    expected_pages,
    include_photo,
    set_caption,
    settings_or_error,
    validate_for_generation,
)
from speak_canvas.models import (
    CanvaConnection,
    PhotoRecord,
    PhotoStatus,
    RejectReason,
    ScanResult,
    TimestampSource,
)

T0 = datetime(2026, 1, 1)


def _scan() -> ScanResult:
    def photo(
        name: str, minute: int, status: PhotoStatus, reason: RejectReason | None
    ) -> PhotoRecord:
        return PhotoRecord(
            Path(name),
            T0 + timedelta(minutes=minute),
            TimestampSource.EXIF,
            10,
            10,
            status=status,
            reason=reason,
        )

    return ScanResult(
        folder=Path("."),
        photos=(
            photo("a.jpg", 0, PhotoStatus.KEEPER, None),
            photo("b.jpg", 1, PhotoStatus.DUPLICATE, RejectReason.DUPLICATE),
            photo("c.jpg", 2, PhotoStatus.KEEPER, None),
        ),
    )


def test_include_keeps_chronological_order() -> None:
    scan = include_photo(_scan(), Path("b.jpg"))
    assert [p.path.name for p in scan.keepers] == ["a.jpg", "b.jpg", "c.jpg"]
    assert scan.keepers[1].reason is None


def test_exclude_sets_user_excluded() -> None:
    scan = exclude_photo(_scan(), Path("a.jpg"))
    excluded = next(p for p in scan.photos if p.path.name == "a.jpg")
    assert excluded.status is PhotoStatus.REJECTED and excluded.reason is RejectReason.USER_EXCLUDED
    assert [p.path.name for p in scan.keepers] == ["c.jpg"]


def test_caption_is_stored_verbatim() -> None:
    text = "  אוסטרליה 2026 - יום 3  "
    scan = set_caption(_scan(), Path("a.jpg"), text)
    assert next(p for p in scan.photos if p.path.name == "a.jpg").caption == text


def test_unknown_photo_raises() -> None:
    with pytest.raises(KeyError):
        include_photo(_scan(), Path("zzz.jpg"))


@pytest.mark.parametrize(
    ("count", "per_page", "pages"), [(0, 2, 0), (1, 1, 2), (5, 2, 4), (6, 3, 3)]
)
def test_expected_pages_includes_title_page(count: int, per_page: int, pages: int) -> None:
    assert expected_pages(count, per_page) == pages


def test_approved_photos_follow_keepers() -> None:
    assert [p.path.name for p in approved_photos(_scan())] == ["a.jpg", "c.jpg"]


def test_validate_reports_each_missing_item() -> None:
    nothing = validate_for_generation(None, "", CanvaConnection("not_connected"))
    assert len(nothing) == 3
    ready = validate_for_generation(_scan(), "Album", CanvaConnection("connected"))
    assert ready == []


def test_settings_or_error_is_friendly() -> None:
    settings, error = settings_or_error(name="")
    assert settings is None and "album name" in error.lower()
    settings, error = settings_or_error(name="ok")
    assert settings is not None and error == ""
