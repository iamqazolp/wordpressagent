"""
ui/mini_image_editor.py — Trình chỉnh sửa ảnh gọn nhẹ dùng chung cho các tab:
- Tab Tạo bài (chỉnh nhanh ảnh đã tải lên trước khi đăng)
- Tab Kho bài viết (chỉnh nhanh và ghi đè ảnh trong kho)
- Tab Trên WordPress (chỉnh ảnh của bài WordPress và ghi đè giữ nguyên URL)

Chỉ điều phối giao diện; toàn bộ xử lý ảnh và gọi WordPress nằm ở services/media_studio.py.
"""
from __future__ import annotations

import dataclasses
import html
import logging
import uuid
from pathlib import Path
from typing import Any

import gradio as gr
from PIL import Image

from services import media_studio
from services.errors import ServiceError
from services.media_studio import EditParams, EditResult, RESIZE_PRESETS, RemoteMediaItem
from ui.common import extract_file_paths, extract_gallery_paths, extract_id_from_choice, friendly_error
from ui.icons import icon_path, status_badge, svg_icon

logger = logging.getLogger(__name__)

# ── Nhãn tiếng Việt rõ ràng, không dùng thuật ngữ kỹ thuật ──────────────────

COMPARE_HEADER_HTML: str = '<div class="wpa-compare-hdr"><span>Trước</span><span>Sau</span></div>'

AI_MODE_CHOICES: list[str] = [
    "Tắt",
    "Làm nét (giữ cỡ)",
    "Phóng to 2x",
    "Phóng to 4x",
]
AI_MODE_MAP: dict[str, str] = {
    "Tắt": "off",
    "Làm nét (giữ cỡ)": "enhance_1x",
    "Phóng to 2x": "upscale_2x",
    "Phóng to 4x": "upscale_4x",
}
AI_MODE_TO_FACTOR: dict[str, float] = {
    "off": 1.0,
    "enhance_1x": 1.0,
    "upscale_2x": 2.0,
    "upscale_4x": 4.0,
}

PRESET_CHOICES: list[str] = [
    "Giữ nguyên",
    "800×800",
    "1000×1000",
    "1200×1200",
    "1200×900",
    "1920×1080",
    "Tùy chỉnh",
]
PRESET_LABEL_TO_KEY: dict[str, str] = {
    "Giữ nguyên": "keep",
    "800×800": "800x800",
    "1000×1000": "1000x1000",
    "1200×1200": "1200x1200",
    "1200×900": "1200x900",
    "1920×1080": "1920x1080",
    "Tùy chỉnh": "custom",
}

FIT_MODE_CHOICES: list[str] = [
    "Thêm viền trắng",
    "Thêm viền trong suốt",
    "Giữ tỷ lệ vừa khung",
    "Cắt giữa đầy khung",
    "Kéo giãn",
]
FIT_MODE_MAP: dict[str, tuple[str, str]] = {
    "Thêm viền trắng": ("contain_pad", "white"),
    "Thêm viền trong suốt": ("contain_pad", "transparent"),
    "Giữ tỷ lệ vừa khung": ("fit", "white"),
    "Cắt giữa đầy khung": ("cover", "white"),
    "Kéo giãn": ("stretch", "white"),
}
_LEGACY_FIT_ALIASES: dict[str, tuple[str, str]] = {
    "Đệm nền trắng": ("contain_pad", "white"),
    "Đệm trong suốt": ("contain_pad", "transparent"),
    "Vừa khung": ("fit", "white"),
    "Cắt phủ kín": ("cover", "white"),
}

DEFAULT_QUALITY: int = 82
DEFAULT_SHARPNESS: float = 0.0
DEFAULT_TRANSFORM: dict[str, Any] = {"rotate_deg": 0, "flip_h": False, "flip_v": False}
COMPRESSION_INFO: str = "Giảm để nhẹ dung lượng, không làm nét ảnh"


# ── Tiện ích định dạng & chuyển đổi tham số ──────────────────────────────────

def pos_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        n = int(round(float(val)))
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def fmt_kb(num_bytes: int) -> str:
    if not num_bytes or num_bytes <= 0:
        return "0 KB"
    kb = num_bytes / 1024.0
    return f"{kb:.1f} KB" if kb < 1024 else f"{kb / 1024.0:.2f} MB"


def probe_image_meta(path: str | None) -> tuple[int, int, int, str]:
    """Đọc nhanh (width, height, bytes, format) của ảnh trên đĩa."""
    if not path:
        return 0, 0, 0, ""
    p = Path(path)
    if not p.is_file():
        return 0, 0, 0, ""
    size_bytes = p.stat().st_size
    ext = p.suffix.lstrip(".").upper()
    try:
        with Image.open(p) as im:
            w, h = im.size
            fmt = (im.format or ext).upper()
            return w, h, size_bytes, fmt
    except Exception:
        return 0, 0, size_bytes, ext


def format_status_html(kind: str, message: str, detail: str = "") -> str:
    """Render dòng trạng thái gọn gàng với badge SVG, không dùng emoji."""
    badge_html = status_badge(kind, message)
    if detail:
        safe_detail = html.escape(str(detail))
        return f'<div class="wpa-studio-bar">{badge_html}<span class="wpa-studio-detail">{safe_detail}</span></div>'
    return f'<div class="wpa-studio-bar">{badge_html}</div>'


