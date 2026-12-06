"""Deterministic, offline photo analysis.

EXIF/mtime ordering, Laplacian blur, perceptual-hash duplicates, Haar face detection, and
keeper recommendation. This module imports no network or LLM libraries and uses no randomness.
"""

from __future__ import annotations

import hashlib
import logging
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import cv2
import imagehash
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from speak_canvas.models import (
    BLUR_THRESHOLD,
    HASH_DISTANCE,
    DuplicateGroup,
    PhotoRecord,
    PhotoStatus,
    RejectReason,
    ScanResult,
    SkippedFile,
    TimestampSource,
)

try:  # HEIC support is optional at import time.
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = frozenset(
    {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".bmp", ".tif", ".tiff"}
)
ANALYSIS_LONG_EDGE = 800
THUMBNAIL_LONG_EDGE = 480
DUPLICATE_WINDOW = 25

_EXIF_IFD = 0x8769
_EXIF_DATETIME_TAGS = (36867, 36868, 306)  # DateTimeOriginal, DateTimeDigitized, DateTime

FaceCounter = Callable[[Image.Image], int]


def thumbnail_path(thumbnail_dir: Path, photo_path: Path) -> Path:
    """Deterministic thumbnail location for a photo."""
    digest = hashlib.sha1(str(photo_path).encode("utf-8")).hexdigest()[:16]
    return thumbnail_dir / f"{digest}.jpg"


def _parse_exif_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value.strip().replace("\x00", ""), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def read_capture_time(path: Path) -> tuple[datetime, TimestampSource]:
    """Read the EXIF capture time, falling back to the file modification time."""
    try:
        with Image.open(path) as image:
            exif = image.getexif()
            candidates: list[object] = []
            exif_ifd = exif.get_ifd(_EXIF_IFD)
            for tag in _EXIF_DATETIME_TAGS:
                candidates.append(exif_ifd.get(tag))
                candidates.append(exif.get(tag))
    except (OSError, UnidentifiedImageError, ValueError):
        candidates = []
    for value in candidates:
        parsed = _parse_exif_time(value)
        if parsed is not None:
            return parsed, TimestampSource.EXIF
    return datetime.fromtimestamp(path.stat().st_mtime), TimestampSource.FILE_MTIME


def _to_gray_array(image: Image.Image) -> np.ndarray:
    """Grayscale uint8 array downscaled to a fixed long edge so scores are comparable."""
    gray = image.convert("L")
    longest = max(gray.size)
    if longest > ANALYSIS_LONG_EDGE:
        scale = ANALYSIS_LONG_EDGE / longest
        gray = gray.resize(
            (max(1, round(gray.width * scale)), max(1, round(gray.height * scale))),
            Image.Resampling.LANCZOS,
        )
    return np.asarray(gray, dtype=np.uint8)


def blur_score(image: Image.Image) -> float:
    """Variance of the Laplacian on the normalized grayscale image (higher is sharper)."""
    return float(cv2.Laplacian(_to_gray_array(image), cv2.CV_64F).var())


_cascade: cv2.CascadeClassifier | None = None


def _face_cascade() -> cv2.CascadeClassifier:
    global _cascade
    if _cascade is None:
        _cascade = cv2.CascadeClassifier(
            str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")  # type: ignore[attr-defined]
        )
    return _cascade


def count_faces(image: Image.Image) -> int:
    """Number of frontal faces found by the bundled Haar cascade (fixed parameters)."""
    cascade = _face_cascade()
    if cascade.empty():  # pragma: no cover
        return 0
    faces = cascade.detectMultiScale(
        _to_gray_array(image), scaleFactor=1.1, minNeighbors=5, minSize=(30, 30)
    )
    return int(len(faces))


