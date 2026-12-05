from __future__ import annotations

import hashlib
import io
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image, ImageFilter

try:
    LANCZOS = Image.Resampling.LANCZOS
    BILINEAR = Image.Resampling.BILINEAR
except AttributeError:  # Pillow < 9.1
    LANCZOS = Image.LANCZOS  # type: ignore[attr-defined]
    BILINEAR = Image.BILINEAR  # type: ignore[attr-defined]


@dataclass
class StoredImage:
    path: Path
    rel_path: str
    width: int
    height: int
    bytes: int
    phash: str


@dataclass
class PreparedFrame:
    source: Path
    rel_path: str
    bytes: int
    width: int
    height: int
    path: Path | None = None


def dhash(img: Image.Image, hash_size: int = 8) -> str:
    small = img.convert("L").resize((hash_size + 1, hash_size), BILINEAR)
    pixels = list(small.tobytes())
    bits = 0
    for row in range(hash_size):
        for col in range(hash_size):
            left = pixels[row * (hash_size + 1) + col]
            right = pixels[row * (hash_size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def hamming(a: str, b: str) -> int:
    if not a or not b or len(a) != len(b):
        return 64
    try:
        return (int(a, 16) ^ int(b, 16)).bit_count()
    except ValueError:
        return 64


def fit_long_edge(img: Image.Image, max_edge: int) -> Image.Image:
    w, h = img.size
    longest = max(w, h)
    if longest <= max_edge:
        return img.copy()
    scale = max_edge / float(longest)
    return img.resize((max(1, int(w * scale)), max(1, int(h * scale))), LANCZOS)


def crop_to_rect(img: Image.Image, rect: tuple[int, int, int, int], monitor: tuple[int, int, int, int] | None = None) -> Image.Image:
    """Crop a screenshot that was taken from a virtual-screen origin.

    The current capture path grabs the window rectangle directly, so this is a
    helper used by tests and by a future display-capture fallback.
    """
    left, top, right, bottom = rect
    ox, oy = 0, 0
    if monitor:
        ox, oy = monitor[0], monitor[1]
    box = (max(0, left - ox), max(0, top - oy), max(0, right - ox), max(0, bottom - oy))
    return img.crop(box)


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def store_capture(
    img: Image.Image,
    paths,
    ts_ms: int,
    max_edge: int = 1600,
    quality: int = 80,
    thumb_edge: int = 320,
    previous_phash: str = "",
    duplicate_distance: int = 6,
) -> tuple[StoredImage | None, str, bool]:
    """Compress and persist one frame.

    Returns (stored, phash, duplicate). A near-duplicate frame is not written a
    second time; this is one of the biggest disk/IO savings in 30s sampling.
    """
    if img.mode not in {"RGB", "L"}:
        img = img.convert("RGB")
    phash = dhash(img)
    duplicate = bool(previous_phash) and hamming(previous_phash, phash) <= duplicate_distance
    if duplicate:
        return None, phash, True

    scaled = fit_long_edge(img, max_edge)
    if scaled.mode != "RGB":
        scaled = scaled.convert("RGB")
    buf = io.BytesIO()
    scaled.save(buf, format="JPEG", quality=quality, optimize=False, progressive=False)
    raw = buf.getvalue()
    digest = hashlib.sha256(raw).hexdigest()[:24]
    day_dir = paths.day_dir(paths.frames, ts_ms)
    path = day_dir / f"{digest}.jpg"
    if not path.exists():
        _atomic_write(path, raw)

    thumb = fit_long_edge(scaled, thumb_edge)
    tbuf = io.BytesIO()
    thumb.save(tbuf, format="WEBP", quality=72, method=3)
    tpath = paths.day_dir(paths.thumbs, ts_ms) / f"{digest}.webp"
    if not tpath.exists():
        _atomic_write(tpath, tbuf.getvalue())

    return (
        StoredImage(
            path=path,
            rel_path=paths.relative(path),
            width=scaled.width,
            height=scaled.height,
            bytes=len(raw),
            phash=phash,
        ),
        phash,
        False,
    )


def store_existing_thumb(
    paths,
    ts_ms: int,
    source_rel: str,
    previous_thumb_rel: str,
) -> tuple[str | None, str | None]:
    """For a duplicate frame, reuse the previous on-disk thumbnail if valid."""
    if previous_thumb_rel:
        resolved = paths.resolve_safe(previous_thumb_rel)
        if resolved and resolved.exists():
            return None, previous_thumb_rel
    return None, None


def prepare_keyframe(
    source: Path,
    out_dir: Path,
    filename: str,
    max_edge: int = 1152,
    quality: int = 78,
    masks: Sequence[dict] | None = None,
) -> PreparedFrame:
    """Create the exact JPEG that is sent to DeepSeek.

    Keyframes are stored on disk, not held as base64 in memory. The uploader
    re-reads and encodes them only when a request is built.
    """
    with Image.open(source) as im:
        im.load()
        if im.mode != "RGB":
            im = im.convert("RGB")
        if masks:
            for mask in masks:
                _apply_mask(im, mask)
        im = fit_long_edge(im, max_edge)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=False, progressive=False)
        data = buf.getvalue()
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / filename
        _atomic_write(path, data)
        return PreparedFrame(
            source=source, rel_path="", bytes=len(data), width=im.width, height=im.height, path=path
        )


def mask_screen_regions(
    img: Image.Image,
    capture_rect: tuple[int, int, int, int],
    regions: Sequence[tuple[int, int, int, int]],
) -> None:
    """Blur screen-space rectangles (e.g. always-on-top desktop pets) in place."""
    if not regions:
        return
    cap_l, cap_t, cap_r, cap_b = capture_rect
    for left, top, right, bottom in regions:
        x1 = max(cap_l, left) - cap_l
        y1 = max(cap_t, top) - cap_t
        x2 = min(cap_r, right) - cap_l
        y2 = min(cap_b, bottom) - cap_t
        if x2 - x1 < 8 or y2 - y1 < 8:
            continue
        crop = img.crop((x1, y1, x2, y2))
        radius = max(8, min(24, max(crop.width, crop.height) // 10))
        blurred = crop.filter(ImageFilter.GaussianBlur(radius=radius))
        img.paste(blurred, (x1, y1, x2, y2))


def _apply_mask(img: Image.Image, mask: dict) -> None:
    try:
        x = float(mask.get("x", 0.0))
        y = float(mask.get("y", 0.0))
        w = float(mask.get("w", 0.0))
        h = float(mask.get("h", 0.0))
    except (TypeError, ValueError):
        return
    if w <= 0 or h <= 0:
        return
    left = max(0, min(img.width - 1, int(x * img.width)))
    top = max(0, min(img.height - 1, int(y * img.height)))
    right = max(left + 1, min(img.width, int((x + w) * img.width)))
    bottom = max(top + 1, min(img.height, int((y + h) * img.height)))
    region = img.crop((left, top, right, bottom))
    # A strong blur keeps layout/topic readable while destroying account text.
    radius = max(9, min(28, max(region.width, region.height) // 18))
    region = region.filter(ImageFilter.GaussianBlur(radius=radius))
    img.paste(region, (left, top, right, bottom))


def select_keyframes(
    samples: Sequence[dict],
    max_frames: int = 2,
) -> list[tuple[dict, str]]:
    """Choose first / app change / maximum visual change frames.

    Sampling metadata drives the choice. Duplicate frames (no file_path) are
    ignored, and we never decode every screenshot just to select one.
    """
    usable = [s for s in samples if s.get("file_path")]
    if not usable:
        return []
    selected: list[tuple[dict, str]] = [(usable[0], "first")]
    seen = {usable[0]["id"]}

    # First frame after the window/app changes.
    last_key = (usable[0].get("process_name", ""), usable[0].get("window_title", ""))
    for sample in usable[1:]:
        key = (sample.get("process_name", ""), sample.get("window_title", ""))
        if key != last_key:
            selected.append((sample, "change"))
            seen.add(sample["id"])
            last_key = key
            break

    if len(selected) < max_frames:
        # Largest perceptual difference from the first selected frame.
        base = selected[0][0].get("phash", "")
        best = None
        best_dist = -1
        for sample in usable[1:]:
            if sample["id"] in seen:
                continue
            dist = hamming(base, sample.get("phash", ""))
            if dist > best_dist:
                best, best_dist = sample, dist
        if best is not None and best_dist > 6:
            selected.append((best, "maxdiff"))

    if len(selected) < max_frames:
        mid = usable[len(usable) // 2]
        if mid["id"] not in seen:
            selected.append((mid, "context"))
    return selected[:max_frames]


def keyframe_path(paths, segment_id: str, ts_ms: int, index: int) -> Path:
    day_dir = paths.day_dir(paths.keyframes, ts_ms)
    return day_dir / f"{segment_id}-{index}.jpg"


def encode_image_base64(path: Path) -> str:
    import base64

    data = path.read_bytes()
    return base64.b64encode(data).decode("ascii")


def image_dimensions(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return 0, 0
