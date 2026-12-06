import socket
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from speak_canvas.models import PhotoStatus, RejectReason, TimestampSource
from speak_canvas.photo_analyzer import scan_folder, thumbnail_path
from tests.conftest import ImageFactory

T0 = datetime(2026, 4, 1, 8, 0, 0)


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Network access is not allowed during a scan")

    monkeypatch.setattr(socket.socket, "connect", blocked)


@pytest.fixture
def folder(tmp_path: Path, image_factory: ImageFactory) -> Path:
    scan_dir = tmp_path / "photos"
    # Out-of-order file names; capture order is c, a, b, d, e.
    image_factory("a.jpg", seed=1, captured_at=T0 + timedelta(hours=1), folder=scan_dir)
    image_factory("b.jpg", seed=2, captured_at=T0 + timedelta(hours=2), folder=scan_dir)
    image_factory("c.jpg", seed=3, captured_at=T0, folder=scan_dir)
    image_factory(
        "d_blurry.jpg", kind="blurry", seed=4, captured_at=T0 + timedelta(hours=3), folder=scan_dir
    )
    # Burst: two near-identical shots, then a different scene without EXIF time.
    image_factory("e1.jpg", seed=5, captured_at=T0 + timedelta(hours=4), folder=scan_dir)
    image_factory(
        "e2.jpg", seed=5, shift=3, captured_at=T0 + timedelta(hours=4, seconds=2), folder=scan_dir
    )
    image_factory("f_noexif.jpg", seed=6, mtime=T0 + timedelta(hours=5), folder=scan_dir)
    return scan_dir


def test_scan_orders_flags_and_recommends(folder: Path, no_network: None) -> None:
    result = scan_folder(folder)
    names = [p.path.name for p in result.photos]
    assert names == ["c.jpg", "a.jpg", "b.jpg", "d_blurry.jpg", "e1.jpg", "e2.jpg", "f_noexif.jpg"]

    by_name = {p.path.name: p for p in result.photos}
    assert by_name["d_blurry.jpg"].reason is RejectReason.BLURRY
    duplicates = [p for p in result.photos if p.status is PhotoStatus.DUPLICATE]
    assert len(duplicates) == 1 and duplicates[0].path.name in {"e1.jpg", "e2.jpg"}
    assert by_name["f_noexif.jpg"].timestamp_source is TimestampSource.FILE_MTIME
    assert len(result.keepers) == 5
    assert result.available_count == 5


def test_scan_with_target_count_and_shortfall(folder: Path) -> None:
    result = scan_folder(folder, target_count=3)
    assert len(result.keepers) == 3
    assert result.requested_count == 3 and result.available_count == 5

    short = scan_folder(folder, target_count=50)
    assert len(short.keepers) == 5
    assert short.requested_count == 50 and short.available_count == 5


def test_scan_is_repeatable(folder: Path) -> None:
    first = scan_folder(folder, target_count=4, make_thumbnails=False)
    second = scan_folder(folder, target_count=4, make_thumbnails=False)
    assert first.photos == second.photos
    assert first.groups == second.groups


def test_scan_creates_thumbnails_in_os_temp(folder: Path) -> None:
    result = scan_folder(folder)
    assert result.thumbnail_dir is not None
    assert folder not in result.thumbnail_dir.parents
    for photo in result.photos:
        assert thumbnail_path(result.thumbnail_dir, photo.path).exists()


def test_scan_reports_progress(folder: Path) -> None:
    seen: list[tuple[int, int]] = []
    scan_folder(
        folder, on_progress=lambda done, total: seen.append((done, total)), make_thumbnails=False
    )
    assert seen[-1] == (7, 7)