def format_meta_html(
    orig_path: str | None = None,
    edit_result: EditResult | None = None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None = None,
) -> str:
    """Render thanh thông số kích thước, dung lượng, nhãn Real-ESRGAN AI (chỉ khi chạy AI) và URL WP."""
    parts: list[str] = []
    if edit_result and edit_result.success:
        orig_txt = f"{edit_result.orig_width}×{edit_result.orig_height} ({fmt_kb(edit_result.orig_bytes)})"
        new_txt = f"{edit_result.new_width}×{edit_result.new_height} ({fmt_kb(edit_result.new_bytes)})"
        new_fmt = (edit_result.new_format or "").upper()
        fmt_suffix = f" · {new_fmt}" if new_fmt else ""
        parts.append(
            f'<span class="wpa-studio-meta-item">'
            f'{html.escape(orig_txt)} -> {html.escape(new_txt + fmt_suffix)}'
            f'</span>'
        )
        if (edit_result.upscale_engine or "").strip() == "Real-ESRGAN AI":
            parts.append(status_badge("info", "Real-ESRGAN AI"))
    elif orig_path:
        w, h, nbytes, fmt = probe_image_meta(orig_path)
        if w and h:
            orig_txt = f"{w}×{h} ({fmt_kb(nbytes)})" + (f" · {fmt}" if fmt else "")
        else:
            orig_txt = Path(orig_path).name
        parts.append(
            f'<span class="wpa-studio-meta-item">'
            f'<span class="wpa-studio-meta-label">Gốc</span> {html.escape(orig_txt)}'
            f'</span>'
        )
    else:
        parts.append('<span class="wpa-studio-meta-label">Chưa chọn ảnh</span>')

    wp_url = ""
    wp_id = None
    if isinstance(active_wp_item, RemoteMediaItem):
        wp_url = active_wp_item.url
        wp_id = active_wp_item.id
    elif isinstance(active_wp_item, dict):
        wp_url = str(active_wp_item.get("url") or "")
        wp_id = active_wp_item.get("id")

    if wp_url:
        link_ico = svg_icon("link", size=14)
        id_tag = f"#{wp_id} · " if wp_id else ""
        parts.append(
            f'<span class="wpa-studio-meta-item">'
            f'{link_ico} {status_badge("ok", "Giữ nguyên URL")} '
            f'<span class="wpa-url-pill">{html.escape(id_tag + wp_url)}</span>'
            f'</span>'
        )

    return f'<div class="wpa-studio-meta">{"".join(parts)}</div>'


def resolve_slider_pair(
    orig_path: str | None,
    edited_path: str | None,
) -> tuple[str, str] | None:
    """Luôn trả về cặp soi chi tiết 100% khi có ảnh đã chỉnh sửa; rơi về (orig, edited) nếu lỗi."""
    if not orig_path:
        return None
    if not edited_path or not Path(edited_path).is_file():
        return (orig_path, orig_path)
    if hasattr(media_studio, "make_detail_comparison"):
        try:
            left_crop, right_crop = media_studio.make_detail_comparison(orig_path, edited_path)
            if left_crop and right_crop:
                return (str(left_crop), str(right_crop))
        except Exception as e:
            logger.warning("Không thể tạo ảnh soi chi tiết 100%%: %s", e)
    return (orig_path, edited_path)


def save_cropped_editor_image(editor_val: Any, active_original: str | None = None) -> str:
    """
    Trích xuất ảnh đã cắt từ gr.ImageEditor (dict composite/background, filepath, PIL Image hoặc ndarray)
    và lưu vào media_studio.STUDIO_DIR/crops giữ nguyên phần mở rộng gốc (để URL WP không đổi).
    """
    raw = editor_val
    if isinstance(editor_val, dict):
        raw = editor_val.get("composite")
        if raw is None or raw == "":
            raw = editor_val.get("background")

    if raw is None or raw == "":
        raise ValueError("Chưa có ảnh để cắt")

    if isinstance(raw, (str, Path)):
        src_path = Path(raw)
        if not src_path.is_file():
            raise ValueError("Không tìm thấy file ảnh đã cắt")
        with Image.open(src_path) as opened:
            im = opened.copy()
    elif isinstance(raw, Image.Image):
        im = raw.copy()
    elif hasattr(raw, "shape"):
        im = Image.fromarray(raw)
    else:
        raise ValueError("Định dạng dữ liệu ảnh cắt không hợp lệ")

    orig_p = Path(active_original) if active_original else None
    ext = orig_p.suffix.lower() if (orig_p and orig_p.suffix) else ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    stem = orig_p.stem if (orig_p and orig_p.stem) else "cropped"

    out_dir = Path(media_studio.STUDIO_DIR) / "crops"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{stem}_crop_{uuid.uuid4().hex[:8]}{ext}"

    if ext in (".jpg", ".jpeg"):
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        im.save(out_path, format="JPEG", quality=95, optimize=True)
    elif ext == ".webp":
        im.save(out_path, format="WEBP", quality=92)
    else:
        im.save(out_path, format="PNG", optimize=True)

    return str(out_path)


