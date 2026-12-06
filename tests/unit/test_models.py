from datetime import datetime
from pathlib import Path

import pytest

from speak_canvas.models import (
    AlbumSettings,
    AlbumSize,
    FlowDirection,
    PhotoRecord,
    PhotoStatus,
    RejectReason,
    ScanRequest,
    TimestampSource,
)


def _photo(**overrides: object) -> PhotoRecord:
    values: dict[str, object] = {
        "path": Path("a.jpg"),
        "captured_at": datetime(2026, 1, 1),
        "timestamp_source": TimestampSource.EXIF,
        "width": 10,
        "height": 10,
    }
    values.update(overrides)
    return PhotoRecord(**values)  # type: ignore[arg-type]


def test_settings_defaults() -> None:
    settings = AlbumSettings(name="אוסטרליה 2026")
    assert settings.direction is FlowDirection.RTL
    assert settings.album_size is AlbumSize.SQUARE_21
    assert settings.photos_per_page == 2


@pytest.mark.parametrize("name", ["", "   "])
def test_settings_require_name(name: str) -> None:
    with pytest.raises(ValueError):
        AlbumSettings(name=name)


@pytest.mark.parametrize("per_page", [0, 4])
def test_settings_photos_per_page_range(per_page: int) -> None:
    with pytest.raises(ValueError):
        AlbumSettings(name="x", photos_per_page=per_page)


@pytest.mark.parametrize("size", [9, 73])
def test_settings_font_size_range(size: int) -> None:
    with pytest.raises(ValueError):
        AlbumSettings(name="x", base_font_size=size)


@pytest.mark.parametrize("target", [0, -3])
def test_scan_request_target_minimum(target: int) -> None:
    with pytest.raises(ValueError):
        ScanRequest(folder=Path("."), target_count=target)


def test_scan_request_target_optional() -> None:
    assert ScanRequest(folder=Path(".")).target_count is None


def test_photo_requires_positive_size() -> None:
    with pytest.raises(ValueError):
        _photo(width=0)


def test_keeper_cannot_have_reason() -> None:
    with pytest.raises(ValueError):
        _photo(status=PhotoStatus.KEEPER, reason=RejectReason.BLURRY)


def test_album_size_format_values() -> None:
    assert AlbumSize.SQUARE_21.canva_format is None
    assert AlbumSize.LANDSCAPE_A4.canva_format == "Flyer (Landscape A4)"
    assert AlbumSize.PORTRAIT_A4.aspect_ratio < 1 < AlbumSize.LANDSCAPE_A4.aspect_ratio
