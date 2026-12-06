import time
from pathlib import Path

import pytest
from PIL import Image

from speak_canvas.photo_analyzer import scan_folder
from tests.conftest import make_scene

pytestmark = pytest.mark.slow


def test_scan_500_photos_under_three_minutes(tmp_path: Path) -> None:
    folder = tmp_path / "many"
    folder.mkdir()
    base = make_scene(640, 480, seed=1)
    for i in range(500):
        image: Image.Image = base.copy()
        image.putpixel((i % 640, i % 480), (i % 255, 0, 0))
        image.save(folder / f"img{i:04d}.jpg", format="JPEG", quality=85)
    started = time.monotonic()
    result = scan_folder(folder, make_thumbnails=False)
    elapsed = time.monotonic() - started
    assert len(result.photos) == 500
    assert elapsed < 180
