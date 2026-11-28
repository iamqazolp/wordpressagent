"""
ui/tab_image_studio.py — Tab Studio ảnh: chỉnh sửa, cắt ảnh, làm nét AI và ghi đè ảnh WordPress giữ nguyên URL.

Chỉ dựng giao diện và điều phối trạng thái UI; toàn bộ xử lý ảnh và gọi WordPress
nằm ở services/media_studio.py và services/sites.py.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import gradio as gr
import pandas as pd

from services import media_studio
from services import sites as site_service
from services.errors import ServiceError
from services.media_studio import EditParams, EditResult, RESIZE_PRESETS, RemoteMediaItem
from ui.common import extract_file_paths, friendly_error
from ui.icons import icon_path, section_header, status_badge, svg_icon
from ui.image_cropper import (
    STUDIO_CROP_BRIDGE_ID,
    crop_image_by_normalized_box,
    parse_crop_box_payload,
    render_interactive_cropper,
)
from ui.image_list import parse_vlist_click, render_vertical_image_list
from ui.mini_image_editor import (
    AI_MODE_CHOICES,
    AI_MODE_MAP,
    AI_MODE_TO_FACTOR,
    COMPARE_HEADER_HTML,
    COMPRESSION_INFO,
    DEFAULT_QUALITY,
    DEFAULT_SHARPNESS,
    DEFAULT_TRANSFORM,
    FIT_MODE_CHOICES,
    FIT_MODE_MAP,
    PRESET_CHOICES,
    PRESET_LABEL_TO_KEY,
    fmt_kb as _fmt_kb,
    format_meta_html,
    format_status_html,
    lookup_fit_mode,
    make_edit_params,
    on_preset_change,
    pos_int as _pos_int,
    probe_image_meta as _probe_image_meta,
    resolve_slider_pair,
    save_cropped_editor_image,
)

logger = logging.getLogger(__name__)

WATERMARK_NONE = "Không dùng"
STUDIO_VLIST_ELEM_ID = "wpa-studio-vlist"

CROP_RATIO_CHOICES: list[str] = ["Gốc", "1:1", "4:3", "16:9", "3:4"]
CROP_RATIO_MAP: dict[str, str] = {
    "Gốc": "original",
    "1:1": "1:1",
    "4:3": "4:3",
    "16:9": "16:9",
    "3:4": "3:4",
}

FORMAT_CHOICES: list[str] = ["Giữ định dạng gốc", "JPG", "WEBP", "PNG"]
FORMAT_MAP: dict[str, str] = {
    "Giữ định dạng gốc": "keep",
    "JPG": "JPEG",
    "WEBP": "WEBP",
    "PNG": "PNG",
}

WP_MEDIA_COLS: list[str] = ["ID", "Tên file", "Kích thước", "URL"]
BATCH_LOCAL_COLS: list[str] = ["File gốc", "Kích thước mới", "Dung lượng", "Trạng thái"]
BATCH_WP_COLS: list[str] = ["ID", "URL giữ nguyên", "Trạng thái", "Chi tiết"]


def _safe_rembg_ready() -> bool:
    try:
        return bool(media_studio.is_rembg_ready())
    except Exception:
        return False


def _safe_ai_ready() -> bool:
    try:
        fn = getattr(media_studio, "is_ai_upscaler_ready", None)
        return bool(fn()) if callable(fn) else False
    except Exception:
        return False


def _safe_plugin_zip() -> str | None:
    try:
        zip_path = media_studio.build_wp_plugin_zip()
        return str(zip_path) if zip_path and Path(zip_path).exists() else None
    except Exception as e:
        logger.warning("Không thể tạo gói plugin ZIP: %s", e)
        return None


def build_edit_params(
    preset_label: str,
    width: Any,
    height: Any,
    fit_mode_label: str,
    crop_ratio_label: str,
    ai_mode_label: str,
    sharpness: float,
    brightness: float,
    contrast: float,
    saturation: float,
    denoise: bool,
    remove_bg: bool,
    watermark_site: str | None,
    output_format_label: str,
    quality: int | float,
    transform_state: dict[str, Any] | None = None,
) -> EditParams:
    """Chuyển đổi giá trị từ các control UI thành EditParams chuẩn."""
    preset_key = PRESET_LABEL_TO_KEY.get(preset_label, "keep")
    w = _pos_int(width)
    h = _pos_int(height)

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
    crop_ratio = CROP_RATIO_MAP.get(crop_ratio_label, "original")
    ai_mode = AI_MODE_MAP.get(ai_mode_label, "off")
    upscale_factor = AI_MODE_TO_FACTOR.get(ai_mode, 1.0)
    output_format = FORMAT_MAP.get(output_format_label, "keep")
    wm = None if (not watermark_site or watermark_site == WATERMARK_NONE) else str(watermark_site)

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
        sharpness=float(sharpness or 0.0),
        clarity=0.0,
        brightness=float(brightness if brightness is not None else 1.0),
        contrast=float(contrast if contrast is not None else 1.0),
        saturation=float(saturation if saturation is not None else 1.0),
        denoise=bool(denoise),
        rotate_deg=rotate_deg,
        flip_h=flip_h,
        flip_v=flip_v,
        crop_ratio=crop_ratio,
        remove_bg=bool(remove_bg),
        watermark_site=wm,
        output_format=output_format,
        quality=q,
    )


def refresh_studio_sites(current: str | None = None, current_watermark: str | None = None):
    """Đồng bộ dropdown Website WordPress và dropdown Watermark khi danh sách site thay đổi."""
    names = site_service.list_site_names()
    wp_val = current if current in names else (names[0] if names else None)
    wm_choices = [WATERMARK_NONE, *names]
    wm_val = current_watermark if current_watermark in wm_choices else WATERMARK_NONE
    return (
        gr.update(choices=names, value=wp_val),
        gr.update(choices=wm_choices, value=wm_val),
    )


def _make_local_choices(paths: list[str]) -> list[str]:
    return [f"{idx + 1}. {Path(p).name}" for idx, p in enumerate(paths)]


def _parse_local_choice_idx(choice: str | None, total: int) -> int:
    if total <= 0:
        return 0
    if choice:
        try:
            idx = int(str(choice).split(".", 1)[0].strip()) - 1
            if 0 <= idx < total:
                return idx
        except (ValueError, IndexError):
            pass
    return 0


def sync_studio_vlist(local_files: list[str] | None, current_choice: str | None = None):
    """Đồng bộ cột danh sách ảnh dọc khi tải hoặc chọn ảnh từ máy."""
    paths = [p for p in (local_files or []) if p]
    if not paths:
        return (
            gr.update(visible=False),
            render_vertical_image_list([], target_elem_id=STUDIO_VLIST_ELEM_ID),
        )
    idx = _parse_local_choice_idx(current_choice, len(paths))
    return (
        gr.update(visible=True),
        render_vertical_image_list(paths, selected_index=idx, target_elem_id=STUDIO_VLIST_ELEM_ID),
    )


def on_click_studio_vlist(payload: str | None, local_files: list[str] | None):
    """Chuyển ảnh đang chỉnh khi bấm một dòng trong danh sách ảnh dọc của Studio."""
    paths = [p for p in (local_files or []) if p]
    if not paths:
        return (gr.update(),) * 11
    idx = parse_vlist_click(payload, len(paths))
    if idx is None:
        return (gr.update(),) * 11
    choices = _make_local_choices(paths)
    choice = choices[idx]
    sel_outputs = on_select_local_file(choice, paths)
    vlist_html = render_vertical_image_list(paths, selected_index=idx, target_elem_id=STUDIO_VLIST_ELEM_ID)
    return (gr.update(value=choice), *sel_outputs, vlist_html)


def on_local_files_upload(files):
    """Nạp 1 hoặc nhiều ảnh từ máy vào studio."""
    paths = extract_file_paths(files)
    if not paths:
        return (
            [],
            gr.update(choices=[], value=None, visible=False),
            "",
            "",
            None,
            dict(DEFAULT_TRANSFORM),
            None,
            None,
            gr.update(value=None),
            format_meta_html(None),
            format_status_html("neutral", "Chưa có ảnh"),
        )
    choices = _make_local_choices(paths)
    first = paths[0]
    return (
        paths,
        gr.update(choices=choices, value=choices[0], visible=len(paths) > 1),
        first,
        "",
        None,
        dict(DEFAULT_TRANSFORM),
        (first, first),
        first,
        gr.update(value=None),
        format_meta_html(first),
        format_status_html("info", f"Đã nạp {len(paths)} ảnh", Path(first).name),
    )


def on_select_local_file(choice: str | None, local_files: list[str] | None):
    """Chuyển ảnh đang chỉnh trong danh sách ảnh đã tải lên."""
    paths = list(local_files or [])
    if not choice or not paths:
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
    try:
        idx = int(choice.split(".", 1)[0].strip()) - 1
    except (ValueError, IndexError):
        idx = 0
    if idx < 0 or idx >= len(paths):
        idx = 0
    selected = paths[idx]
    return (
        selected,
        "",
        None,
        dict(DEFAULT_TRANSFORM),
        (selected, selected),
        selected,
        gr.update(value=None),
        format_meta_html(selected),
        format_status_html("info", "Đã chuyển ảnh", Path(selected).name),
    )


def on_check_wp_plugin(site_name: str | None) -> str:
    """Kiểm tra trạng thái plugin WPA Media Replace trên website WordPress."""
    if not site_name:
        return status_badge("warn", "Chọn website")
    try:
        res = media_studio.check_wp_replace_plugin(site_name)
    except ServiceError as e:
        return status_badge("err", e.message)
    except Exception as e:
        logger.exception("Lỗi kiểm tra plugin WPA Media Replace")
        return status_badge("err", f"Lỗi: {e}")

    if res.get("installed"):
        ver = res.get("version")
        label = f"Plugin v{ver}" if ver else (res.get("message") or "Sẵn sàng")
        return status_badge("ok", label)
    return status_badge("warn", res.get("message") or "Chưa cài plugin")


def on_load_wp_by_url(site_name: str | None, image_url: str | None):
    """Tìm ảnh WordPress theo URL và tải bản gốc vào trình chỉnh sửa."""
    url = (image_url or "").strip()
    if not site_name:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Chưa chọn website"),
        )
    if not url:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Nhập URL ảnh WordPress"),
        )
    try:
        item = media_studio.lookup_wp_media_by_url(site_name, url)
        local_path = media_studio.download_wp_media(site_name, item)
    except ServiceError as e:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Không tìm thấy", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi nạp ảnh WordPress theo URL")
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lỗi tải ảnh", str(e)),
        )

    return (
        local_path,
        "",
        item,
        dict(DEFAULT_TRANSFORM),
        (local_path, local_path),
        local_path,
        gr.update(value=None),
        format_meta_html(local_path, None, item),
        format_status_html("ok", "Đã nạp từ WordPress", f"#{item.id} · {item.filename}"),
    )


def _format_wp_item_choice(item: RemoteMediaItem) -> str:
    dims = f"{item.width}×{item.height}" if item.width and item.height else "-"
    return f"#{item.id} - {item.filename} ({dims})"


def on_load_wp_library(site_name: str | None, search: str | None, page: Any):
    """Tải 1 trang thư viện Media từ WordPress."""
    empty_df = pd.DataFrame(columns=WP_MEDIA_COLS)
    if not site_name:
        return (
            empty_df,
            [],
            gr.update(choices=[], value=None),
            format_status_html("warn", "Chưa chọn website"),
        )
    page_no = _pos_int(page) or 1
    try:
        items, total = media_studio.list_wp_media(site_name, search=(search or "").strip(), page=page_no, per_page=20)
    except ServiceError as e:
        return (
            empty_df,
            [],
            gr.update(choices=[], value=None),
            format_status_html("err", "Lỗi tải thư viện", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi tải thư viện Media WordPress")
        return (
            empty_df,
            [],
            gr.update(choices=[], value=None),
            format_status_html("err", "Lỗi tải thư viện", str(e)),
        )

    rows = [
        {
            "ID": it.id,
            "Tên file": it.filename or it.title,
            "Kích thước": f"{it.width}×{it.height}" if it.width and it.height else "-",
            "URL": it.url,
        }
        for it in items
    ]
    df = pd.DataFrame(rows, columns=WP_MEDIA_COLS)
    choices = [_format_wp_item_choice(it) for it in items]
    first_choice = choices[0] if choices else None
    pages = max(1, -(-int(total) // 20)) if total else 1
    return (
        df,
        items,
        gr.update(choices=choices, value=first_choice),
        format_status_html("ok", f"{total} ảnh", f"Trang {page_no}/{pages}"),
    )


def on_select_wp_media(choice: str | None, site_name: str | None, wp_items: list[RemoteMediaItem] | None):
    """Tải ảnh đã chọn trong thư viện WordPress vào trình chỉnh sửa."""
    if not choice or not site_name or not wp_items:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Chọn ảnh trong thư viện"),
        )
    target_id = None
    if choice.startswith("#"):
        try:
            target_id = int(choice.split(" - ", 1)[0].lstrip("#").strip())
        except ValueError:
            target_id = None

    item = next((it for it in wp_items if it.id == target_id), None)
    if item is None:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("warn", "Không tìm thấy mục đã chọn"),
        )

    try:
        local_path = media_studio.download_wp_media(site_name, item)
    except ServiceError as e:
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lỗi tải ảnh", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi tải ảnh từ thư viện WordPress")
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("err", "Lỗi tải ảnh", str(e)),
        )

    return (
        local_path,
        "",
        item,
        dict(DEFAULT_TRANSFORM),
        (local_path, local_path),
        local_path,
        gr.update(value=None),
        format_meta_html(local_path, None, item),
        format_status_html("ok", "Đã nạp ảnh WP", f"#{item.id} · {item.filename}"),
    )


def on_apply_crop(
    crop_val: Any,
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
):
    """Lưu ảnh đã cắt từ khung Cắt ảnh tương tác và cập nhật trạng thái Studio."""
    if not active_original and not crop_val:
        return (
            gr.update(),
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
        logger.exception("Lỗi cắt ảnh trong Studio ảnh")
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_meta_html(active_original, None, active_wp_item),
            format_status_html("err", "Cắt ảnh thất bại", str(e)),
        )

    w, h, nbytes, _ = _probe_image_meta(cropped_path)
    return (
        cropped_path,
        cropped_path,
        dict(DEFAULT_TRANSFORM),
        (cropped_path, cropped_path),
        cropped_path,
        gr.update(value=cropped_path),
        format_meta_html(cropped_path, None, active_wp_item),
        format_status_html("ok", "Đã cắt ảnh", f"{w}×{h} ({_fmt_kb(nbytes)})"),
    )


def on_apply_edit(
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    transform_state: dict[str, Any] | None,
    preset_label: str,
    width: Any,
    height: Any,
    fit_mode_label: str,
    crop_ratio_label: str,
    ai_mode_label: str,
    sharpness: float,
    brightness: float,
    contrast: float,
    saturation: float,
    denoise: bool,
    remove_bg: bool,
    watermark_site: str | None,
    output_format_label: str,
    quality: int | float,
):
    """Áp dụng toàn bộ thông số chỉnh sửa cho ảnh hiện tại và cập nhật slider soi chi tiết."""
    if not active_original:
        return (
            "",
            None,
            gr.update(value=None),
            format_meta_html(None, None, active_wp_item),
            format_status_html("warn", "Chưa chọn ảnh"),
        )

    params = build_edit_params(
        preset_label=preset_label,
        width=width,
        height=height,
        fit_mode_label=fit_mode_label,
        crop_ratio_label=crop_ratio_label,
        ai_mode_label=ai_mode_label,
        sharpness=sharpness,
        brightness=brightness,
        contrast=contrast,
        saturation=saturation,
        denoise=denoise,
        remove_bg=remove_bg,
        watermark_site=watermark_site,
        output_format_label=output_format_label,
        quality=quality,
        transform_state=transform_state,
    )

    try:
        res = media_studio.edit_image(active_original, params)
    except ServiceError as e:
        return (
            "",
            resolve_slider_pair(active_original, ""),
            gr.update(value=None),
            format_meta_html(active_original, None, active_wp_item),
            format_status_html("err", "Lỗi xử lý", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi xử lý ảnh trong Studio ảnh")
        return (
            "",
            resolve_slider_pair(active_original, ""),
            gr.update(value=None),
            format_meta_html(active_original, None, active_wp_item),
            format_status_html("err", "Lỗi xử lý", str(e)),
        )

    if not res.success or not res.output_path:
        return (
            "",
            resolve_slider_pair(active_original, ""),
            gr.update(value=None),
            format_meta_html(active_original, res, active_wp_item),
            format_status_html("err", "Không thể xử lý", res.error or "Lỗi không xác định"),
        )

    return (
        res.output_path,
        resolve_slider_pair(active_original, res.output_path),
        gr.update(value=res.output_path),
        format_meta_html(active_original, res, active_wp_item),
        format_status_html("ok", "Đã áp dụng chỉnh sửa", f"{res.new_width}×{res.new_height} ({_fmt_kb(res.new_bytes)})"),
    )


def on_quick_transform(
    action: str,
    transform_state: dict[str, Any] | None,
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    *inspector_args,
):
    """Cập nhật trạng thái xoay/lật nhanh và áp dụng ngay nếu đã có ảnh."""
    tf = dict(DEFAULT_TRANSFORM)
    if transform_state:
        tf.update(transform_state)

    if action == "rotate_ccw":
        tf["rotate_deg"] = (int(tf.get("rotate_deg", 0)) - 90) % 360
    elif action == "rotate_cw":
        tf["rotate_deg"] = (int(tf.get("rotate_deg", 0)) + 90) % 360
    elif action == "flip_h":
        tf["flip_h"] = not bool(tf.get("flip_h", False))
    elif action == "flip_v":
        tf["flip_v"] = not bool(tf.get("flip_v", False))

    if not active_original:
        return (
            tf,
            "",
            None,
            gr.update(value=None),
            format_meta_html(None, None, active_wp_item),
            format_status_html("warn", "Chưa chọn ảnh"),
        )

    edited_path, slider_val, dl_upd, meta_html, status_html = on_apply_edit(
        active_original, active_wp_item, tf, *inspector_args
    )
    return tf, edited_path, slider_val, dl_upd, meta_html, status_html


def on_reset_all(active_original: str | None, active_wp_item: RemoteMediaItem | dict[str, Any] | None):
    """Đặt lại toàn bộ thông số chỉnh sửa và ảnh xem trước về bản gốc."""
    slider_val = (active_original, active_original) if active_original else None
    return (
        dict(DEFAULT_TRANSFORM),
        "",
        slider_val,
        active_original or None,
        gr.update(value=None),
        format_meta_html(active_original, None, active_wp_item),
        format_status_html("neutral", "Đã đặt lại"),
        "Giữ nguyên",
        0,
        0,
        "Thêm viền trắng",
        "Gốc",
        "Tắt",
        DEFAULT_SHARPNESS,
        1.0,
        1.0,
        1.0,
        False,
        False,
        WATERMARK_NONE,
        "Giữ định dạng gốc",
        DEFAULT_QUALITY,
    )


def on_replace_wp_media(
    site_name: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    active_edited: str | None,
) -> str:
    """Ghi đè tệp ảnh gốc trên WordPress mà không đổi URL."""
    if not site_name:
        return format_status_html("warn", "Chưa chọn website")
    if not active_wp_item:
        return format_status_html("warn", "Chưa nạp ảnh từ WordPress")
    if not active_edited:
        return format_status_html("warn", "Bấm Áp dụng chỉnh sửa trước khi ghi đè")

    media_id = active_wp_item.id if isinstance(active_wp_item, RemoteMediaItem) else int(active_wp_item["id"])
    orig_url = active_wp_item.url if isinstance(active_wp_item, RemoteMediaItem) else str(active_wp_item.get("url") or "")

    try:
        res = media_studio.replace_wp_media_in_place(site_name, media_id, active_edited, original_url=orig_url)
    except ServiceError as e:
        return format_status_html("err", "Ghi đè thất bại", e.message)
    except Exception as e:
        logger.exception("Lỗi ghi đè ảnh WordPress")
        return format_status_html("err", "Ghi đè thất bại", str(e))

    if isinstance(res, dict) and res.get("success") is False:
        return format_status_html("err", "Ghi đè thất bại", str(res.get("error") or res.get("message") or ""))

    kept_url = (res.get("url") if isinstance(res, dict) else None) or orig_url
    url_preserved = res.get("url_preserved", True) if isinstance(res, dict) else True
    if url_preserved:
        return format_status_html("ok", "Đã ghi đè · URL giữ nguyên 100%", kept_url)
    return format_status_html("warn", "Đã ghi đè nhưng URL thay đổi", kept_url)


def on_restore_wp_media(
    site_name: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
) -> str:
    """Khôi phục bản sao lưu gốc trên WordPress."""
    if not site_name:
        return format_status_html("warn", "Chưa chọn website")
    if not active_wp_item:
        return format_status_html("warn", "Chưa nạp ảnh từ WordPress")

    media_id = active_wp_item.id if isinstance(active_wp_item, RemoteMediaItem) else int(active_wp_item["id"])

    try:
        res = media_studio.restore_wp_media_backup(site_name, media_id)
    except ServiceError as e:
        return format_status_html("err", "Khôi phục thất bại", e.message)
    except Exception as e:
        logger.exception("Lỗi khôi phục ảnh gốc WordPress")
        return format_status_html("err", "Khôi phục thất bại", str(e))

    if isinstance(res, dict) and res.get("success") is False:
        return format_status_html("err", "Khôi phục thất bại", str(res.get("error") or res.get("message") or ""))

    msg = (res.get("message") if isinstance(res, dict) else None) or f"Media #{media_id}"
    return format_status_html("ok", "Đã khôi phục gốc", str(msg))


def on_batch_local(local_files: list[str] | None, transform_state: dict[str, Any] | None, *inspector_args):
    """Xử lý hàng loạt toàn bộ ảnh đã tải lên từ máy."""
    paths = list(local_files or [])
    empty_df = pd.DataFrame(columns=BATCH_LOCAL_COLS)
    if not paths:
        return [], empty_df, format_status_html("warn", "Chưa có ảnh đã tải lên")

    params = build_edit_params(*inspector_args, transform_state=transform_state)
    try:
        results = media_studio.edit_image_batch(paths, params)
    except ServiceError as e:
        return [], empty_df, format_status_html("err", "Lỗi xử lý hàng loạt", e.message)
    except Exception as e:
        logger.exception("Lỗi xử lý hàng loạt ảnh local")
        return [], empty_df, format_status_html("err", "Lỗi xử lý hàng loạt", str(e))

    gallery_items: list[tuple[str, str]] = []
    rows: list[dict[str, Any]] = []
    ok_count = 0
    for r in results:
        orig_name = Path(r.original_path).name if r.original_path else "-"
        if r.success and r.output_path:
            ok_count += 1
            gallery_items.append((r.output_path, f"{orig_name} ({r.new_width}×{r.new_height})"))
            rows.append({
                "File gốc": orig_name,
                "Kích thước mới": f"{r.new_width}×{r.new_height}",
                "Dung lượng": _fmt_kb(r.new_bytes),
                "Trạng thái": "OK",
            })
        else:
            rows.append({
                "File gốc": orig_name,
                "Kích thước mới": "-",
                "Dung lượng": "-",
                "Trạng thái": f"Lỗi: {r.error or 'không xác định'}",
            })

    df = pd.DataFrame(rows, columns=BATCH_LOCAL_COLS)
    kind = "ok" if ok_count == len(results) else ("warn" if ok_count > 0 else "err")
    return gallery_items, df, format_status_html(kind, f"Hoàn tất {ok_count}/{len(results)} ảnh")


def on_batch_wp_replace(
    site_name: str | None,
    wp_items: list[RemoteMediaItem] | None,
    transform_state: dict[str, Any] | None,
    *inspector_args,
):
    """Ghi đè hàng loạt các ảnh WordPress đang hiển thị trong thư viện mà vẫn giữ nguyên URL."""
    empty_df = pd.DataFrame(columns=BATCH_WP_COLS)
    if not site_name:
        return empty_df, format_status_html("warn", "Chưa chọn website")
    items = list(wp_items or [])
    if not items:
        return empty_df, format_status_html("warn", "Chưa tải danh sách ảnh WP")

    params = build_edit_params(*inspector_args, transform_state=transform_state)
    try:
        results = media_studio.batch_replace_wp_media(site_name, items, params)
    except ServiceError as e:
        return empty_df, format_status_html("err", "Lỗi ghi đè hàng loạt", e.message)
    except Exception as e:
        logger.exception("Lỗi ghi đè hàng loạt ảnh WordPress")
        return empty_df, format_status_html("err", "Lỗi ghi đè hàng loạt", str(e))

    rows: list[dict[str, Any]] = []
    ok_count = 0
    for r in results:
        ok = bool(r.get("success", False))
        if ok:
            ok_count += 1
        rows.append({
            "ID": r.get("media_id", r.get("id", "-")),
            "URL giữ nguyên": r.get("url") or "-",
            "Trạng thái": "OK" if ok else "Lỗi",
            "Chi tiết": r.get("message") or r.get("error") or ("Đã cập nhật" if ok else "Thất bại"),
        })

    df = pd.DataFrame(rows, columns=BATCH_WP_COLS)
    kind = "ok" if ok_count == len(results) else ("warn" if ok_count > 0 else "err")
    return df, format_status_html(kind, f"Ghi đè {ok_count}/{len(results)} ảnh WP")


STUDIO_EMPTY_HTML: str = (
    '<div class="wpa-studio-empty">'
    f'{svg_icon("image", size=28, cls="wpa-sec-ico")}'
    '<div class="wpa-studio-empty-title">Chọn hoặc kéo thả ảnh ở cột bên trái để bắt đầu</div>'
    '<div class="wpa-studio-empty-sub">'
    'Mọi thay đổi kích thước, định dạng, màu sắc đều xem trước tự động. '
    'Dùng <strong>Cài đặt nhanh</strong> bên phải cho ảnh sản phẩm WooCommerce chỉ với 1 lần bấm, '
    'hoặc chuyển sang tab <strong>Cắt ảnh</strong> để cắt theo tỷ lệ chuẩn.'
    '</div>'
    '</div>'
)


def on_apply_visual_crop(
    crop_payload: str | None,
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
):
    """Cắt ảnh gốc độ phân giải đầy đủ từ tọa độ chuẩn hóa của trình cắt ảnh tương tác."""
    box = parse_crop_box_payload(crop_payload)
    if not active_original or box is None:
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
            gr.update(),
        )
    try:
        cropped_path = crop_image_by_normalized_box(active_original, box)
    except Exception as e:
        logger.exception("Lỗi cắt ảnh từ trình cắt trực quan")
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_meta_html(active_original, None, active_wp_item),
            format_status_html("err", "Cắt ảnh thất bại", friendly_error(e)),
            gr.update(),
        )

    w, h, nbytes, _ = _probe_image_meta(cropped_path)
    return (
        cropped_path,
        cropped_path,
        dict(DEFAULT_TRANSFORM),
        (cropped_path, cropped_path),
        render_interactive_cropper(cropped_path, STUDIO_CROP_BRIDGE_ID),
        cropped_path,
        gr.update(value=cropped_path),
        format_meta_html(cropped_path, None, active_wp_item),
        format_status_html("ok", "Đã cắt ảnh", f"{w}×{h} ({_fmt_kb(nbytes)})"),
        gr.Tabs(selected="studio-compare"),
    )


def on_auto_preview(
    active_original: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    transform_state: dict[str, Any] | None,
    *inspector_args,
):
    """Tự động cập nhật xem trước tức thì khi chỉnh các thông số nhẹ (AI = Tắt)."""
    if not active_original:
        return gr.update(), gr.update(), gr.update(), gr.update(), gr.update()
    ai_mode_label = inspector_args[5] if len(inspector_args) > 5 else "Tắt"
    if ai_mode_label != "Tắt":
        return (
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            format_status_html("info", f"Đã chọn {ai_mode_label}", "Bấm 'Chạy làm nét AI' để xử lý"),
        )
    return on_apply_edit(active_original, active_wp_item, transform_state, *inspector_args)


def build_tab_image_studio() -> dict[str, Any]:
    """Dựng giao diện Studio ảnh hiện đại: Nguồn bên trái · Khung sửa & cắt trung tâm · Preset & Live Preview bên phải."""
    site_names = site_service.list_site_names()
    default_site = site_names[0] if site_names else None
    wm_choices = [WATERMARK_NONE, *site_names]
    rembg_ready = _safe_rembg_ready()
    ai_ready = _safe_ai_ready()

    source_original_state = gr.State("")
    active_original_state = gr.State("")
    active_edited_state = gr.State("")
    local_files_state = gr.State([])
    wp_media_items_state = gr.State([])
    active_wp_item_state = gr.State(None)
    transform_state = gr.State(dict(DEFAULT_TRANSFORM))

    # Không gian làm việc 3 vùng thoáng gọn (Nguồn ảnh | Khung So sánh & Cắt | Preset & Điều khiển)
    with gr.Row(equal_height=False):
        # ── 1. CỘT TRÁI: Nguồn ảnh (Từ máy / WordPress) ──────────────────────
        with gr.Column(scale=3, min_width=245):
            with gr.Tabs():
                with gr.TabItem("Từ máy"):
                    source_files = gr.File(
                        label="Tải ảnh lên",
                        file_count="multiple",
                        file_types=["image"],
                        height=84,
                        elem_classes=["wpa-upload-paired"],
                    )
                    local_picker = gr.Dropdown(
                        label="Chọn ảnh đang sửa",
                        choices=[],
                        value=None,
                        visible=False,
                        elem_classes=["wpa-vlist-paired-picker"],
                    )
                    with gr.Column(visible=False) as local_list_col:
                        gr.HTML(section_header("Ảnh đã tải lên", icon="image"))
                        studio_vlist_html = gr.HTML(
                            value=render_vertical_image_list([], target_elem_id=STUDIO_VLIST_ELEM_ID)
                        )
                        studio_vlist_click = gr.Textbox(
                            elem_id=STUDIO_VLIST_ELEM_ID,
                            elem_classes=["wpa-vlist-bridge"],
                            visible=True,
                            interactive=True,
                            container=False,
                            show_label=False,
                        )

                with gr.TabItem("WordPress"):
                    wp_site = gr.Dropdown(
                        label="Website",
                        choices=site_names,
                        value=default_site,
                    )
                    wp_url_input = gr.Textbox(
                        label="URL ảnh WordPress",
                        placeholder="https://domain.com/wp-content/uploads/...",
                        lines=1,
                    )
                    with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                        load_wp_url_btn = gr.Button(
                            "Nạp từ URL",
                            variant="primary",
                            icon=icon_path("link"),
                            size="sm",
                            scale=0,
                        )

                    gr.HTML(section_header("Thư viện Media", icon="search", subtitle="Bấm trực tiếp vào dòng để mở ảnh"))
                    with gr.Row(equal_height=False):
                        wp_search = gr.Textbox(
                            label="Tìm",
                            placeholder="Tên file...",
                            lines=1,
                            scale=3,
                            min_width=110,
                        )
                        wp_page = gr.Number(
                            label="Trang",
                            value=1,
                            precision=0,
                            minimum=1,
                            scale=1,
                            min_width=64,
                        )
                    with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                        load_wp_lib_btn = gr.Button(
                            "Tải thư viện",
                            variant="secondary",
                            icon=icon_path("search"),
                            size="sm",
                            scale=0,
                        )
                    media_table = gr.Dataframe(
                        value=pd.DataFrame(columns=WP_MEDIA_COLS),
                        interactive=False,
                        wrap=True,
                        max_height=220,
                    )
                    # Giữ media_picker & load_wp_item_btn trong khối gọn cho tương thích unit test
                    with gr.Row(visible=False):
                        media_picker = gr.Dropdown(label="Chọn ảnh", choices=[], value=None)
                        load_wp_item_btn = gr.Button("Nạp vào studio", size="sm")

                    with gr.Accordion("Plugin giữ URL (WPA Media Replace)", open=False):
                        gr.HTML(
                            '<div class="wpa-sec-sub">Cài trên WP Admin → Plugin → Cài mới → Tải plugin lên để ghi đè ảnh giữ nguyên 100% URL gốc.</div>'
                        )
                        plugin_status = gr.HTML(value=status_badge("neutral", "Chưa kiểm tra"))
                        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                            check_plugin_btn = gr.Button(
                                "Kiểm tra",
                                variant="secondary",
                                icon=icon_path("plug"),
                                size="sm",
                                scale=0,
                            )
                            plugin_zip_btn = gr.DownloadButton(
                                "Tải (.zip)",
                                value=_safe_plugin_zip(),
                                variant="secondary",
                                icon=icon_path("download"),
                                size="sm",
                                scale=0,
                            )

        # ── 2. CỘT GIỮA: Khung So sánh & Cắt ảnh tương tác 60fps ─────────────
        with gr.Column(scale=6, min_width=450):
            with gr.Tabs() as canvas_tabs:
                with gr.TabItem("So sánh", id="studio-compare"):
                    studio_empty_html = gr.HTML(value=STUDIO_EMPTY_HTML, visible=True)
                    compare_hdr_html = gr.HTML(value=COMPARE_HEADER_HTML, visible=False)
                    slider = gr.ImageSlider(
                        show_label=False,
                        type="filepath",
                        slider_position=50,
                        height=400,
                        interactive=False,
                        visible=False,
                    )
                with gr.TabItem("Cắt ảnh", id="studio-crop"):
                    studio_cropper_html = gr.HTML(
                        value=render_interactive_cropper(None, STUDIO_CROP_BRIDGE_ID)
                    )
                    studio_crop_bridge = gr.Textbox(
                        elem_id=STUDIO_CROP_BRIDGE_ID,
                        elem_classes=["wpa-vlist-bridge"],
                        visible=True,
                        interactive=True,
                        container=False,
                        show_label=False,
                    )
                    # Giữ crop_editor & apply_crop_btn ẩn để tương thích 100% với unit test cũ
                    crop_editor = gr.ImageEditor(
                        type="filepath",
                        transforms=("crop",),
                        layers=False,
                        sources=(),
                        show_label=False,
                        height=400,
                        interactive=True,
                        visible=False,
                    )
                    apply_crop_btn = gr.Button("Áp dụng cắt", size="sm", visible=False)

            with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                btn_rot_ccw = gr.Button("Xoay trái", variant="secondary", icon=icon_path("rotate-ccw"), size="sm", scale=0)
                btn_rot_cw = gr.Button("Xoay phải", variant="secondary", icon=icon_path("rotate-cw"), size="sm", scale=0)
                btn_flip_h = gr.Button("Lật ngang", variant="secondary", icon=icon_path("flip-h"), size="sm", scale=0)
                btn_flip_v = gr.Button("Lật dọc", variant="secondary", icon=icon_path("flip-v"), size="sm", scale=0)
                btn_reset = gr.Button("Đặt lại gốc", variant="secondary", icon=icon_path("undo"), size="sm", scale=0)
            meta_html = gr.HTML(value=format_meta_html(None))

        # ── 3. CỘT PHẢI: Preset 1 chạm · Kích thước (Live Preview) · AI ──────
        with gr.Column(scale=4, min_width=320):
            gr.HTML(section_header("Cài đặt nhanh", icon="sparkles", subtitle="Bấm 1 lần để áp dụng ngay"))
            with gr.Row(equal_height=False, elem_classes=["wpa-preset-grid"]):
                btn_preset_square = gr.Button(
                    "Vuông 1000×1000",
                    variant="secondary",
                    size="sm",
                    icon=icon_path("maximize"),
                )
                btn_preset_cover = gr.Button(
                    "Ảnh bìa 1200×900",
                    variant="secondary",
                    size="sm",
                    icon=icon_path("crop"),
                )
                btn_preset_webp = gr.Button(
                    "Nén nhẹ WebP",
                    variant="secondary",
                    size="sm",
                    icon=icon_path("download"),
                )
                btn_preset_ai2x = gr.Button(
                    "Làm nét AI 2x",
                    variant="secondary",
                    size="sm",
                    icon=icon_path("sparkles"),
                )

            gr.HTML(section_header("Kích thước & Xuất file", icon="maximize", subtitle="Tự cập nhật xem trước khi đổi"))
            preset_dd = gr.Dropdown(
                label="Kích thước",
                choices=PRESET_CHOICES,
                value="Giữ nguyên",
            )
            with gr.Column(visible=False) as resize_opts_box:
                fit_mode_dd = gr.Dropdown(
                    label="Cách đặt vào khung",
                    choices=FIT_MODE_CHOICES,
                    value="Thêm viền trắng",
                )
                with gr.Row(equal_height=False):
                    width_num = gr.Number(label="Rộng (px)", value=0, precision=0, minimum=0, min_width=90)
                    height_num = gr.Number(label="Cao (px)", value=0, precision=0, minimum=0, min_width=90)

            crop_ratio_dd = gr.Dropdown(
                label="Tỷ lệ cắt",
                choices=CROP_RATIO_CHOICES,
                value="Gốc",
                visible=False,
            )

            format_dd = gr.Dropdown(
                label="Định dạng",
                choices=FORMAT_CHOICES,
                value="Giữ định dạng gốc",
            )
            quality_slider = gr.Slider(
                label="Mức nén file",
                minimum=60,
                maximum=100,
                step=1,
                value=DEFAULT_QUALITY,
                info=COMPRESSION_INFO,
            )

            ai_subtitle = "Real-ESRGAN AI sẵn sàng" if ai_ready else "Tự động tải mô hình khi dùng"
            gr.HTML(section_header("Làm nét AI", icon="sparkles", subtitle=ai_subtitle))
            ai_mode_radio = gr.Radio(
                label="Chế độ AI",
                choices=AI_MODE_CHOICES,
                value="Tắt",
            )
            with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                run_ai_btn = gr.Button(
                    "Chạy làm nét AI",
                    variant="primary",
                    icon=icon_path("sparkles"),
                    size="sm",
                    scale=0,
                    visible=False,
                )

            with gr.Accordion("Độ nét & Màu sắc", open=False):
                sharpness_slider = gr.Slider(
                    label="Độ sắc nét",
                    minimum=0.0,
                    maximum=2.0,
                    step=0.1,
                    value=DEFAULT_SHARPNESS,
                )
                brightness_slider = gr.Slider(
                    label="Độ sáng",
                    minimum=0.5,
                    maximum=1.8,
                    step=0.05,
                    value=1.0,
                )
                contrast_slider = gr.Slider(
                    label="Tương phản",
                    minimum=0.5,
                    maximum=1.8,
                    step=0.05,
                    value=1.0,
                )
                saturation_slider = gr.Slider(
                    label="Bão hòa",
                    minimum=0.5,
                    maximum=1.8,
                    step=0.05,
                    value=1.0,
                )
                denoise_chk = gr.Checkbox(label="Khử nhiễu", value=False)

            with gr.Accordion("Tách nền & Logo", open=False):
                remove_bg_chk = gr.Checkbox(
                    label="Tách nền" if rembg_ready else "Tách nền (chưa cài rembg)",
                    value=False,
                    interactive=rembg_ready,
                )
                watermark_dd = gr.Dropdown(
                    label="Watermark",
                    choices=wm_choices,
                    value=WATERMARK_NONE,
                )

            with gr.Accordion("Xử lý hàng loạt", open=False):
                with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                    batch_local_btn = gr.Button(
                        "Áp dụng toàn bộ ảnh máy",
                        variant="secondary",
                        icon=icon_path("layers"),
                        size="sm",
                        scale=0,
                    )
                    batch_wp_btn = gr.Button(
                        "Ghi đè hàng loạt ảnh WP",
                        variant="secondary",
                        icon=icon_path("upload"),
                        size="sm",
                        scale=0,
                    )
                    with gr.Row(visible=False, elem_classes=["wpa-confirm-inline"]) as confirm_batch_wp_row:
                        confirm_batch_wp_label = gr.HTML('<span class="wpa-confirm-label">Xác nhận ghi đè hàng loạt?</span>')
                        confirm_batch_wp_yes = gr.Button(
                            "Xác nhận ghi đè",
                            variant="stop",
                            size="sm",
                            scale=0,
                            icon=icon_path("check"),
                        )
                        confirm_batch_wp_no = gr.Button(
                            "Hủy",
                            variant="secondary",
                            size="sm",
                            scale=0,
                            icon=icon_path("x"),
                            elem_classes=["wpa-confirm-cancel"],
                        )
                batch_status_html = gr.HTML(value="", elem_classes=["wpa-live-status"])
                batch_gallery = gr.Gallery(
                    label="Kết quả hàng loạt",
                    columns=2,
                    height=180,
                )
                batch_table = gr.Dataframe(
                    value=pd.DataFrame(columns=BATCH_LOCAL_COLS),
                    interactive=False,
                    wrap=True,
                )

    # 4. Thanh hành động dính đáy (Gọn, đúng 1 nút primary theo ngữ cảnh)
    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        apply_btn = gr.Button(
            "Áp dụng chỉnh sửa",
            variant="secondary",
            icon=icon_path("sparkles"),
            scale=0,
            elem_classes=["wpa-shortcut-submit"],
        )
        download_btn = gr.DownloadButton(
            "Tải xuống",
            value=None,
            variant="primary",
            icon=icon_path("download"),
            scale=0,
        )
        replace_btn = gr.Button(
            "Ghi đè giữ URL",
            variant="primary",
            icon=icon_path("upload"),
            scale=0,
            visible=False,
        )
        with gr.Row(visible=False, elem_classes=["wpa-confirm-inline"]) as confirm_replace_row:
            confirm_replace_label = gr.HTML('<span class="wpa-confirm-label">Ghi đè ảnh live trên WP?</span>')
            confirm_replace_yes = gr.Button(
                "Xác nhận ghi đè",
                variant="stop",
                size="sm",
                scale=0,
                icon=icon_path("check"),
            )
            confirm_replace_no = gr.Button(
                "Hủy",
                variant="secondary",
                size="sm",
                scale=0,
                icon=icon_path("x"),
                elem_classes=["wpa-confirm-cancel"],
            )
        restore_btn = gr.Button(
            "Khôi phục gốc",
            variant="secondary",
            icon=icon_path("undo"),
            scale=0,
            visible=False,
        )
        status_html = gr.HTML(
            value=format_status_html("neutral", "Sẵn sàng"),
            scale=1,
            elem_classes=["wpa-live-status"],
        )

    # =========================================================================
    # INTERNAL EVENT WIRING
    # =========================================================================
    inspector_inputs = [
        preset_dd,
        width_num,
        height_num,
        fit_mode_dd,
        crop_ratio_dd,
        ai_mode_radio,
        sharpness_slider,
        brightness_slider,
        contrast_slider,
        saturation_slider,
        denoise_chk,
        remove_bg_chk,
        watermark_dd,
        format_dd,
        quality_slider,
    ]
    preview_outputs = [active_edited_state, slider, download_btn, meta_html, status_html]

    def _sync_after_image_loaded(orig: str | None, wp_item):
        has_img = bool(orig)
        is_wp = wp_item is not None
        return (
            orig or "",
            gr.update(visible=not has_img),
            gr.update(visible=has_img),
            gr.update(visible=has_img),
            render_interactive_cropper(orig, STUDIO_CROP_BRIDGE_ID),
            gr.update(variant="secondary" if is_wp else "primary"),
            gr.update(visible=is_wp),
            gr.update(visible=False),
            gr.update(visible=is_wp),
        )

    post_load_outputs = [
        source_original_state,
        studio_empty_html,
        compare_hdr_html,
        slider,
        studio_cropper_html,
        download_btn,
        replace_btn,
        confirm_replace_row,
        restore_btn,
    ]

    # ── Preset kích thước: ẩn/hiện Rộng/Cao & tự cập nhật xem trước ──────────
    def _on_preset_dd_change(preset_label, cur_w, cur_h):
        w_upd, h_upd = on_preset_change(preset_label, cur_w, cur_h)
        show_opts = (preset_label or "Giữ nguyên") != "Giữ nguyên"
        return w_upd, h_upd, gr.update(visible=show_opts)

    preset_dd.change(
        fn=_on_preset_dd_change,
        inputs=[preset_dd, width_num, height_num],
        outputs=[width_num, height_num, resize_opts_box],
    ).then(
        fn=on_auto_preview,
        inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
        outputs=preview_outputs,
    )

    # ── Live Auto-Preview cho mọi điều khiển nhẹ (không cần bấm Áp dụng) ─────
    for _ctrl in (fit_mode_dd, format_dd, denoise_chk, remove_bg_chk, watermark_dd):
        _ctrl.input(
            fn=on_auto_preview,
            inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
            outputs=preview_outputs,
        )

    for _num_ctrl in (width_num, height_num):
        _num_ctrl.submit(
            fn=on_auto_preview,
            inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
            outputs=preview_outputs,
        )
        _num_ctrl.blur(
            fn=on_auto_preview,
            inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
            outputs=preview_outputs,
        )

    for _sl_ctrl in (quality_slider, sharpness_slider, brightness_slider, contrast_slider, saturation_slider):
        _sl_ctrl.release(
            fn=on_auto_preview,
            inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
            outputs=preview_outputs,
        )

    # ── Chế độ AI: chỉ chạy khi bấm nút (tránh treo khi đang chọn) ───────────
    ai_mode_radio.change(
        fn=lambda mode: (
            gr.update(visible=(mode != "Tắt")),
            format_status_html("info", f"Đã chọn {mode}", "Bấm 'Chạy làm nét AI' để xử lý")
            if mode != "Tắt"
            else gr.update(),
        ),
        inputs=[ai_mode_radio],
        outputs=[run_ai_btn, status_html],
    )

    run_ai_btn.click(
        fn=on_apply_edit,
        inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
        outputs=preview_outputs,
        show_progress=True,
    )

    # ── 4 Preset 1 chạm (Cài đặt nhanh) ──────────────────────────────────────
    def _apply_quick_preset(kind: str, orig, wp_it, tf, *args):
        p_lbl, w, h, fit_lbl, c_ratio, ai_lbl, sharp, bri, con, sat, den, rbg, wm, fmt_lbl, qual = args
        if kind == "square_1000":
            p_lbl, w, h, fit_lbl, fmt_lbl, qual, ai_lbl = "1000×1000", 1000, 1000, "Thêm viền trắng", "WEBP", 85, "Tắt"
        elif kind == "cover_1200":
            p_lbl, w, h, fit_lbl, fmt_lbl, qual, ai_lbl = "1200×900", 1200, 900, "Cắt giữa đầy khung", "WEBP", 85, "Tắt"
        elif kind == "webp_light":
            p_lbl, w, h, fmt_lbl, qual, ai_lbl = "Giữ nguyên", 0, 0, "WEBP", 80, "Tắt"
        elif kind == "ai_2x":
            ai_lbl = "Phóng to 2x"

        show_resize = p_lbl != "Giữ nguyên"
        show_ai = ai_lbl != "Tắt"
        new_args = (p_lbl, w, h, fit_lbl, c_ratio, ai_lbl, sharp, bri, con, sat, den, rbg, wm, fmt_lbl, qual)
        if orig:
            ed, sl, dl, meta, st = on_apply_edit(orig, wp_it, tf, *new_args)
        else:
            ed, sl, dl, meta, st = (
                "",
                gr.update(),
                gr.update(),
                gr.update(),
                format_status_html("info", "Đã chọn preset", "Tải ảnh ở cột bên trái để áp dụng"),
            )
        return (
            p_lbl, w, h, fit_lbl, fmt_lbl, qual, ai_lbl,
            gr.update(visible=show_resize),
            gr.update(visible=show_ai),
            ed, sl, dl, meta, st,
        )

    quick_preset_outputs = [
        preset_dd, width_num, height_num, fit_mode_dd, format_dd, quality_slider, ai_mode_radio,
        resize_opts_box, run_ai_btn,
        *preview_outputs,
    ]
    for _pbtn, _pkind in (
        (btn_preset_square, "square_1000"),
        (btn_preset_cover, "cover_1200"),
        (btn_preset_webp, "webp_light"),
        (btn_preset_ai2x, "ai_2x"),
    ):
        _pbtn.click(
            fn=lambda orig, wp_it, tf, *args, _k=_pkind: _apply_quick_preset(_k, orig, wp_it, tf, *args),
            inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
            outputs=quick_preset_outputs,
            show_progress=True,
        )

    # ── Nạp ảnh từ máy & chọn trong danh sách dọc ────────────────────────────
    source_files.change(
        fn=on_local_files_upload,
        inputs=[source_files],
        outputs=[
            local_files_state,
            local_picker,
            active_original_state,
            active_edited_state,
            active_wp_item_state,
            transform_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
        ],
    ).then(
        fn=sync_studio_vlist,
        inputs=[local_files_state, local_picker],
        outputs=[local_list_col, studio_vlist_html],
    ).then(
        fn=_sync_after_image_loaded,
        inputs=[active_original_state, active_wp_item_state],
        outputs=post_load_outputs,
    )

    local_picker.input(
        fn=on_select_local_file,
        inputs=[local_picker, local_files_state],
        outputs=[
            active_original_state,
            active_edited_state,
            active_wp_item_state,
            transform_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
        ],
    ).then(
        fn=sync_studio_vlist,
        inputs=[local_files_state, local_picker],
        outputs=[local_list_col, studio_vlist_html],
    ).then(
        fn=_sync_after_image_loaded,
        inputs=[active_original_state, active_wp_item_state],
        outputs=post_load_outputs,
    )

    studio_vlist_click.change(
        fn=on_click_studio_vlist,
        inputs=[studio_vlist_click, local_files_state],
        outputs=[
            local_picker,
            active_original_state,
            active_edited_state,
            active_wp_item_state,
            transform_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
            studio_vlist_html,
        ],
    ).then(
        fn=_sync_after_image_loaded,
        inputs=[active_original_state, active_wp_item_state],
        outputs=post_load_outputs,
    )

    # ── Nạp ảnh từ WordPress (URL hoặc bấm thẳng 1 dòng trong Thư viện Media) ─
    check_plugin_btn.click(
        fn=on_check_wp_plugin,
        inputs=[wp_site],
        outputs=[plugin_status],
    )

    load_wp_url_btn.click(
        fn=on_load_wp_by_url,
        inputs=[wp_site, wp_url_input],
        outputs=[
            active_original_state,
            active_edited_state,
            active_wp_item_state,
            transform_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
        ],
    ).then(
        fn=_sync_after_image_loaded,
        inputs=[active_original_state, active_wp_item_state],
        outputs=post_load_outputs,
    )

    load_wp_lib_btn.click(
        fn=on_load_wp_library,
        inputs=[wp_site, wp_search, wp_page],
        outputs=[media_table, wp_media_items_state, media_picker, status_html],
    )

    def _on_media_table_select(evt: gr.SelectData, site_name, wp_items):
        try:
            row = evt.row_value or []
            if not row:
                return (gr.update(),) * 9
            target_id = int(str(row[0]).lstrip("#").strip())
            item = next((it for it in (wp_items or []) if it.id == target_id), None)
            if item is None:
                return (gr.update(),) * 9
            return on_select_wp_media(_format_wp_item_choice(item), site_name, wp_items)
        except Exception:
            return (gr.update(),) * 9

    media_table.select(
        fn=_on_media_table_select,
        inputs=[wp_site, wp_media_items_state],
        outputs=[
            active_original_state,
            active_edited_state,
            active_wp_item_state,
            transform_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
        ],
    ).then(
        fn=_sync_after_image_loaded,
        inputs=[active_original_state, active_wp_item_state],
        outputs=post_load_outputs,
    )

    load_wp_item_btn.click(
        fn=on_select_wp_media,
        inputs=[media_picker, wp_site, wp_media_items_state],
        outputs=[
            active_original_state,
            active_edited_state,
            active_wp_item_state,
            transform_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
        ],
    ).then(
        fn=_sync_after_image_loaded,
        inputs=[active_original_state, active_wp_item_state],
        outputs=post_load_outputs,
    )

    # ── Cắt ảnh tương tác (1 chạm → cắt full-res & quay về So sánh) ─────────
    studio_crop_bridge.change(
        fn=on_apply_visual_crop,
        inputs=[studio_crop_bridge, active_original_state, active_wp_item_state],
        outputs=[
            active_original_state,
            active_edited_state,
            transform_state,
            slider,
            studio_cropper_html,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
            canvas_tabs,
        ],
    ).then(
        fn=lambda orig: (
            gr.update(visible=not bool(orig)),
            gr.update(visible=bool(orig)),
            gr.update(visible=bool(orig)),
        ),
        inputs=[active_original_state],
        outputs=[studio_empty_html, compare_hdr_html, slider],
    )

    apply_crop_btn.click(
        fn=on_apply_crop,
        inputs=[crop_editor, active_original_state, active_wp_item_state],
        outputs=[
            active_original_state,
            active_edited_state,
            transform_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
        ],
    )

    apply_btn.click(
        fn=on_apply_edit,
        inputs=[active_original_state, active_wp_item_state, transform_state, *inspector_inputs],
        outputs=preview_outputs,
        show_progress=True,
    )

    for btn, act in (
        (btn_rot_ccw, "rotate_ccw"),
        (btn_rot_cw, "rotate_cw"),
        (btn_flip_h, "flip_h"),
        (btn_flip_v, "flip_v"),
    ):
        btn.click(
            fn=lambda tf, orig, wp_it, *args, _act=act: on_quick_transform(_act, tf, orig, wp_it, *args),
            inputs=[transform_state, active_original_state, active_wp_item_state, *inspector_inputs],
            outputs=[transform_state, active_edited_state, slider, download_btn, meta_html, status_html],
        )

    def _on_reset_to_source(src_orig, cur_orig, wp_it):
        true_orig = src_orig or cur_orig or ""
        return (
            true_orig,
            render_interactive_cropper(true_orig, STUDIO_CROP_BRIDGE_ID),
            gr.update(visible=False),
            gr.update(visible=False),
            *on_reset_all(true_orig, wp_it),
        )

    btn_reset.click(
        fn=_on_reset_to_source,
        inputs=[source_original_state, active_original_state, active_wp_item_state],
        outputs=[
            active_original_state,
            studio_cropper_html,
            resize_opts_box,
            run_ai_btn,
            transform_state,
            active_edited_state,
            slider,
            crop_editor,
            download_btn,
            meta_html,
            status_html,
            *inspector_inputs,
        ],
    )

    # ── Ghi đè WP 2 bước & Khôi phục gốc ─────────────────────────────────────
    def _on_request_replace(site_name, wp_it, edited):
        if not site_name:
            return gr.update(visible=True), gr.update(visible=False), gr.update(), format_status_html("warn", "Chưa chọn website")
        if not wp_it:
            return gr.update(visible=False), gr.update(visible=False), gr.update(), format_status_html("warn", "Chưa nạp ảnh từ WordPress")
        if not edited:
            return gr.update(visible=True), gr.update(visible=False), gr.update(), format_status_html("warn", "Bấm Áp dụng chỉnh sửa trước khi ghi đè")
        fname = wp_it.filename if isinstance(wp_it, RemoteMediaItem) else str(wp_it.get("filename") or "ảnh WP")
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            f'<span class="wpa-confirm-label">Ghi đè {fname} trên {site_name}?</span>',
            format_status_html("warn", "Xác nhận ghi đè giữ URL", "Bản gốc sẽ được tự động sao lưu trên server WordPress"),
        )

    def _on_cancel_replace(wp_it):
        return (
            gr.update(visible=wp_it is not None),
            gr.update(visible=False),
            format_status_html("neutral", "Đã hủy ghi đè"),
        )

    def _on_confirm_replace(site_name, wp_it, edited):
        st = on_replace_wp_media(site_name, wp_it, edited)
        return gr.update(visible=wp_it is not None), gr.update(visible=False), st

    replace_btn.click(
        fn=_on_request_replace,
        inputs=[wp_site, active_wp_item_state, active_edited_state],
        outputs=[replace_btn, confirm_replace_row, confirm_replace_label, status_html],
    )
    confirm_replace_no.click(
        fn=_on_cancel_replace,
        inputs=[active_wp_item_state],
        outputs=[replace_btn, confirm_replace_row, status_html],
    )
    confirm_replace_yes.click(
        fn=_on_confirm_replace,
        inputs=[wp_site, active_wp_item_state, active_edited_state],
        outputs=[replace_btn, confirm_replace_row, status_html],
    )

    restore_btn.click(
        fn=on_restore_wp_media,
        inputs=[wp_site, active_wp_item_state],
        outputs=[status_html],
    )

    batch_local_btn.click(
        fn=on_batch_local,
        inputs=[local_files_state, transform_state, *inspector_inputs],
        outputs=[batch_gallery, batch_table, batch_status_html],
    )

    def _on_request_batch_wp(site_name, wp_items):
        items = list(wp_items or [])
        if not site_name:
            return gr.update(visible=True), gr.update(visible=False), gr.update(), format_status_html("warn", "Chưa chọn website")
        if not items:
            return gr.update(visible=True), gr.update(visible=False), gr.update(), format_status_html("warn", "Chưa tải danh sách ảnh WP")
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            f'<span class="wpa-confirm-label">Ghi đè {len(items)} ảnh trên {site_name}?</span>',
            format_status_html("warn", f"Xác nhận ghi đè {len(items)} ảnh WP", "Bản gốc của từng ảnh sẽ được sao lưu trên server"),
        )

    def _on_cancel_batch_wp():
        return gr.update(visible=True), gr.update(visible=False), format_status_html("neutral", "Đã hủy ghi đè hàng loạt")

    def _on_confirm_batch_wp(site_name, wp_items, tf, *args):
        df, st = on_batch_wp_replace(site_name, wp_items, tf, *args)
        return df, st, gr.update(visible=True), gr.update(visible=False)

    batch_wp_btn.click(
        fn=_on_request_batch_wp,
        inputs=[wp_site, wp_media_items_state],
        outputs=[batch_wp_btn, confirm_batch_wp_row, confirm_batch_wp_label, batch_status_html],
    )
    confirm_batch_wp_no.click(
        fn=_on_cancel_batch_wp,
        inputs=[],
        outputs=[batch_wp_btn, confirm_batch_wp_row, batch_status_html],
    )
    confirm_batch_wp_yes.click(
        fn=_on_confirm_batch_wp,
        inputs=[wp_site, wp_media_items_state, transform_state, *inspector_inputs],
        outputs=[batch_table, batch_status_html, batch_wp_btn, confirm_batch_wp_row],
    )

    return {
        "wp_site": wp_site,
        "watermark_site": watermark_dd,
        "source_files": source_files,
        "local_picker": local_picker,
        "local_list_col": local_list_col,
        "studio_vlist_html": studio_vlist_html,
        "studio_vlist_click": studio_vlist_click,
        "studio_cropper_html": studio_cropper_html,
        "studio_crop_bridge": studio_crop_bridge,
        "plugin_status": plugin_status,
        "check_plugin_btn": check_plugin_btn,
        "plugin_zip_btn": plugin_zip_btn,
        "wp_url_input": wp_url_input,
        "load_wp_url_btn": load_wp_url_btn,
        "wp_search": wp_search,
        "wp_page": wp_page,
        "load_wp_lib_btn": load_wp_lib_btn,
        "media_table": media_table,
        "media_picker": media_picker,
        "load_wp_item_btn": load_wp_item_btn,
        "slider": slider,
        "crop_editor": crop_editor,
        "apply_crop_btn": apply_crop_btn,
        "meta_html": meta_html,
        "preset_dd": preset_dd,
        "width_num": width_num,
        "height_num": height_num,
        "fit_mode_dd": fit_mode_dd,
        "crop_ratio_dd": crop_ratio_dd,
        "ai_mode_radio": ai_mode_radio,
        "sharpness_slider": sharpness_slider,
        "brightness_slider": brightness_slider,
        "contrast_slider": contrast_slider,
        "saturation_slider": saturation_slider,
        "denoise_chk": denoise_chk,
        "remove_bg_chk": remove_bg_chk,
        "format_dd": format_dd,
        "quality_slider": quality_slider,
        "apply_btn": apply_btn,
        "download_btn": download_btn,
        "replace_btn": replace_btn,
        "restore_btn": restore_btn,
        "status_html": status_html,
        "batch_local_btn": batch_local_btn,
        "batch_wp_btn": batch_wp_btn,
        "batch_gallery": batch_gallery,
        "batch_table": batch_table,
        "batch_status_html": batch_status_html,
    }