def on_preset_change(preset_label: str, cur_w: Any, cur_h: Any):
    """Tự động điền chiều rộng / chiều cao khi đổi preset kích thước."""
    key = PRESET_LABEL_TO_KEY.get(preset_label, "keep")
    dims = RESIZE_PRESETS.get(key)
    if dims is not None:
        return gr.update(value=dims[0]), gr.update(value=dims[1])
    if key == "keep":
        return gr.update(value=0), gr.update(value=0)
    w = pos_int(cur_w) or 1000
    h = pos_int(cur_h) or 1000
    return gr.update(value=w), gr.update(value=h)


def lookup_fit_mode(fit_mode_label: str) -> tuple[str, str]:
    if fit_mode_label in FIT_MODE_MAP:
        return FIT_MODE_MAP[fit_mode_label]
    return _LEGACY_FIT_ALIASES.get(fit_mode_label, ("contain_pad", "white"))


def make_edit_params(**kwargs: Any) -> EditParams:
    """Tạo EditParams an toàn, hỗ trợ cả trường ai_mode."""
    valid_fields = {f.name for f in dataclasses.fields(EditParams)}
    filtered = {k: v for k, v in kwargs.items() if k in valid_fields}
    return EditParams(**filtered)


def build_mini_edit_params(
    preset_label: str,
    width: Any,
    height: Any,
    fit_mode_label: str,
    ai_mode_label: str,
    quality: int | float,
    transform_state: dict[str, Any] | None = None,
) -> EditParams:
    """Chuyển thông số của Mini Image Editor sang EditParams chuẩn."""
    preset_key = PRESET_LABEL_TO_KEY.get(preset_label, "keep")
    w = pos_int(width)
    h = pos_int(height)

    preset_dims = RESIZE_PRESETS.get(preset_key)
    if preset_dims is not None:
        pw, ph = preset_dims
        if (w and w != pw) or (h and h != ph):
            preset_key = "custom"
        else:
            w, h = pw, ph
    elif preset_key == "keep":
        w, h = None, None

    fit_mode, pad_color = lookup_fit_mode(fit_mode_label)
    ai_mode = AI_MODE_MAP.get(ai_mode_label, "off")
    upscale_factor = AI_MODE_TO_FACTOR.get(ai_mode, 1.0)

    tf = transform_state or DEFAULT_TRANSFORM
    rotate_deg = int(tf.get("rotate_deg", 0)) % 360
    flip_h = bool(tf.get("flip_h", False))
    flip_v = bool(tf.get("flip_v", False))

    q = max(60, min(100, int(round(float(quality if quality is not None else DEFAULT_QUALITY)))))

    return make_edit_params(
        resize_preset=preset_key,
        width=w,
        height=h,
        fit_mode=fit_mode,
        pad_color=pad_color,
        ai_mode=ai_mode,
        upscale_factor=upscale_factor,
        sharpness=DEFAULT_SHARPNESS,
        clarity=0.0,
        brightness=1.0,
        contrast=1.0,
        saturation=1.0,
        denoise=False,
        rotate_deg=rotate_deg,
        flip_h=flip_h,
        flip_v=flip_v,
        crop_ratio="original",
        remove_bg=False,
        watermark_site=None,
        output_format="keep",
        quality=q,
    )


def make_indexed_choices(paths: list[str]) -> list[str]:
    """Tạo danh sách chọn dạng '#1 - quat-1.jpg', '#2 - quat-2.jpg'."""
    return [f"#{idx + 1} - {Path(p).name}" for idx, p in enumerate(paths)]


def parse_indexed_choice(choice: str | None, total: int) -> int:
    """Đổi '#2 - ten.jpg' sang chỉ số 0-based (giới hạn an toàn trong 0..total-1)."""
    if total <= 0:
        return 0
    if choice and choice.startswith("#"):
        try:
            idx = int(choice.split(" - ", 1)[0].lstrip("#").strip()) - 1
            if 0 <= idx < total:
                return idx
        except (ValueError, IndexError):
            pass
    return 0


# ── Handlers thuần cho Mini Editor ───────────────────────────────────────────

def on_mini_select_image(
    choice: str | None,
    paths: list[str] | None,
):
    items = list(paths or [])
    if not items:
        return (
            "",
            "",
            dict(DEFAULT_TRANSFORM),
            None,
            None,
            format_meta_html(None),
            format_status_html("neutral", "Chưa có ảnh"),
        )
    idx = parse_indexed_choice(choice, len(items))
    selected = items[idx]
    return (
        selected,
        "",
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(selected, ""),
        selected,
        format_meta_html(selected),
        format_status_html("info", f"Đang chọn ảnh #{idx + 1}", Path(selected).name),
    )


