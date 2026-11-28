"""
ui/image_cropper.py — Trình cắt ảnh trực quan (Interactive Visual Cropper).

Thay thế trải nghiệm cắt ảnh rời rạc mặc định của Gradio bằng khung cắt 60fps:
- Khung ảnh sắc nét trên nền studio tối dịu kèm lớp phủ tối ngoài vùng chọn
- Lưới 1/3 (rule of thirds) + 8 tay nắm góc/cạnh mượt (chuột & cảm ứng via Pointer Events)
- Nút khóa tỷ lệ 1 chạm: Tự do, 1:1, 4:3, 16:9, 3:4
- Hiển thị kích thước pixel thực (W × H px) theo thời gian thực khi kéo
- Cắt trực tiếp trên ảnh gốc độ phân giải đầy đủ bằng Pillow, giữ nguyên phần mở rộng tệp
"""
from __future__ import annotations

import base64
from functools import lru_cache
import html
import io
import json
import os
from pathlib import Path
import uuid

from PIL import Image, ImageOps

from services import media_studio

STUDIO_CROP_BRIDGE_ID = "wpa-studio-crop-bridge"

_ASPECT_BUTTONS: tuple[tuple[str, str], ...] = (
    ("free", "Tự do"),
    ("1:1", "1:1"),
    ("4:3", "4:3"),
    ("16:9", "16:9"),
    ("3:4", "3:4"),
)


def _to_rgb_for_preview(img: Image.Image) -> Image.Image:
    if img.mode == "RGB":
        return img
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (248, 250, 252))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


@lru_cache(maxsize=64)
def _cached_crop_preview(abs_path: str, mtime_ns: int, max_dim: int = 1280) -> tuple[str, int, int]:
    _ = mtime_ns
    with Image.open(abs_path) as raw:
        im = ImageOps.exif_transpose(raw)
        orig_w, orig_h = im.size
        preview = _to_rgb_for_preview(im)
        if max(orig_w, orig_h) > max_dim:
            preview.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        preview.save(buf, format="JPEG", quality=88, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}", int(orig_w), int(orig_h)


def render_interactive_cropper(
    image_path: str | None,
    bridge_elem_id: str = STUDIO_CROP_BRIDGE_ID,
) -> str:
    """Render trình cắt ảnh tương tác trực quan kèm nút chọn tỷ lệ và đọc kích thước pixel thực."""
    if not image_path or not Path(image_path).is_file():
        return (
            '<div class="wpa-cropper-empty">'
            '<div class="wpa-cropper-empty-title">Chưa có ảnh để cắt</div>'
            '<div class="wpa-cropper-empty-sub">Tải ảnh từ máy hoặc chọn ảnh từ WordPress ở cột bên trái để bắt đầu cắt.</div>'
            "</div>"
        )

    try:
        abs_path = os.path.abspath(image_path)
        st = os.stat(abs_path)
        data_uri, orig_w, orig_h = _cached_crop_preview(abs_path, st.st_mtime_ns)
    except Exception:
        return (
            '<div class="wpa-cropper-empty">'
            '<div class="wpa-cropper-empty-title">Không đọc được tệp ảnh</div>'
            '<div class="wpa-cropper-empty-sub">Hãy chọn lại ảnh hợp lệ (JPG, PNG, WEBP).</div>'
            "</div>"
        )

    esc_bridge = html.escape(bridge_elem_id, quote=True)
    ratio_btns = "".join(
        f'<button type="button" class="wpa-crop-ratio-btn{" active" if key == "free" else ""}" '
        f'data-ratio="{key}" aria-pressed="{"true" if key == "free" else "false"}">{label}</button>'
        for key, label in _ASPECT_BUTTONS
    )

    return (
        f'<div class="wpa-cropper" data-bridge="{esc_bridge}" '
        f'data-orig-w="{orig_w}" data-orig-h="{orig_h}" data-ratio="free" '
        f'data-crop-x="0.08" data-crop-y="0.08" data-crop-w="0.84" data-crop-h="0.84">'
        '<div class="wpa-cropper-bar">'
        f'<div class="wpa-crop-ratios" role="group" aria-label="Tỷ lệ khung cắt">{ratio_btns}</div>'
        '<div class="wpa-crop-bar-right">'
        f'<span class="wpa-crop-dims">{int(round(orig_w * 0.84))} × {int(round(orig_h * 0.84))} px</span>'
        '<button type="button" class="wpa-crop-reset-btn">Chọn toàn ảnh</button>'
        '<button type="button" class="wpa-crop-apply-btn">Cắt &amp; Áp dụng</button>'
        "</div>"
        "</div>"
        '<div class="wpa-cropper-stage">'
        '<div class="wpa-cropper-frame">'
        f'<img src="{data_uri}" class="wpa-cropper-img" alt="Ảnh đang cắt" draggable="false" />'
        '<div class="wpa-crop-box" tabindex="0" aria-label="Vùng cắt ảnh">'
        '<div class="wpa-crop-grid" aria-hidden="true">'
        '<span></span><span></span><span></span><span></span>'
        "</div>"
        '<span class="wpa-crop-h wpa-crop-h-nw" data-handle="nw"></span>'
        '<span class="wpa-crop-h wpa-crop-h-n" data-handle="n"></span>'
        '<span class="wpa-crop-h wpa-crop-h-ne" data-handle="ne"></span>'
        '<span class="wpa-crop-h wpa-crop-h-e" data-handle="e"></span>'
        '<span class="wpa-crop-h wpa-crop-h-se" data-handle="se"></span>'
        '<span class="wpa-crop-h wpa-crop-h-s" data-handle="s"></span>'
        '<span class="wpa-crop-h wpa-crop-h-sw" data-handle="sw"></span>'
        '<span class="wpa-crop-h wpa-crop-h-w" data-handle="w"></span>'
        "</div>"
        "</div>"
        "</div>"
        '<div class="wpa-cropper-hint">Kéo các góc/cạnh để đổi khung cắt, kéo bên trong để di chuyển, hoặc chọn tỷ lệ phía trên rồi bấm <strong>Cắt &amp; Áp dụng</strong>.</div>'
        "</div>"
    )


