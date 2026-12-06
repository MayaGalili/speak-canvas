"""Opt-in live smoke test against the real Canva Remote MCP server.

Run with `uv run pytest -m live tests/live -s`. Requires an existing local login (run the app
and press Connect first); the test never opens a browser itself. It records the items that
contracts/canva-mcp-flow.md still lists as "(to confirm)".
"""

from datetime import datetime
from pathlib import Path

import pytest

from speak_canvas.canva_client import CanvaAuth, generate_album
from speak_canvas.models import AlbumSettings, AlbumSize, ApprovedPhoto
from tests.conftest import ImageFactory

pytestmark = pytest.mark.live


@pytest.mark.parametrize("size", list(AlbumSize))
async def test_generate_small_album(size: AlbumSize, image_factory: ImageFactory) -> None:
    auth = CanvaAuth()
    if auth.status().state != "connected":
        pytest.skip("Connect to Canva in the app first (no saved login found).")
    paths = [
        image_factory(f"live{i}.jpg", seed=i, size=(1200, 800), captured_at=datetime(2026, 1, 1, i))
        for i in range(2)
    ]
    approved = [
        ApprovedPhoto(paths[0], 1200, 800, caption="אוסטרליה 2026 - יום 3"),
        ApprovedPhoto(paths[1], 1200, 800, caption="Beach day"),
    ]
    album = await generate_album(
        auth, approved, AlbumSettings(name="SpeakCanvas smoke test", album_size=size)
    )
    print(f"\n{size.value}: pages={album.page_count} url={album.edit_url}")
    for warning in album.warnings:
        print("  warning:", warning)
    assert album.edit_url.startswith("https://")
    assert album.uploaded_count == 2
    assert isinstance(Path(paths[0]), Path)