def on_mini_apply(
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    transform_state: dict[str, Any] | None,
    preset_label: str,
    width: Any,
    height: Any,
    fit_mode_label: str,
    ai_mode_label: str,
    quality: int | float,
):
    if not active_original:
        return (
            "",
            None,
            format_meta_html(None, None, active_wp_item),
            format_status_html("warn", "Chưa chọn ảnh"),
        )

    params = build_mini_edit_params(
        preset_label=preset_label,
        width=width,
        height=height,
        fit_mode_label=fit_mode_label,
        ai_mode_label=ai_mode_label,
        quality=quality,
        transform_state=transform_state,
    )
    try:
        res = media_studio.edit_image(active_original, params)
    except ServiceError as e:
        return (
            "",
            resolve_slider_pair(active_original, ""),
            format_meta_html(active_original, None, active_wp_item),
            format_status_html("err", "Lỗi xử lý", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi xử lý ảnh trong Mini Image Editor")
        return (
            "",
            resolve_slider_pair(active_original, ""),
            format_meta_html(active_original, None, active_wp_item),
            format_status_html("err", "Lỗi xử lý", str(e)),
        )

    if not res.success or not res.output_path:
        return (
            "",
            resolve_slider_pair(active_original, ""),
            format_meta_html(active_original, res, active_wp_item),
            format_status_html("err", "Không thể xử lý", res.error or "Lỗi không xác định"),
        )

    return (
        res.output_path,
        resolve_slider_pair(active_original, res.output_path),
        format_meta_html(active_original, res, active_wp_item),
        format_status_html("ok", "Đã áp dụng chỉnh sửa", f"{res.new_width}×{res.new_height} ({fmt_kb(res.new_bytes)})"),
    )


def on_mini_apply_crop(
    crop_val: Any,
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
):
    """Lưu ảnh đã cắt từ khung Cắt ảnh tương tác và cập nhật trạng thái Mini Editor."""
    if not active_original and not crop_val:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_meta_html(None, None, active_wp_item),
            format_status_html("warn", "Chưa chọn ảnh"),
        )
    try:
        cropped_path = save_cropped_editor_image(crop_val, active_original)
    except Exception as e:
        logger.exception("Lỗi cắt ảnh trong Mini Image Editor")
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_meta_html(active_original, None, active_wp_item),
            format_status_html("err", "Cắt ảnh thất bại", str(e)),
        )

    w, h, nbytes, _ = probe_image_meta(cropped_path)
    return (
        cropped_path,
        cropped_path,
        dict(DEFAULT_TRANSFORM),
        (cropped_path, cropped_path),
        cropped_path,
        format_meta_html(cropped_path, None, active_wp_item),
        format_status_html("ok", "Đã cắt ảnh", f"{w}×{h} ({fmt_kb(nbytes)})"),
    )


def on_mini_quick_transform(
    action: str,
    transform_state: dict[str, Any] | None,
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    preset_label: str,
    width: Any,
    height: Any,
    fit_mode_label: str,
    ai_mode_label: str,
    quality: int | float,
):
    tf = dict(DEFAULT_TRANSFORM)
    if transform_state:
        tf.update(transform_state)
    if action == "rotate_ccw":
        tf["rotate_deg"] = (int(tf.get("rotate_deg", 0)) - 90) % 360
    elif action == "rotate_cw":
        tf["rotate_deg"] = (int(tf.get("rotate_deg", 0)) + 90) % 360
    elif action == "flip_h":
        tf["flip_h"] = not bool(tf.get("flip_h", False))

    if not active_original:
        return (
            tf,
            "",
            None,
            format_meta_html(None, None, active_wp_item),
            format_status_html("warn", "Chưa chọn ảnh"),
        )

    edited_path, slider_val, meta_html, status_html = on_mini_apply(
        active_original,
        active_wp_item,
        tf,
        preset_label,
        width,
        height,
        fit_mode_label,
        ai_mode_label,
        quality,
    )
    return tf, edited_path, slider_val, meta_html, status_html


def on_mini_reset(
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
):
    slider_val = (active_original, active_original) if active_original else None
    return (
        dict(DEFAULT_TRANSFORM),
        "",
        slider_val,
        active_original or None,
        format_meta_html(active_original, None, active_wp_item),
        format_status_html("neutral", "Đã đặt lại"),
        "Tắt",
        "Giữ nguyên",
        0,
        0,
        "Thêm viền trắng",
        DEFAULT_QUALITY,
    )


def sync_paths_to_mini(
    new_paths: list[str],
    current_paths: list[str] | None,
    current_choice: str | None,
):
    """Đồng bộ danh sách ảnh mới vào Mini Editor mà không xóa trạng thái nếu danh sách không đổi."""
    clean_new = [p for p in (new_paths or []) if p]
    clean_cur = list(current_paths or [])
    if clean_new == clean_cur:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )
    if not clean_new:
        return (
            [],
            gr.update(choices=[], value=None),
            "",
            "",
            dict(DEFAULT_TRANSFORM),
            None,
            None,
            format_meta_html(None),
            format_status_html("neutral", "Chưa có ảnh"),
        )
    choices = make_indexed_choices(clean_new)
    idx = parse_indexed_choice(current_choice, len(clean_new))
    selected = clean_new[idx]
    return (
        clean_new,
        gr.update(choices=choices, value=choices[idx]),
        selected,
        "",
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(selected, ""),
        selected,
        format_meta_html(selected),
        format_status_html("info", f"Đã nạp {len(clean_new)} ảnh", Path(selected).name),
    )


# ── Handlers lưu cho Tab Tạo bài ─────────────────────────────────────────────