def parse_crop_box_payload(payload: str | None) -> tuple[float, float, float, float] | None:
    """Giải mã payload JSON {'x','y','w','h'} (tọa độ chuẩn hóa 0..1) từ trình cắt ảnh."""
    if not payload or not isinstance(payload, str):
        return None
    text = payload.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    try:
        x = float(data["x"])
        y = float(data["y"])
        w = float(data["w"])
        h = float(data["h"])
    except (KeyError, TypeError, ValueError):
        return None
    x = max(0.0, min(0.98, x))
    y = max(0.0, min(0.98, y))
    w = max(0.02, min(1.0 - x, w))
    h = max(0.02, min(1.0 - y, h))
    return x, y, w, h


def crop_image_by_normalized_box(
    orig_path: str | None,
    box: tuple[float, float, float, float],
) -> str:
    """Cắt ảnh gốc ở độ phân giải đầy đủ theo hộp tọa độ chuẩn hóa (0..1), giữ nguyên phần mở rộng."""
    if not orig_path or not Path(orig_path).is_file():
        raise ValueError("Chưa có ảnh gốc để cắt")

    x, y, w, h = box
    orig_p = Path(orig_path)
    ext = orig_p.suffix.lower() if orig_p.suffix else ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"

    with Image.open(orig_p) as raw:
        im = ImageOps.exif_transpose(raw)
        iw, ih = im.size
        left = max(0, min(iw - 2, int(round(x * iw))))
        top = max(0, min(ih - 2, int(round(y * ih))))
        right = max(left + 2, min(iw, int(round((x + w) * iw))))
        bottom = max(top + 2, min(ih, int(round((y + h) * ih))))
        cropped = im.crop((left, top, right, bottom))

    out_dir = Path(media_studio.STUDIO_DIR) / "crops"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{orig_p.stem}_crop_{uuid.uuid4().hex[:8]}{ext}"

    if ext in (".jpg", ".jpeg"):
        if cropped.mode in ("RGBA", "LA") or (cropped.mode == "P" and "transparency" in cropped.info):
            rgba = cropped.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            cropped = bg
        elif cropped.mode != "RGB":
            cropped = cropped.convert("RGB")
        cropped.save(out_path, format="JPEG", quality=95, optimize=True)
    elif ext == ".webp":
        cropped.save(out_path, format="WEBP", quality=92)
    else:
        cropped.save(out_path, format="PNG", optimize=True)

    return str(out_path)
