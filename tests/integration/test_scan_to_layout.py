import socket
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from speak_canvas.curation import approved_photos, exclude_photo
from speak_canvas.layout_engine import build_layout
from speak_canvas.models import AlbumSettings, FlowDirection, PhotoStatus
from speak_canvas.photo_analyzer import scan_folder
from tests.conftest import ImageFactory

T0 = datetime(2026, 6, 1, 8, 0, 0)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Network access is not allowed offline")

    monkeypatch.setattr(socket.socket, "connect", blocked)


def test_scan_curate_layout_offline(tmp_path: Path, image_factory: ImageFactory) -> None:
    folder = tmp_path / "album"
    for i in range(8):
        image_factory(f"p{i}.jpg", seed=i, captured_at=T0 + timedelta(hours=i), folder=folder)
    image_factory(
        "blur.jpg", kind="blurry", seed=20, captured_at=T0 + timedelta(hours=9), folder=folder
    )

    scan = scan_folder(folder, make_thumbnails=False)
    assert PhotoStatus.REJECTED in {p.status for p in scan.photos}
    scan = exclude_photo(scan, folder / "p3.jpg")

    approved = approved_photos(scan)
    names = [p.path.name for p in approved]
    assert "blur.jpg" not in names and "p3.jpg" not in names
    assert names == sorted(names)  # chronological order matches the file numbering

    settings = AlbumSettings(name="אוסטרליה 2026", direction=FlowDirection.RTL, photos_per_page=3)
    layout = build_layout(approved, settings, 794, 794)
    placed = [pl.photo_path.name for page in layout.pages for pl in page.placements]
    assert placed == names
    assert build_layout(approved, settings, 794, 794) == layout