def _hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def group_duplicates(
    photos: Sequence[PhotoRecord], max_distance: int
) -> tuple[DuplicateGroup, ...]:
    """Group near-identical photos using perceptual-hash distance inside a sliding window.

    The best member of each group has the highest blur score, then the most faces, then the
    earliest capture time. Only groups with at least two members are returned.
    """
    ordered = sorted(photos, key=lambda p: p.sort_key)
    parent = list(range(len(ordered)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for i, first in enumerate(ordered):
        if not first.phash:
            continue
        for j in range(i + 1, min(i + 1 + DUPLICATE_WINDOW, len(ordered))):
            second = ordered[j]
            if second.phash and _hamming(first.phash, second.phash) <= max_distance:
                root_i, root_j = find(i), find(j)
                if root_i != root_j:
                    parent[max(root_i, root_j)] = min(root_i, root_j)

    members: dict[int, list[PhotoRecord]] = {}
    for index, photo in enumerate(ordered):
        members.setdefault(find(index), []).append(photo)

    groups: list[DuplicateGroup] = []
    for root in sorted(members):
        group = members[root]
        if len(group) < 2:
            continue
        best = group[0]
        for candidate in group[1:]:
            if (candidate.blur_score, candidate.face_count) > (best.blur_score, best.face_count):
                best = candidate
        groups.append(
            DuplicateGroup(
                group_id=len(groups) + 1,
                members=tuple(p.path for p in group),
                best=best.path,
            )
        )
    return tuple(groups)


def classify_photos(
    photos: Sequence[PhotoRecord],
    groups: Sequence[DuplicateGroup],
    target_count: int | None = None,
) -> tuple[PhotoRecord, ...]:
    """Assign a status and reason to every photo, returned in chronological order.

    Blurry photos are rejected, non-best duplicates become duplicate candidates, and the
    remaining good photos are keepers. With a target count N smaller than the number of good
    photos, the timeline is split into N equal slices and the best photo of each slice is
    kept. Fewer good photos than N are all kept; rejected photos are never added.
    """
    best_paths = {g.best for g in groups}
    group_of: dict[Path, int] = {path: g.group_id for g in groups for path in g.members}
    ordered = sorted(photos, key=lambda p: p.sort_key)

    good: list[PhotoRecord] = []
    result: dict[Path, PhotoRecord] = {}
    for photo in ordered:
        group_id = group_of.get(photo.path)
        base = replace(photo, duplicate_group=group_id)
        if photo.is_blurry:
            result[photo.path] = replace(
                base, status=PhotoStatus.REJECTED, reason=RejectReason.BLURRY
            )
        elif group_id is not None and photo.path not in best_paths:
            result[photo.path] = replace(
                base, status=PhotoStatus.DUPLICATE, reason=RejectReason.DUPLICATE
            )
        else:
            good.append(base)

    chosen: set[Path]
    if target_count is None or len(good) <= target_count:
        chosen = {p.path for p in good}
    else:
        chosen = set()
        total = len(good)
        for slot in range(target_count):
            window = good[slot * total // target_count : (slot + 1) * total // target_count]
            best = window[0]
            for candidate in window[1:]:
                if (candidate.face_count > 0, candidate.blur_score) > (
                    best.face_count > 0,
                    best.blur_score,
                ):
                    best = candidate
            chosen.add(best.path)

    for photo in good:
        if photo.path in chosen:
            result[photo.path] = replace(photo, status=PhotoStatus.KEEPER, reason=None)
        else:
            result[photo.path] = replace(
                photo, status=PhotoStatus.REJECTED, reason=RejectReason.NOT_SELECTED
            )
    return tuple(result[p.path] for p in ordered)


def recommend_keepers(
    photos: Sequence[PhotoRecord],
    groups: Sequence[DuplicateGroup],
    target_count: int | None = None,
) -> tuple[PhotoRecord, ...]:
    """The recommended keepers in chronological order (see classify_photos)."""
    return tuple(
        p for p in classify_photos(photos, groups, target_count) if p.status is PhotoStatus.KEEPER
    )


def _analyze_file(
    path: Path,
    thumbnail_dir: Path | None,
    blur_threshold: float,
    face_counter: FaceCounter,
) -> PhotoRecord:
    captured_at, source = read_capture_time(path)
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened)
        image.load()
    rgb = image.convert("RGB")
    score = blur_score(rgb)
    record = PhotoRecord(
        path=path,
        captured_at=captured_at,
        timestamp_source=source,
        width=rgb.width,
        height=rgb.height,
        blur_score=score,
        is_blurry=score < blur_threshold,
        phash=str(imagehash.phash(rgb)),
        face_count=face_counter(rgb),
    )
    if thumbnail_dir is not None:
        thumb = rgb.copy()
        thumb.thumbnail((THUMBNAIL_LONG_EDGE, THUMBNAIL_LONG_EDGE))
        thumb.save(thumbnail_path(thumbnail_dir, path), format="JPEG", quality=80)
    return record


def scan_folder(
    folder: Path,
    *,
    target_count: int | None = None,
    blur_threshold: float = BLUR_THRESHOLD,
    hash_distance: int = HASH_DISTANCE,
    on_progress: Callable[[int, int], None] | None = None,
    face_counter: FaceCounter = count_faces,
    make_thumbnails: bool = True,
    thumbnail_dir: Path | None = None,
) -> ScanResult:
    """Scan one folder (no recursion), all locally, and recommend keepers."""
    if not folder.is_dir():
        raise NotADirectoryError(f"Folder not found: {folder}")
    if not make_thumbnails:
        thumbnail_dir = None
    elif thumbnail_dir is None:
        thumbnail_dir = Path(tempfile.mkdtemp(prefix="speak_canvas_"))
    else:
        thumbnail_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(
        (p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")),
        key=lambda p: p.name,
    )
    skipped: list[SkippedFile] = []
    records: list[PhotoRecord] = []
    total = len(files)
    for index, path in enumerate(files, start=1):
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            skipped.append(SkippedFile(path, RejectReason.UNSUPPORTED))
        else:
            try:
                records.append(_analyze_file(path, thumbnail_dir, blur_threshold, face_counter))
            except (OSError, UnidentifiedImageError, ValueError, SyntaxError) as error:
                logger.warning("Skipping unreadable file %s: %s", path.name, error)
                skipped.append(SkippedFile(path, RejectReason.UNREADABLE))
        if on_progress is not None:
            on_progress(index, total)

    groups = group_duplicates(records, hash_distance)
    photos = classify_photos(records, groups, target_count)
    available = sum(
        1 for p in photos if p.status is PhotoStatus.KEEPER or p.reason is RejectReason.NOT_SELECTED
    )
    return ScanResult(
        folder=folder,
        photos=photos,
        skipped=tuple(skipped),
        groups=groups,
        requested_count=target_count,
        available_count=available,
        thumbnail_dir=thumbnail_dir,
    )
