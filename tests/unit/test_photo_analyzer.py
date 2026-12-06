from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from speak_canvas.models import PhotoRecord, PhotoStatus, RejectReason, TimestampSource
from speak_canvas.photo_analyzer import (
    blur_score,
    classify_photos,
    count_faces,
    group_duplicates,
    read_capture_time,
    recommend_keepers,
    scan_folder,
)
from tests.conftest import ImageFactory, make_blurred_image, make_scene

T0 = datetime(2026, 3, 1, 9, 0, 0)


def _record(
    name: str,
    minutes: int,
    *,
    score: float = 500.0,
    faces: int = 0,
    phash: str = "",
    blurry: bool = False,
) -> PhotoRecord:
    return PhotoRecord(
        path=Path(name),
        captured_at=T0 + timedelta(minutes=minutes),
        timestamp_source=TimestampSource.EXIF,
        width=100,
        height=80,
        blur_score=score,
        is_blurry=blurry,
        phash=phash or f"{minutes:016x}",
        face_count=faces,
    )


def test_capture_time_from_exif(image_factory: ImageFactory) -> None:
    path = image_factory("a.jpg", captured_at=datetime(2026, 2, 3, 4, 5, 6))
    assert read_capture_time(path) == (datetime(2026, 2, 3, 4, 5, 6), TimestampSource.EXIF)


def test_capture_time_falls_back_to_mtime(image_factory: ImageFactory) -> None:
    mtime = datetime(2025, 7, 8, 9, 10, 11)
    path = image_factory("a.jpg", mtime=mtime)
    captured, source = read_capture_time(path)
    assert source is TimestampSource.FILE_MTIME
    assert captured == mtime


def test_blur_score_ranks_sharp_above_blurry() -> None:
    sharp = blur_score(make_scene(seed=3))
    blurry = blur_score(make_blurred_image(seed=3))
    assert sharp > 100.0 > blurry


def test_blur_score_is_resolution_normalized() -> None:
    small = blur_score(make_scene(320, 240, seed=4))
    large = blur_score(make_scene(1600, 1200, seed=4))
    assert large > 100.0 and small > 100.0


def test_count_faces_blank_image_is_zero() -> None:
    assert count_faces(Image.new("RGB", (200, 200), "white")) == 0


def test_group_duplicates_picks_best_member() -> None:
    a = _record("a.jpg", 0, score=300.0, phash="0" * 16)
    b = _record("b.jpg", 1, score=900.0, phash="0" * 15 + "1")  # distance 1, sharper
    c = _record("c.jpg", 2, phash="f" * 16)  # far away
    groups = group_duplicates([c, b, a], max_distance=6)
    assert len(groups) == 1
    assert groups[0].members == (Path("a.jpg"), Path("b.jpg"))
    assert groups[0].best == Path("b.jpg")


def test_group_best_prefers_faces_when_equally_sharp() -> None:
    a = _record("a.jpg", 0, score=400.0, faces=0, phash="0" * 16)
    b = _record("b.jpg", 1, score=400.0, faces=3, phash="0" * 16)
    assert group_duplicates([a, b], 6)[0].best == Path("b.jpg")


def test_classify_flags_blurry_and_duplicates() -> None:
    a = _record("a.jpg", 0, phash="0" * 16)
    b = _record("b.jpg", 1, score=100.5, phash="0" * 16)
    blurry = _record("c.jpg", 2, score=3.0, blurry=True)
    groups = group_duplicates([a, b, blurry], 6)
    by_name = {p.path.name: p for p in classify_photos([a, b, blurry], groups)}
    assert by_name["a.jpg"].status is PhotoStatus.KEEPER
    assert by_name["b.jpg"].status is PhotoStatus.DUPLICATE
    assert by_name["b.jpg"].reason is RejectReason.DUPLICATE
    assert by_name["c.jpg"].status is PhotoStatus.REJECTED
    assert by_name["c.jpg"].reason is RejectReason.BLURRY


def test_target_count_picks_one_per_timeline_slice() -> None:
    # 12 good photos over 3 days, 4 per day; scores favor the last of each day.
    photos = [
        _record(
            f"p{i:02d}.jpg",
            i * 60 * (1 if i < 4 else 24 if i < 8 else 48),
            score=100.0 + (i % 4) * 50,
        )
        for i in range(12)
    ]
    keepers = recommend_keepers(photos, (), target_count=3)
    assert len(keepers) == 3
    assert [p.path.name for p in keepers] == ["p03.jpg", "p07.jpg", "p11.jpg"]


def test_target_count_covers_whole_timeline() -> None:
    photos = [_record(f"p{i:02d}.jpg", i, score=1000.0 - i) for i in range(20)]
    keepers = recommend_keepers(photos, (), target_count=4)
    indexes = [int(p.path.stem[1:]) for p in keepers]
    assert len(indexes) == 4
    assert indexes[0] < 5 and indexes[-1] >= 15  # spread, not the 4 best scores (all early)


def test_target_count_larger_than_available_returns_all_good() -> None:
    photos = [_record(f"p{i}.jpg", i) for i in range(3)]
    blurry = _record("blur.jpg", 9, score=1.0, blurry=True)
    result = classify_photos([*photos, blurry], (), target_count=10)
    keepers = [p for p in result if p.status is PhotoStatus.KEEPER]
    assert len(keepers) == 3
    assert next(p for p in result if p.path.name == "blur.jpg").status is PhotoStatus.REJECTED


def test_not_selected_photos_are_marked() -> None:
    photos = [_record(f"p{i}.jpg", i) for i in range(5)]
    result = classify_photos(photos, (), target_count=2)
    others = [p for p in result if p.status is not PhotoStatus.KEEPER]
    assert len(others) == 3
    assert {p.reason for p in others} == {RejectReason.NOT_SELECTED}


def test_target_none_keeps_all_good_photos() -> None:
    photos = [_record(f"p{i}.jpg", i) for i in range(5)]
    assert len(recommend_keepers(photos, (), None)) == 5


def test_selection_is_deterministic() -> None:
    photos = [_record(f"p{i:02d}.jpg", i, score=float((i * 37) % 11)) for i in range(30)]
    first = recommend_keepers(photos, (), 7)
    second = recommend_keepers(list(reversed(photos)), (), 7)
    assert first == second


def test_unreadable_and_unsupported_are_skipped(
    tmp_path: Path, image_factory: ImageFactory
) -> None:
    image_factory("good.jpg", captured_at=T0)
    (tmp_path / "notes.txt").write_text("hello")
    (tmp_path / "broken.jpg").write_bytes(b"not an image")
    (tmp_path / ".hidden.jpg").write_bytes(b"x")
    result = scan_folder(tmp_path, make_thumbnails=False)
    assert [p.path.name for p in result.photos] == ["good.jpg"]
    reasons = {s.path.name: s.reason for s in result.skipped}
    assert reasons == {
        "notes.txt": RejectReason.UNSUPPORTED,
        "broken.jpg": RejectReason.UNREADABLE,
    }


def test_missing_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        scan_folder(tmp_path / "nope")


def test_replace_keeps_dataclass_frozen() -> None:
    record = _record("a.jpg", 0)
    changed = replace(record, caption="שלום")
    assert changed.caption == "שלום" and record.caption == ""
