"""Облегчённые копии публичных картинок. Оригиналы не перезаписываются."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageOps

CARD_MAX_SIDE = 1280
FEED_MAX_SIDE = 720
AVATAR_SIZE = 160
CARD_QUALITY = 82
FEED_QUALITY = 72
AVATAR_QUALITY = 80


def derived_path(cache_dir: Path, source: Path, view: str) -> Path:
    stat = source.stat()
    key = f"{source.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{view}|v1"
    digest = hashlib.sha256(key.encode()).hexdigest()
    return cache_dir / f"{digest}.webp"


def build_derived(source: Path, dest: Path, view: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    with Image.open(source) as raw:
        image = ImageOps.exif_transpose(raw)
        if view == "avatar":
            image = ImageOps.fit(image.convert("RGBA"), (AVATAR_SIZE, AVATAR_SIZE), method=Image.Resampling.LANCZOS)
            quality = AVATAR_QUALITY
        else:
            image = image.convert("RGBA") if image.mode in ("RGBA", "LA", "P") else image.convert("RGB")
            side = FEED_MAX_SIDE if view == "feed" else CARD_MAX_SIDE
            image.thumbnail((side, side), Image.Resampling.LANCZOS)
            quality = FEED_QUALITY if view == "feed" else CARD_QUALITY
        tmp = dest.with_suffix(".tmp")
        image.save(tmp, "WEBP", quality=quality, method=4)
        tmp.replace(dest)
    return dest


def light_file(cache_dir: Path, source: Path, view: str) -> Path:
    if view not in ("card", "avatar", "feed"):
        return source
    try:
        dest = derived_path(cache_dir, source, view)
        return build_derived(source, dest, view)
    except Exception:
        return source
