"""
ui/image_list.py — Thành phần danh sách ảnh dọc (Vertical Image List) dùng chung.

Hiển thị mỗi ảnh trên một hàng thẻ sạch sẽ:
- Trái: ảnh thu nhỏ cắt vuông 56×56px (data URI JPEG 112×112px sắc nét trên màn hình Retina,
  được cache theo (path, mtime_ns, size) để vẽ lại tức thì).
- Phải: tên tệp + dòng thông số `W×H · KB · EXT`.
- Góc phải (nếu đang chọn): huy hiệu `Đang sửa`.
- Khi bấm vào hàng bất kỳ, trình lắng nghe ủy quyền trong `FORCE_LIGHT_JS` đẩy
  `<idx>:<timestamp>` vào Gradio Textbox cầu nối (`#<target_elem_id> input`) để Python xử lý.
"""
from __future__ import annotations

import base64
from functools import lru_cache
import html
import io
import os
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageOps

_PLACEHOLDER_SVG: str = (
    '<span class="wpa-vlist-thumb-empty" aria-hidden="true">'
    '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" '
    'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
    'stroke-linejoin="round">'
    '<rect x="3" y="3" width="18" height="18" rx="2"/>'
    '<circle cx="9" cy="9" r="2"/>'
    '<path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>'
    "</svg>"
    "</span>"
)


def _format_size(num_bytes: int) -> str:
    if not num_bytes or num_bytes <= 0:
        return "0 KB"
    kb = num_bytes / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB"
    return f"{kb / 1024.0:.2f} MB"


def _normalize_ext(path: str, pil_format: str = "") -> str:
    ext = Path(path).suffix.lstrip(".").upper()
    if ext:
        return "JPG" if ext == "JPEG" else ext
    fmt = (pil_format or "").strip().upper()
    if fmt == "JPEG":
        return "JPG"
    return fmt or "IMG"


def _to_rgb(img: Image.Image) -> Image.Image:
    if img.mode == "RGB":
        return img
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


@lru_cache(maxsize=512)
def _cached_square_thumb_data_uri(abs_path: str, mtime_ns: int, size: int) -> str:
    _ = mtime_ns  # part of cache key
    with Image.open(abs_path) as raw:
        img = ImageOps.exif_transpose(raw)
        rgb = _to_rgb(img)
        thumb = ImageOps.fit(rgb, (size, size), method=Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        thumb.save(buf, format="JPEG", quality=80, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


@lru_cache(maxsize=512)
def _cached_image_meta(abs_path: str, mtime_ns: int, file_size: int) -> tuple[int, int, int, str]:
    _ = mtime_ns  # part of cache key
    with Image.open(abs_path) as raw:
        w, h = raw.size
        fmt = raw.format or ""
    return int(w), int(h), int(file_size), _normalize_ext(abs_path, fmt)


def make_square_thumb_data_uri(image_path: str, size: int = 112) -> str:
    """Create a square-cropped JPEG base64 data URI cached by (path, mtime_ns, size)."""
    if not image_path or not isinstance(image_path, str):
        return ""
    try:
        target_size = max(16, int(size))
        abs_path = os.path.abspath(image_path)
        st = os.stat(abs_path)
        return _cached_square_thumb_data_uri(abs_path, st.st_mtime_ns, target_size)
    except Exception:
        return ""


def _probe_meta(image_path: str) -> tuple[int, int, int, str]:
    try:
        abs_path = os.path.abspath(image_path)
        st = os.stat(abs_path)
        return _cached_image_meta(abs_path, st.st_mtime_ns, st.st_size)
    except Exception:
        return 0, 0, 0, _normalize_ext(image_path)


def _is_remote_url(path: str) -> bool:
    low = path.strip().lower()
    return low.startswith("http://") or low.startswith("https://")


def render_vertical_image_list(
    paths: list[str],
    selected_index: int = 0,
    target_elem_id: str = "",
    empty_text: str = "Chưa có ảnh nào.",
) -> str:
    """Render a vertical card list of images with 56x56 square thumbnails and file metadata."""
    if not paths:
        return (
            '<div class="wpa-vlist wpa-vlist-empty">'
            f'<div class="wpa-empty">{html.escape(empty_text, quote=True)}</div>'
            "</div>"
        )

    esc_target = html.escape(target_elem_id or "", quote=True)
    rows: list[str] = []

    for i, raw_path in enumerate(paths):
        path = str(raw_path or "").strip()
        is_active = i == selected_index
        active_cls = " active" if is_active else ""

        if path and _is_remote_url(path):
            parsed = urlparse(path)
            name = os.path.basename(parsed.path) or path
            ext = _normalize_ext(name)
            thumb_html = f'<img src="{html.escape(path, quote=True)}" alt="" />'
            meta_text = f"Ảnh từ xa · {ext}"
        elif path:
            name = os.path.basename(path) or path
            data_uri = make_square_thumb_data_uri(path)
            thumb_html = f'<img src="{data_uri}" alt="" />' if data_uri else _PLACEHOLDER_SVG
            w, h, size_bytes, ext = _probe_meta(path)
            if w > 0 and h > 0:
                meta_text = f"{w}\u00d7{h} · {_format_size(size_bytes)} · {ext}"
            elif size_bytes > 0:
                meta_text = f"{_format_size(size_bytes)} · {ext}"
            else:
                meta_text = f"{ext} · Không đọc được"
        else:
            name = f"Ảnh #{i + 1}"
            thumb_html = _PLACEHOLDER_SVG
            meta_text = "Không đọc được"

        esc_name = html.escape(name, quote=True)
        esc_meta = html.escape(meta_text, quote=True)
        badge_html = '<span class="wpa-vlist-badge">Đang sửa</span>' if is_active else ""
        pressed = "true" if is_active else "false"

        rows.append(
            f'<button type="button" class="wpa-vlist-item{active_cls}" '
            f'data-wpa-target="{esc_target}" data-wpa-idx="{i}" aria-pressed="{pressed}">'
            f'<div class="wpa-vlist-thumb">{thumb_html}</div>'
            f'<div class="wpa-vlist-info">'
            f'<div class="wpa-vlist-name" title="{esc_name}">{esc_name}</div>'
            f'<div class="wpa-vlist-meta">{esc_meta}</div>'
            f"</div>"
            f"{badge_html}"
            f"</button>"
        )

    return '<div class="wpa-vlist">' + "".join(rows) + "</div>"


def parse_vlist_click(payload: str | None, total: int) -> int | None:
    """Parse a '<idx>:<timestamp>' or '<idx>' click payload into a valid 0 <= idx < total."""
    if payload is None or total <= 0:
        return None
    raw = str(payload).strip()
    if not raw:
        return None
    head = raw.split(":", 1)[0].strip()
    try:
        idx = int(head)
    except (TypeError, ValueError):
        return None
    return idx if 0 <= idx < total else None