def on_save_one_create(
    paths: list[str] | None,
    picker_choice: str | None,
    active_edited: str | None,
):
    items = list(paths or [])
    if not items:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Chưa có ảnh trong bài"),
        )
    if not active_edited or not Path(active_edited).is_file():
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Bấm Áp dụng chỉnh sửa trước khi lưu"),
        )
    idx = parse_indexed_choice(picker_choice, len(items))
    updated = list(items)
    updated[idx] = active_edited
    choices = make_indexed_choices(updated)
    return (
        updated,
        updated,
        gr.update(choices=choices, value=choices[idx]),
        active_edited,
        "",
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(active_edited, ""),
        active_edited,
        format_meta_html(active_edited),
        format_status_html("ok", f"Đã lưu ảnh #{idx + 1} vào bài", Path(active_edited).name),
    )


def on_save_all_create(
    paths: list[str] | None,
    transform_state: dict[str, Any] | None,
    preset_label: str,
    width: Any,
    height: Any,
    fit_mode_label: str,
    ai_mode_label: str,
    quality: int | float,
):
    items = list(paths or [])
    if not items:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Chưa có ảnh trong bài"),
        )
    params = build_mini_edit_params(
        preset_label=preset_label,
        width=width,
        height=height,
        fit_mode_label=fit_mode_label,
        ai_mode_label=ai_mode_label,
        quality=quality,
        transform_state=transform_state,
    )
    try:
        results = media_studio.edit_image_batch(items, params)
    except Exception as e:
        logger.exception("Lỗi xử lý tất cả ảnh ở tab Tạo bài")
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lỗi xử lý hàng loạt", str(e)),
        )

    updated: list[str] = []
    ok_count = 0
    for orig, res in zip(items, results):
        if res.success and res.output_path:
            updated.append(res.output_path)
            ok_count += 1
        else:
            updated.append(orig)
    choices = make_indexed_choices(updated)
    first = updated[0]
    kind = "ok" if ok_count == len(items) else ("warn" if ok_count > 0 else "err")
    return (
        updated,
        updated,
        gr.update(choices=choices, value=choices[0]),
        first,
        "",
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(first, ""),
        first,
        format_meta_html(first),
        format_status_html(kind, f"Đã cập nhật {ok_count}/{len(items)} ảnh vào bài"),
    )


# ── Handlers lưu cho Tab Kho bài viết ────────────────────────────────────────

def on_save_one_history(
    post_choice: str | None,
    paths: list[str] | None,
    picker_choice: str | None,
    active_edited: str | None,
):
    post_id = extract_id_from_choice(post_choice)
    items = list(paths or [])
    if not post_id:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Chưa chọn bài viết"),
        )
    if not items:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Bài viết chưa có ảnh"),
        )
    if not active_edited or not Path(active_edited).is_file():
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Bấm Áp dụng chỉnh sửa trước khi lưu"),
        )

    idx = parse_indexed_choice(picker_choice, len(items))
    try:
        updated = media_studio.replace_post_image(post_id, idx, active_edited)
    except ServiceError as e:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lưu ảnh thất bại", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi ghi đè ảnh trong kho bài viết")
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lưu ảnh thất bại", str(e)),
        )

    choices = make_indexed_choices(updated)
    safe_idx = min(idx, max(0, len(updated) - 1))
    current_path = updated[safe_idx] if updated else ""
    return (
        updated if updated else None,
        updated,
        gr.update(choices=choices, value=choices[safe_idx] if choices else None),
        current_path,
        "",
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(current_path, ""),
        current_path or None,
        format_meta_html(current_path),
        format_status_html("ok", f"Đã lưu đè ảnh #{safe_idx + 1} vào kho", Path(current_path).name if current_path else ""),
    )


def on_save_all_history(
    post_choice: str | None,
    paths: list[str] | None,
    transform_state: dict[str, Any] | None,
    preset_label: str,
    width: Any,
    height: Any,
    fit_mode_label: str,
    ai_mode_label: str,
    quality: int | float,
):
    post_id = extract_id_from_choice(post_choice)
    items = list(paths or [])
    if not post_id:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Chưa chọn bài viết"),
        )
    if not items:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Bài viết chưa có ảnh"),
        )

    params = build_mini_edit_params(
        preset_label=preset_label,
        width=width,
        height=height,
        fit_mode_label=fit_mode_label,
        ai_mode_label=ai_mode_label,
        quality=quality,
        transform_state=transform_state,
    )
    try:
        results = media_studio.edit_image_batch(items, params)
        next_paths: list[str] = []
        ok_count = 0
        for orig, res in zip(items, results):
            if res.success and res.output_path:
                next_paths.append(res.output_path)
                ok_count += 1
            else:
                next_paths.append(orig)
        updated = media_studio.replace_all_post_images(post_id, next_paths)
    except ServiceError as e:
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lưu hàng loạt thất bại", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi lưu hàng loạt ảnh vào kho bài viết")
        return (
            gr.update(),
            items,
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lưu hàng loạt thất bại", str(e)),
        )

    choices = make_indexed_choices(updated)
    first = updated[0] if updated else ""
    kind = "ok" if ok_count == len(items) else ("warn" if ok_count > 0 else "err")
    return (
        updated if updated else None,
        updated,
        gr.update(choices=choices, value=choices[0] if choices else None),
        first,
        "",
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(first, ""),
        first or None,
        format_meta_html(first),
        format_status_html(kind, f"Đã lưu đè {ok_count}/{len(items)} ảnh vào kho"),
    )


