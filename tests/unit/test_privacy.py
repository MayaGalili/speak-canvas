import logging
from pathlib import Path

import pytest

from speak_canvas.canva_client import run_generation
from speak_canvas.models import AlbumSettings, ApprovedPhoto, GenerationError
from tests.unit.test_canva_client_generate import FakeHttp, FakeSession, no_sleep


async def test_only_approved_photos_are_read_and_uploaded(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    read: list[Path] = []

    def record(path: Path) -> bytes:
        read.append(path)
        return b"photo"

    monkeypatch.setattr("speak_canvas.canva_client.prepare_upload_bytes", record)
    approved = [ApprovedPhoto(Path(f"approved{i}.jpg"), 400, 300) for i in range(2)]
    http = FakeHttp()
    with caplog.at_level(logging.DEBUG):
        await run_generation(FakeSession(), http, approved, AlbumSettings(name="A"), sleep=no_sleep)
    assert sorted(read) == sorted(p.path for p in approved)
    assert len(http.posts) == len(approved)
    assert "upload.invalid" not in caplog.text


async def test_nothing_is_read_when_no_photo_is_approved(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(path: Path) -> bytes:
        raise AssertionError("No file may be read before approval")

    monkeypatch.setattr("speak_canvas.canva_client.prepare_upload_bytes", fail)
    session = FakeSession()
    with pytest.raises(GenerationError):
        await run_generation(session, FakeHttp(), [], AlbumSettings(name="A"), sleep=no_sleep)
    assert session.calls == []
