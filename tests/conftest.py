"""Shared pytest fixtures that generate small test images in a temporary folder."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import ExifTags, Image, ImageFilter

ImageFactory = Callable[..., Path]


def make_scene(width: int = 320, height: int = 240, seed: int = 0, shift: int = 0) -> Image.Image:
    """Return a sharp synthetic scene: random color blocks plus a fine checker texture.

    Different seeds give clearly different perceptual hashes; `shift` makes a near-duplicate.
    """
    rng = np.random.default_rng(seed)
    blocks = rng.integers(30, 220, size=(6, 8, 3), dtype=np.uint8)
    base = np.kron(blocks, np.ones((height // 6 + 1, width // 8 + 1, 1), dtype=np.uint8))
    base = base[:height, :width].astype(np.int16)
    yy, xx = np.mgrid[0:height, 0:width]
    checker = ((xx // 2 + yy // 2) % 2) * 60 - 30
    data = np.clip(base + checker[..., None] + shift, 0, 255).astype(np.uint8)
    return Image.fromarray(data, mode="RGB")


def make_noise_image(width: int = 320, height: int = 240, seed: int = 0) -> Image.Image:
    """Sharp image (alias kept for readability in tests)."""
    return make_scene(width, height, seed)


def make_blurred_image(width: int = 320, height: int = 240, seed: int = 0) -> Image.Image:
    """The same scene blurred heavily, which scores as blurry."""
    return make_scene(width, height, seed).filter(ImageFilter.GaussianBlur(14))


def save_with_time(
    image: Image.Image, path: Path, captured_at: datetime | None, mtime: datetime | None = None
) -> Path:
    """Save a JPEG, optionally embedding an EXIF capture time and setting the file mtime."""
    exif = Image.Exif()
    if captured_at is not None:
        exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
        exif_ifd[ExifTags.Base.DateTimeOriginal] = captured_at.strftime("%Y:%m:%d %H:%M:%S")
    image.save(path, format="JPEG", quality=92, exif=exif)
    if mtime is not None:
        stamp = mtime.timestamp()
        os.utime(path, (stamp, stamp))
    return path


@pytest.fixture
def image_factory(tmp_path: Path) -> ImageFactory:
    """Create a JPEG in tmp_path. kind is 'sharp' or 'blurry'."""

    def factory(
        name: str,
        *,
        kind: str = "sharp",
        seed: int = 0,
        shift: int = 0,
        size: tuple[int, int] = (320, 240),
        captured_at: datetime | None = None,
        mtime: datetime | None = None,
        folder: Path | None = None,
    ) -> Path:
        image = (
            make_scene(*size, seed=seed, shift=shift)
            if kind == "sharp"
            else make_blurred_image(*size, seed=seed)
        )
        target = (folder or tmp_path) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        return save_with_time(image, target, captured_at, mtime)

    return factory