# ── Builder tái sử dụng ──────────────────────────────────────────────────────

def build_mini_editor(
    mode: str = "create",
    show_picker: bool = True,
    slider_height: int = 340,
    initial_paths: list[str] | None = None,
    layout: str = "horizontal",
    hide_picker: bool = False,
) -> dict[str, Any]:
    """
    Dựng Mini Image Editor gọn nhẹ.

    mode:
      - "create": Tab Tạo bài ("Lưu ảnh này vào bài" / "Áp dụng cho tất cả ảnh")
      - "history": Tab Kho bài viết ("Lưu đè ảnh này vào kho" / "Áp dụng cho tất cả ảnh")
      - "wp_remote": Tab Trên WordPress ("Ghi đè giữ URL" / "Khôi phục gốc")
    layout:
      - "horizontal": So sánh/Cắt ảnh bên trái, điều khiển gọn bên phải (~460px chiều cao)
      - "vertical": Xếp dọc một cột
    """
    init_list = [p for p in (initial_paths or []) if p]
    init_choices = make_indexed_choices(init_list)
    init_first = init_list[0] if init_list else ""
    init_status = (
        format_status_html("info", f"Đã nạp {len(init_list)} ảnh", Path(init_first).name)
        if init_first
        else format_status_html("neutral", "Chưa chọn ảnh")
    )

    paths_state = gr.State(init_list)
    source_original_state = gr.State(init_first)
    active_original_state = gr.State(init_first)
    active_edited_state = gr.State("")
    active_wp_item_state = gr.State(None)
    transform_state = gr.State(dict(DEFAULT_TRANSFORM))

    picker = None
    save_one_btn = None
    save_all_btn = None
    replace_wp_btn = None
    restore_wp_btn = None

    def _build_picker():
        if not show_picker:
            return None
        return gr.Dropdown(
            label="Chọn ảnh cần chỉnh",
            choices=init_choices,
            value=init_choices[0] if init_choices else None,
            interactive=True,
            elem_classes=["wpa-vlist-paired-picker"] if hide_picker else None,
        )

    def _build_canvas_tabs():
        with gr.Tabs():
            with gr.TabItem("So sánh"):
                gr.HTML(COMPARE_HEADER_HTML)
                sl = gr.ImageSlider(
                    show_label=False,
                    type="filepath",
                    value=(init_first, init_first) if init_first else None,
                    slider_position=50,
                    height=slider_height,
                    interactive=False,
                )
            with gr.TabItem("Cắt ảnh"):
                with gr.Column(elem_classes=["wpa-crop-host"]):
                    ce = gr.ImageEditor(
                        type="filepath",
                        value=init_first or None,
                        transforms=("crop",),
                        layers=False,
                        sources=(),
                        show_label=False,
                        height=slider_height,
                        interactive=True,
                    )
                    with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                        ac_btn = gr.Button(
                            "Áp dụng cắt",
                            variant="secondary",
                            icon=icon_path("crop"),
                            size="sm",
                            scale=0,
                            elem_classes=["wpa-crop-commit-btn"],
                        )
        return sl, ce, ac_btn

    def _build_quick_transform():
        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
            r_ccw = gr.Button("Xoay trái", variant="secondary", icon=icon_path("rotate-ccw"), size="sm", scale=0)
            r_cw = gr.Button("Xoay phải", variant="secondary", icon=icon_path("rotate-cw"), size="sm", scale=0)
            f_h = gr.Button("Lật ngang", variant="secondary", icon=icon_path("flip-h"), size="sm", scale=0)
            rst = gr.Button("Đặt lại", variant="secondary", icon=icon_path("undo"), size="sm", scale=0)
        return r_ccw, r_cw, f_h, rst

    def _build_controls():
        ai_radio = gr.Radio(
            label="Làm nét AI",
            choices=AI_MODE_CHOICES,
            value="Tắt",
        )
        with gr.Row(equal_height=False):
            p_dd = gr.Dropdown(
                label="Kích thước",
                choices=PRESET_CHOICES,
                value="Giữ nguyên",
                min_width=120,
            )
            f_dd = gr.Dropdown(
                label="Cách đặt vào khung",
                choices=FIT_MODE_CHOICES,
                value="Thêm viền trắng",
                min_width=135,
            )
        with gr.Row(equal_height=False):
            w_num = gr.Number(label="Rộng (px)", value=0, precision=0, minimum=0, min_width=90)
            h_num = gr.Number(label="Cao (px)", value=0, precision=0, minimum=0, min_width=90)

        q_slider = gr.Slider(
            label="Mức nén file",
            minimum=60,
            maximum=100,
            step=1,
            value=DEFAULT_QUALITY,
            info=COMPRESSION_INFO,
        )

        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
            ap_btn = gr.Button(
                "Áp dụng chỉnh sửa",
                variant="secondary",
                icon=icon_path("sparkles"),
                size="sm",
                scale=0,
            )

        s_one = None
        s_all = None
        r_wp = None
        rs_wp = None

        if mode == "create":
            with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                s_one = gr.Button(
                    "Lưu ảnh này vào bài",
                    variant="primary",
                    icon=icon_path("save"),
                    size="sm",
                    scale=0,
                )
                s_all = gr.Button(
                    "Áp dụng cho tất cả ảnh",
                    variant="secondary",
                    icon=icon_path("layers"),
                    size="sm",
                    scale=0,
                )
        elif mode == "history":
            with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                s_one = gr.Button(
                    "Lưu đè ảnh này vào kho",
                    variant="primary",
                    icon=icon_path("save"),
                    size="sm",
                    scale=0,
                )
                s_all = gr.Button(
                    "Áp dụng cho tất cả ảnh",
                    variant="secondary",
                    icon=icon_path("layers"),
                    size="sm",
                    scale=0,
                )
        elif mode == "wp_remote":
            with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                r_wp = gr.Button(
                    "Ghi đè giữ URL",
                    variant="primary",
                    icon=icon_path("upload"),
                    size="sm",
                    scale=0,
                )
                rs_wp = gr.Button(
                    "Khôi phục gốc",
                    variant="secondary",
                    icon=icon_path("undo"),
                    size="sm",
                    scale=0,
                )

        st_html = gr.HTML(value=init_status)
        return ai_radio, p_dd, f_dd, w_num, h_num, q_slider, ap_btn, s_one, s_all, r_wp, rs_wp, st_html

    is_horizontal = (layout or "horizontal").strip().lower() != "vertical"
    root_classes = ["wpa-mini-editor", "wpa-mini-editor-horizontal"] if is_horizontal else ["wpa-mini-editor"]

    with gr.Column(elem_classes=root_classes):
        if is_horizontal:
            with gr.Row(equal_height=False):
                with gr.Column(scale=6, min_width=360):
                    slider, crop_editor, apply_crop_btn = _build_canvas_tabs()
                    btn_rot_ccw, btn_rot_cw, btn_flip_h, btn_reset = _build_quick_transform()
                    meta_html = gr.HTML(value=format_meta_html(init_first or None))
                with gr.Column(scale=5, min_width=300):
                    picker = _build_picker()
                    (
                        ai_mode_radio,
                        preset_dd,
                        fit_mode_dd,
                        width_num,
                        height_num,
                        quality_slider,
                        apply_btn,
                        save_one_btn,
                        save_all_btn,
                        replace_wp_btn,
                        restore_wp_btn,
                        status_html,
                    ) = _build_controls()
        else:
            picker = _build_picker()
            slider, crop_editor, apply_crop_btn = _build_canvas_tabs()
            meta_html = gr.HTML(value=format_meta_html(init_first or None))
            btn_rot_ccw, btn_rot_cw, btn_flip_h, btn_reset = _build_quick_transform()
            (
                ai_mode_radio,
                preset_dd,
                fit_mode_dd,
                width_num,
                height_num,
                quality_slider,
                apply_btn,
                save_one_btn,
                save_all_btn,
                replace_wp_btn,
                restore_wp_btn,
                status_html,
            ) = _build_controls()

    # ── Gắn kết sự kiện nội bộ ───────────────────────────────────────────────
    control_inputs = [
        preset_dd,
        width_num,
        height_num,
        fit_mode_dd,
        ai_mode_radio,
        quality_slider,
    ]

    preset_dd.change(
        fn=on_preset_change,
        inputs=[preset_dd, width_num, height_num],
        outputs=[width_num, height_num],
    )

    if picker is not None:
        picker.input(
            fn=on_mini_select_image,
            inputs=[picker, paths_state],
            outputs=[
                active_original_state,
                active_edited_state,
                transform_state,
                slider,
                crop_editor,
                meta_html,
                status_html,
            ],
        ).then(
            fn=lambda orig: orig,
            inputs=[active_original_state],
            outputs=[source_original_state],
        )

    apply_btn.click(
        fn=on_mini_apply,
        inputs=[
            active_original_state,
            active_wp_item_state,
            transform_state,
            *control_inputs,
        ],
        outputs=[active_edited_state, slider, meta_html, status_html],
    )

    apply_crop_btn.click(
        fn=on_mini_apply_crop,
        inputs=[crop_editor, active_original_state, active_wp_item_state],
        outputs=[
            active_original_state,
            active_edited_state,
            transform_state,
            slider,
            crop_editor,
            meta_html,
            status_html,
        ],
    )

    for btn, act in (
        (btn_rot_ccw, "rotate_ccw"),
        (btn_rot_cw, "rotate_cw"),
        (btn_flip_h, "flip_h"),
    ):
        btn.click(
            fn=lambda tf, orig, wp_it, *args, _act=act: on_mini_quick_transform(_act, tf, orig, wp_it, *args),
            inputs=[
                transform_state,
                active_original_state,
                active_wp_item_state,
                *control_inputs,
            ],
            outputs=[transform_state, active_edited_state, slider, meta_html, status_html],
        )

    def _on_mini_reset_to_source(src_orig, cur_orig, wp_it):
        true_orig = src_orig or cur_orig or ""
        return (true_orig, *on_mini_reset(true_orig, wp_it))

    btn_reset.click(
        fn=_on_mini_reset_to_source,
        inputs=[source_original_state, active_original_state, active_wp_item_state],
        outputs=[
            active_original_state,
            transform_state,
            active_edited_state,
            slider,
            crop_editor,
            meta_html,
            status_html,
            ai_mode_radio,
            preset_dd,
            width_num,
            height_num,
            fit_mode_dd,
            quality_slider,
        ],
    )

    return {
        "paths_state": paths_state,
        "source_original_state": source_original_state,
        "active_original_state": active_original_state,
        "active_edited_state": active_edited_state,
        "active_wp_item_state": active_wp_item_state,
        "transform_state": transform_state,
        "picker": picker,
        "slider": slider,
        "crop_editor": crop_editor,
        "apply_crop_btn": apply_crop_btn,
        "meta_html": meta_html,
        "btn_rot_ccw": btn_rot_ccw,
        "btn_rot_cw": btn_rot_cw,
        "btn_flip_h": btn_flip_h,
        "btn_reset": btn_reset,
        "ai_mode_radio": ai_mode_radio,
        "preset_dd": preset_dd,
        "width_num": width_num,
        "height_num": height_num,
        "fit_mode_dd": fit_mode_dd,
        "quality_slider": quality_slider,
        "apply_btn": apply_btn,
        "save_one_btn": save_one_btn,
        "save_all_btn": save_all_btn,
        "replace_wp_btn": replace_wp_btn,
        "restore_wp_btn": restore_wp_btn,
        "status_html": status_html,
        "control_inputs": control_inputs,
    }


def wire_create_mini_editor(mini: dict[str, Any], image_input: gr.File):
    """Kết nối Mini Image Editor với image_input ở tab Tạo bài."""
    ev_img = image_input.change(
        fn=lambda files, cur_paths, cur_choice: sync_paths_to_mini(
            extract_file_paths(files), cur_paths, cur_choice
        ),
        inputs=[image_input, mini["paths_state"], mini["picker"]],
        outputs=[
            mini["paths_state"],
            mini["picker"],
            mini["active_original_state"],
            mini["active_edited_state"],
            mini["transform_state"],
            mini["slider"],
            mini["crop_editor"],
            mini["meta_html"],
            mini["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini["active_original_state"]],
        outputs=[mini["source_original_state"]],
    )

    ev_save_one = mini["save_one_btn"].click(
        fn=on_save_one_create,
        inputs=[
            mini["paths_state"],
            mini["picker"],
            mini["active_edited_state"],
        ],
        outputs=[
            image_input,
            mini["paths_state"],
            mini["picker"],
            mini["active_original_state"],
            mini["active_edited_state"],
            mini["transform_state"],
            mini["slider"],
            mini["crop_editor"],
            mini["meta_html"],
            mini["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini["active_original_state"]],
        outputs=[mini["source_original_state"]],
    )

    ev_save_all = mini["save_all_btn"].click(
        fn=on_save_all_create,
        inputs=[
            mini["paths_state"],
            mini["transform_state"],
            *mini["control_inputs"],
        ],
        outputs=[
            image_input,
            mini["paths_state"],
            mini["picker"],
            mini["active_original_state"],
            mini["active_edited_state"],
            mini["transform_state"],
            mini["slider"],
            mini["crop_editor"],
            mini["meta_html"],
            mini["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini["active_original_state"]],
        outputs=[mini["source_original_state"]],
    )
    return ev_img, ev_save_one, ev_save_all


def wire_history_mini_editor(
    mini: dict[str, Any],
    post_selector: gr.Dropdown,
    images_gallery: gr.Gallery,
) -> None:
    """Kết nối Mini Image Editor với post_selector và images_gallery ở tab Kho bài viết."""
    images_gallery.change(
        fn=lambda gal, cur_paths, cur_choice: sync_paths_to_mini(
            extract_gallery_paths(gal), cur_paths, cur_choice
        ),
        inputs=[images_gallery, mini["paths_state"], mini["picker"]],
        outputs=[
            mini["paths_state"],
            mini["picker"],
            mini["active_original_state"],
            mini["active_edited_state"],
            mini["transform_state"],
            mini["slider"],
            mini["crop_editor"],
            mini["meta_html"],
            mini["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini["active_original_state"]],
        outputs=[mini["source_original_state"]],
    )

    mini["save_one_btn"].click(
        fn=on_save_one_history,
        inputs=[
            post_selector,
            mini["paths_state"],
            mini["picker"],
            mini["active_edited_state"],
        ],
        outputs=[
            images_gallery,
            mini["paths_state"],
            mini["picker"],
            mini["active_original_state"],
            mini["active_edited_state"],
            mini["transform_state"],
            mini["slider"],
            mini["crop_editor"],
            mini["meta_html"],
            mini["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini["active_original_state"]],
        outputs=[mini["source_original_state"]],
    )

    mini["save_all_btn"].click(
        fn=on_save_all_history,
        inputs=[
            post_selector,
            mini["paths_state"],
            mini["transform_state"],
            *mini["control_inputs"],
        ],
        outputs=[
            images_gallery,
            mini["paths_state"],
            mini["picker"],
            mini["active_original_state"],
            mini["active_edited_state"],
            mini["transform_state"],
            mini["slider"],
            mini["crop_editor"],
            mini["meta_html"],
            mini["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini["active_original_state"]],
        outputs=[mini["source_original_state"]],
    )
