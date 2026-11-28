"""
ui/tab_remote.py — Tab "Trên WordPress": quản lý toàn diện bài viết / sản phẩm
và chỉnh sửa ảnh của bài trên WordPress giữ nguyên 100% URL gốc.
"""
from __future__ import annotations

import html
import logging
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import gradio as gr
import pandas as pd

from services import media_studio
from services import sites as site_service
from services import sync as sync_service
from services.errors import ServiceError
from services.media_studio import RemoteMediaItem
from ui.icons import icon_path, section_header, status_badge, svg_icon
from ui.image_list import parse_vlist_click
from ui.mini_image_editor import (
    DEFAULT_TRANSFORM,
    build_mini_editor,
    format_meta_html,
    format_status_html,
    resolve_slider_pair,
)

logger = logging.getLogger(__name__)

_COLS = ["WP ID", "Tiêu đề", "Trạng thái WP", "Cập nhật", "Link", "Bài trong kho"]
_TYPE_CHOICES = ["Sản phẩm WooCommerce", "Bài viết Blog"]
_STATUS_ALL = "Tất cả"
_STATUS_CHOICES = [
    (_STATUS_ALL, _STATUS_ALL),
    ("Công khai", "publish"),
    ("Nháp", "draft"),
    ("Chờ duyệt", "pending"),
    ("Riêng tư", "private"),
    ("Thùng rác", "trash"),
]
_EDIT_STATUS_CHOICES = [
    ("Công khai", "publish"),
    ("Nháp", "draft"),
    ("Chờ duyệt", "pending"),
    ("Riêng tư", "private"),
]
PER_PAGE = 20

_ROLE_LABELS = {
    "featured": "Ảnh đại diện",
    "gallery": "Album",
    "inline": "Trong bài",
}

_STATUS_BADGE_KIND = {
    "publish": ("ok", "Công khai"),
    "draft": ("neutral", "Nháp"),
    "pending": ("warn", "Chờ duyệt"),
    "private": ("info", "Riêng tư"),
    "trash": ("err", "Thùng rác"),
    "future": ("info", "Hẹn giờ"),
}
REMOTE_VLIST_TARGET_ID = "wpa-remote-vlist-click"


def render_remote_images_vlist(images: list[Any] | None, selected_index: int = 0) -> str:
    """Render danh sách ảnh dọc của bài WordPress (thumbnail vuông 56x56 + tên file + vai trò)."""
    items = [img for img in (images or []) if getattr(img, "url", "")]
    if not items:
        return '<div class="wpa-vlist"><div class="wpa-empty">Bài viết chưa có ảnh.</div></div>'
    sel = max(0, min(int(selected_index or 0), len(items) - 1))
    rows: list[str] = []
    for idx, img in enumerate(items):
        url = str(getattr(img, "url", "") or "")
        role = str(getattr(img, "role", "inline") or "inline")
        role_lbl = _ROLE_LABELS.get(role, role)
        mid = getattr(img, "id", None)
        fname = _filename_from_url(url)
        meta_txt = f"{role_lbl} · Media #{mid}" if mid else f"{role_lbl} · Ảnh nhúng"
        active_cls = " active" if idx == sel else ""
        pressed = "true" if idx == sel else "false"
        badge = '<span class="wpa-vlist-badge">Đang sửa</span>' if idx == sel else ""
        rows.append(
            f'<button type="button" class="wpa-vlist-item{active_cls}" '
            f'data-wpa-target="{html.escape(REMOTE_VLIST_TARGET_ID, quote=True)}" data-wpa-idx="{idx}" aria-pressed="{pressed}">'
            f'<div class="wpa-vlist-thumb"><img src="{html.escape(url, quote=True)}" alt="" /></div>'
            f'<div class="wpa-vlist-info">'
            f'<div class="wpa-vlist-name">{html.escape(fname)}</div>'
            f'<div class="wpa-vlist-meta">{html.escape(meta_txt)}</div>'
            f"</div>"
            f"{badge}"
            f"</button>"
        )
    return f'<div class="wpa-vlist">{"".join(rows)}</div>'


def _safe_plugin_zip() -> str | None:
    try:
        zip_path = media_studio.build_wp_plugin_zip()
        return str(zip_path) if zip_path and Path(zip_path).exists() else None
    except Exception as e:
        logger.warning("Không thể tạo file plugin ZIP: %s", e)
        return None


def _filename_from_url(url: str) -> str:
    if not url:
        return "image"
    path = unquote(urlparse(url).path)
    name = Path(path).name
    return name or "image"


def _split_csv(text: str | None) -> list[str]:
    if not text:
        return []
    return [part.strip() for part in str(text).split(",") if part.strip()]


def _format_item_choice(wp_id: int, title: str, status: str) -> str:
    clean_title = (title or "(Không tiêu đề)").strip()
    if len(clean_title) > 55:
        clean_title = clean_title[:52] + "..."
    return f"#{wp_id} - {clean_title} [{status}]"


def _parse_wp_id_from_choice(choice: str | None) -> int | None:
    if not choice or not str(choice).startswith("#"):
        return None
    try:
        return int(str(choice).split(" - ", 1)[0].lstrip("#").strip())
    except (ValueError, IndexError):
        return None


def _format_image_choice(idx: int, img_ref: Any) -> str:
    role = getattr(img_ref, "role", "inline")
    url = getattr(img_ref, "url", "")
    role_lbl = _ROLE_LABELS.get(role, role)
    return f"#{idx + 1} [{role_lbl}] {_filename_from_url(url)}"


def _parse_image_index(choice: str | None, total: int) -> int:
    if total <= 0:
        return 0
    if choice and str(choice).startswith("#"):
        try:
            idx = int(str(choice).split(" ", 1)[0].lstrip("#").strip()) - 1
            if 0 <= idx < total:
                return idx
        except (ValueError, IndexError):
            pass
    return 0


def _format_detail_header_html(detail: Any) -> str:
    """Thanh liên kết nhanh phía trên form quản lý bài WordPress."""
    if not detail:
        return '<div class="wpa-empty">Chọn một bài viết hoặc sản phẩm ở bảng trên để xem và chỉnh sửa.</div>'

    kind, label = _STATUS_BADGE_KIND.get(detail.status, ("neutral", detail.status))
    parts = [
        status_badge(kind, label),
        f'<span class="wpa-studio-meta-item"><span class="wpa-studio-meta-label">WP ID</span> #{detail.id}</span>',
    ]
    if detail.modified and detail.modified != "-":
        parts.append(
            f'<span class="wpa-studio-meta-item"><span class="wpa-studio-meta-label">Cập nhật</span> '
            f'{html.escape(str(detail.modified))}</span>'
        )
    if detail.local_post_id:
        parts.append(status_badge("info", f"Kho bài #{detail.local_post_id}"))

    links: list[str] = []
    if detail.url:
        links.append(
            f'<a href="{html.escape(detail.url, quote=True)}" target="_blank" rel="noopener noreferrer" '
            f'class="wpa-url-pill">{svg_icon("globe", size=13)} Xem bài</a>'
        )
    if detail.edit_url:
        links.append(
            f'<a href="{html.escape(detail.edit_url, quote=True)}" target="_blank" rel="noopener noreferrer" '
            f'class="wpa-url-pill">{svg_icon("settings", size=13)} wp-admin</a>'
        )

    return f'<div class="wpa-studio-meta">{"".join(parts)}{"".join(links)}</div>'


def _format_selected_image_url_html(img_ref: Any | None, resolved_id: int | None = None) -> str:
    if not img_ref or not getattr(img_ref, "url", ""):
        return '<div class="wpa-empty">Bài viết chưa có ảnh hoặc chưa chọn ảnh.</div>'
    role = getattr(img_ref, "role", "inline")
    role_lbl = _ROLE_LABELS.get(role, role)
    url = str(getattr(img_ref, "url", ""))
    mid = resolved_id if resolved_id is not None else getattr(img_ref, "id", None)
    id_part = f"Media #{mid} · " if mid else "Ảnh nhúng · "
    return (
        '<div class="wpa-studio-meta">'
        f'{status_badge("ok", "URL gốc được giữ nguyên")}'
        f'{status_badge("neutral", role_lbl)}'
        f'<span class="wpa-url-pill">{svg_icon("link", size=13)} {html.escape(id_part + url)}</span>'
        '</div>'
    )


def _render_content_preview(html_body: str) -> str:
    body = (html_body or "").strip()
    if not body:
        return '<div class="wpa-empty">Bài viết chưa có nội dung HTML.</div>'
    return f'<div class="wpa-card">{body}</div>'


# ── API công khai giữ tương thích 100% với main_ui.py & tests ───────────────

def load_remote(site: str, post_type: str, status: str, search: str, page) -> tuple[pd.DataFrame, str]:
    """Tải 1 trang danh sách từ website."""
    df, info_md, _, _ = load_remote_with_choices(site, post_type, status, search, page)
    return df, info_md


def load_remote_with_choices(
    site: str,
    post_type: str,
    status: str,
    search: str,
    page,
) -> tuple[pd.DataFrame, str, dict, list[dict[str, Any]]]:
    """Tải danh sách bài từ WordPress kèm danh sách lựa chọn cho dropdown."""
    empty_df = pd.DataFrame(columns=_COLS)
    empty_dd = gr.update(choices=[], value=None)
    if not site:
        return empty_df, "Lỗi: Chưa chọn website.", empty_dd, []
    try:
        page_no = max(1, int(page or 1))
    except (TypeError, ValueError):
        page_no = 1
    try:
        api_status = "any" if (not status or status in ("any", _STATUS_ALL)) else status
        res = sync_service.list_remote(site, post_type, api_status, search or "", page_no, PER_PAGE)
    except ServiceError as e:
        return empty_df, f"Lỗi: {e.message}", empty_dd, []
    except Exception as e:  # noqa: BLE001
        logger.exception("Lỗi tải danh sách WordPress")
        return empty_df, f"Lỗi: {e}", empty_dd, []

    rows = [
        {
            "WP ID": i.id,
            "Tiêu đề": i.title,
            "Trạng thái WP": i.status,
            "Cập nhật": i.modified,
            "Link": i.url or "-",
            "Bài trong kho": f"#{i.local_post_id}" if i.local_post_id else "-",
        }
        for i in res.items
    ]
    df = pd.DataFrame(rows, columns=_COLS)
    choices = [_format_item_choice(i.id, i.title, i.status) for i in res.items]
    items_meta = [{"id": i.id, "title": i.title, "status": i.status} for i in res.items]
    pages = max(1, -(-res.total // PER_PAGE)) if res.total else 1
    info_md = f"**{site}** · {res.total} mục · trang {res.page}/{pages} · Bấm vào một dòng để mở chi tiết"
    return df, info_md, gr.update(choices=choices, value=choices[0] if choices else None), items_meta


def refresh_sites(current: str | None = None):
    """Cập nhật danh sách website khi mở tab; giữ website đang chọn nếu còn."""
    names = site_service.list_site_names()
    value = current if current in names else (names[0] if names else None)
    return gr.update(choices=names, value=value)


# ── Tải chi tiết bài WordPress & tải ảnh vào Mini Editor ─────────────────────

def _download_remote_image(
    site_name: str,
    img_ref: Any,
) -> tuple[str, RemoteMediaItem | None, str]:
    """
    Tải ảnh WordPress về máy để sửa.
    Nếu ảnh nhúng (inline) chưa có attachment ID, tự động tra cứu qua lookup_wp_media_by_url.
    Trả về (local_path, RemoteMediaItem | None, status_html).
    """
    url = str(getattr(img_ref, "url", "") or "").strip()
    media_id = getattr(img_ref, "id", None)
    if not url:
        return "", None, format_status_html("warn", "Ảnh không có URL hợp lệ")

    item: RemoteMediaItem | None = None
    if media_id is None:
        try:
            item = media_studio.lookup_wp_media_by_url(site_name, url)
        except ServiceError as e:
            return "", None, format_status_html("warn", "Không tìm thấy trong Media Library", e.message)
        except Exception as e:
            logger.exception("Lỗi tra cứu ảnh nhúng theo URL")
            return "", None, format_status_html("err", "Lỗi tra cứu ảnh", str(e))
    else:
        item = RemoteMediaItem(
            id=int(media_id),
            title=str(getattr(img_ref, "alt", "") or _filename_from_url(url)),
            url=url,
            filename=_filename_from_url(url),
            mime_type="",
            width=0,
            height=0,
            file_size=0,
            date="",
        )

    try:
        local_path = media_studio.download_wp_media(site_name, item)
    except ServiceError as e:
        return "", item, format_status_html("err", "Không tải được ảnh", e.message)
    except Exception as e:
        logger.exception("Lỗi tải ảnh WordPress")
        return "", item, format_status_html("err", "Không tải được ảnh", str(e))

    return (
        local_path,
        item,
        format_status_html("ok", "Đã nạp ảnh từ WordPress", f"#{item.id} · {item.filename}"),
    )


def on_select_post_image(
    choice: str | None,
    site_name: str | None,
    images_state: list[Any] | None,
    view_mode: str | None = None,
):
    """Chọn một ảnh trong bài WordPress và tải về Mini Image Editor."""
    images = list(images_state or [])
    if not site_name or not images:
        return (
            _format_selected_image_url_html(None),
            "",
            "",
            None,
            dict(DEFAULT_TRANSFORM),
            None,
            format_meta_html(None),
            format_status_html("neutral", "Bài viết chưa có ảnh"),
        )
    idx = _parse_image_index(choice, len(images))
    img_ref = images[idx]
    local_path, wp_item, st_html = _download_remote_image(site_name, img_ref)
    resolved_id = wp_item.id if wp_item else getattr(img_ref, "id", None)
    url_html = _format_selected_image_url_html(img_ref, resolved_id=resolved_id)
    if not local_path:
        return (
            url_html,
            "",
            "",
            wp_item,
            dict(DEFAULT_TRANSFORM),
            None,
            format_meta_html(None, None, wp_item),
            st_html,
        )
    return (
        url_html,
        local_path,
        "",
        wp_item,
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(local_path, ""),
        format_meta_html(local_path, None, wp_item),
        st_html,
    )


def on_open_remote_detail(
    site_name: str | None,
    post_type: str,
    wp_id: int | None,
    view_mode: str | None = None,
):
    """Tải chi tiết bài viết / sản phẩm WordPress và nạp ảnh đầu tiên vào Mini Editor."""
    if not site_name or not wp_id:
        return (
            gr.update(visible=False),
            None,
            [],
            _format_detail_header_html(None),
            "",
            "publish",
            gr.update(visible=True),
            "",
            "",
            "",
            "",
            "",
            _render_content_preview(""),
            "",
            format_status_html("warn", "Chọn bài viết để mở chi tiết"),
            False,
            "",
            None,
            gr.update(choices=[], value=None),
            _format_selected_image_url_html(None),
            "",
            "",
            None,
            dict(DEFAULT_TRANSFORM),
            None,
            format_meta_html(None),
            format_status_html("neutral", "Chưa chọn ảnh"),
        )

    try:
        detail = sync_service.get_remote_detail(site_name, post_type, wp_id)
    except ServiceError as e:
        return (
            gr.update(visible=True),
            None,
            [],
            format_status_html("err", "Không mở được chi tiết", e.message),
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
            format_status_html("err", "Không mở được chi tiết", e.message),
            False,
            "",
            None,
            gr.update(choices=[], value=None),
            _format_selected_image_url_html(None),
            "",
            "",
            None,
            dict(DEFAULT_TRANSFORM),
            None,
            format_meta_html(None),
            format_status_html("neutral", "Chưa chọn ảnh"),
        )
    except Exception as e:
        logger.exception("Lỗi mở chi tiết bài WordPress #%s", wp_id)
        return (
            gr.update(visible=True),
            None,
            [],
            format_status_html("err", "Lỗi tải chi tiết", str(e)),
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
            format_status_html("err", "Lỗi tải chi tiết", str(e)),
            False,
            "",
            None,
            gr.update(choices=[], value=None),
            _format_selected_image_url_html(None),
            "",
            "",
            None,
            dict(DEFAULT_TRANSFORM),
            None,
            format_meta_html(None),
            format_status_html("neutral", "Chưa chọn ảnh"),
        )

    is_product = detail.type == "product"
    edit_status_val = detail.status if detail.status in _EDIT_STATUS_CHOICES else "draft"
    cats_text = ", ".join(detail.categories or [])
    tags_text = ", ".join(detail.tags or [])

    images = list(detail.images or [])
    gallery_items = [
        (img.url, f"{_ROLE_LABELS.get(img.role, img.role)} · {_filename_from_url(img.url)}")
        for img in images
        if getattr(img, "url", "")
    ]
    img_choices = [_format_image_choice(idx, img) for idx, img in enumerate(images)]
    first_choice = img_choices[0] if img_choices else None

    if images:
        url_html, local_path, active_ed, wp_item, tf, slider_val, meta_html, img_status = on_select_post_image(
            first_choice, site_name, images, view_mode
        )
    else:
        url_html = _format_selected_image_url_html(None)
        local_path = ""
        active_ed = ""
        wp_item = None
        tf = dict(DEFAULT_TRANSFORM)
        slider_val = None
        meta_html = format_meta_html(None)
        img_status = format_status_html("neutral", "Bài viết chưa có ảnh")

    return (
        gr.update(visible=True),
        detail,
        images,
        _format_detail_header_html(detail),
        detail.title,
        edit_status_val,
        gr.update(visible=is_product),
        detail.regular_price or "",
        detail.sale_price or "",
        cats_text,
        tags_text,
        detail.short_description or "",
        _render_content_preview(detail.content),
        detail.content or "",
        format_status_html("ok", f"Đã mở #{detail.id}", detail.title),
        False,
        "",
        gallery_items if gallery_items else None,
        gr.update(choices=img_choices, value=first_choice),
        url_html,
        local_path,
        active_ed,
        wp_item,
        tf,
        slider_val,
        meta_html,
        img_status,
    )


def on_save_remote_item(
    site_name: str | None,
    post_type: str,
    active_detail: Any,
    title: str,
    status: str,
    reg_price: str,
    sale_price: str,
    categories_csv: str,
    tags_csv: str,
    short_desc: str,
    content_html: str,
):
    """Lưu thay đổi tiêu đề, trạng thái, giá, danh mục, tag, mô tả ngắn, nội dung lên WordPress."""
    if not site_name or not active_detail:
        return (
            active_detail,
            gr.update(),
            gr.update(),
            format_status_html("warn", "Chưa mở bài viết nào"),
        )
    try:
        updated = sync_service.update_remote_item(
            site_name,
            post_type,
            active_detail.id,
            title=(title or "").strip(),
            status=status or "draft",
            content=content_html or "",
            short_description=short_desc or "",
            regular_price=(reg_price or "").strip(),
            sale_price=(sale_price or "").strip(),
            category_names=_split_csv(categories_csv),
            tag_names=_split_csv(tags_csv),
        )
    except ServiceError as e:
        return (
            active_detail,
            gr.update(),
            gr.update(),
            format_status_html("err", "Lưu lên WordPress thất bại", e.message),
        )
    except Exception as e:
        logger.exception("Lỗi cập nhật bài WordPress #%s", getattr(active_detail, "id", ""))
        return (
            active_detail,
            gr.update(),
            gr.update(),
            format_status_html("err", "Lưu lên WordPress thất bại", str(e)),
        )

    return (
        updated,
        _format_detail_header_html(updated),
        _render_content_preview(updated.content),
        format_status_html("ok", "Đã lưu lên WordPress", f"#{updated.id} · {updated.status}"),
    )


def on_trash_remote_item(
    site_name: str | None,
    post_type: str,
    active_detail: Any,
    confirm: bool,
):
    """Chuyển bài viết / sản phẩm đang mở vào thùng rác WordPress."""
    if not site_name or not active_detail:
        return False, format_status_html("warn", "Chưa mở bài viết nào")
    try:
        msg = sync_service.trash_remote_item(site_name, post_type, active_detail.id, confirm=bool(confirm))
    except ServiceError as e:
        return confirm, format_status_html("err", "Chuyển thùng rác thất bại", e.message)
    except Exception as e:
        logger.exception("Lỗi chuyển bài WordPress #%s vào thùng rác", getattr(active_detail, "id", ""))
        return confirm, format_status_html("err", "Chuyển thùng rác thất bại", str(e))
    return False, format_status_html("ok", "Đã chuyển vào thùng rác", msg)


def on_check_remote_plugin(site_name: str | None) -> str:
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


def on_replace_post_wp_image(
    site_name: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    active_edited: str | None,
) -> str:
    """Ghi đè ảnh của bài WordPress tại chỗ và xác nhận URL gốc được giữ nguyên 100%."""
    if not site_name:
        return format_status_html("warn", "Chưa chọn website")
    if not active_wp_item:
        return format_status_html("warn", "Ảnh này chưa xác định được Media ID trên WordPress")
    if not active_edited or not Path(active_edited).is_file():
        return format_status_html("warn", "Bấm Áp dụng xem trước trước khi ghi đè")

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

    verified_url = (res.get("url") if isinstance(res, dict) else None) or orig_url
    url_preserved = res.get("url_preserved", True) if isinstance(res, dict) else True
    if url_preserved:
        return format_status_html("ok", "Đã ghi đè · URL giữ nguyên 100%", verified_url)
    return format_status_html("warn", "Đã ghi đè nhưng URL thay đổi", verified_url)


def on_restore_post_wp_image(
    site_name: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
) -> str:
    if not site_name:
        return format_status_html("warn", "Chưa chọn website")
    if not active_wp_item:
        return format_status_html("warn", "Chưa chọn ảnh WordPress")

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
    return format_status_html("ok", "Đã khôi phục ảnh gốc", str(msg))


# ── Dựng giao diện Tab Trên WordPress ────────────────────────────────────────

def build_tab_remote() -> dict[str, Any]:
    names = site_service.list_site_names()

    remote_items_state = gr.State([])
    active_detail_state = gr.State(None)
    post_images_state = gr.State([])
    content_edit_mode_state = gr.State(False)

    with gr.Row(equal_height=False, elem_classes=["wpa-filter-bar"]):
        site = gr.Dropdown(label="Website", choices=names, value=names[0] if names else None, scale=2, min_width=150)
        post_type = gr.Dropdown(label="Loại", choices=_TYPE_CHOICES, value=_TYPE_CHOICES[0], scale=2, min_width=165)
        status = gr.Dropdown(label="Trạng thái", choices=_STATUS_CHOICES, value=_STATUS_ALL, scale=1, min_width=110)
        search = gr.Textbox(label="Tìm theo tên", placeholder="Tên sản phẩm hoặc bài viết", lines=1, scale=3, min_width=180)
        page = gr.Number(label="Trang", value=1, precision=0, minimum=1, scale=0, min_width=85)
        load_btn = gr.Button("Tải danh sách", variant="primary", size="sm", scale=0, icon=icon_path("download"))

    info = gr.Markdown("")
    table = gr.Dataframe(
        value=pd.DataFrame(columns=_COLS),
        headers=_COLS,
        interactive=False,
        wrap=True,
        max_height=220,
    )

    with gr.Row(equal_height=False):
        item_selector = gr.Dropdown(
            label="Chọn bài cần quản lý",
            choices=[],
            value=None,
            interactive=True,
            scale=1,
        )
        open_detail_btn = gr.Button(
            "Mở chi tiết",
            variant="secondary",
            icon=icon_path("eye"),
            size="sm",
            scale=0,
        )

    # ── Trình quản lý chi tiết (sub-tab toàn chiều rộng) ─────────────────────
    with gr.Group(visible=False) as detail_panel:
        detail_header_html = gr.HTML(value=_format_detail_header_html(None))

        with gr.Tabs():
            with gr.TabItem("Nội dung & Thông tin"):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=5, min_width=360):
                        edit_title = gr.Textbox(label="Tiêu đề", lines=1, interactive=True)
                        edit_status = gr.Dropdown(
                            label="Trạng thái",
                            choices=_EDIT_STATUS_CHOICES,
                            value="publish",
                            interactive=True,
                        )

                        with gr.Row(visible=True, equal_height=False) as price_row:
                            edit_reg_price = gr.Textbox(label="Giá gốc", placeholder="VD: 5500000", lines=1, interactive=True)
                            edit_sale_price = gr.Textbox(label="Giá khuyến mại", placeholder="Để trống nếu không giảm", lines=1, interactive=True)

                        with gr.Row(equal_height=False):
                            edit_categories = gr.Textbox(
                                label="Danh mục",
                                placeholder="Ngăn cách bằng dấu phẩy",
                                lines=1,
                                interactive=True,
                            )
                            edit_tags = gr.Textbox(
                                label="Tag",
                                placeholder="Ngăn cách bằng dấu phẩy",
                                lines=1,
                                interactive=True,
                            )

                        with gr.Accordion("Mô tả ngắn", open=False):
                            edit_short_desc = gr.Code(
                                label="Mô tả ngắn (HTML)",
                                language="html",
                                lines=4,
                                interactive=True,
                            )

                        with gr.Accordion("Thùng rác", open=False):
                            trash_confirm_chk = gr.Checkbox(
                                label="Xác nhận chuyển bài này vào thùng rác WordPress",
                                value=False,
                            )
                            with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                                trash_remote_btn = gr.Button(
                                    "Chuyển thùng rác",
                                    variant="stop",
                                    size="sm",
                                    scale=0,
                                    icon=icon_path("trash"),
                                )
                            trash_remote_status = gr.HTML(value="")

                    with gr.Column(scale=7, min_width=460):
                        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                            toggle_content_btn = gr.Button(
                                "Xem trước / Sửa HTML",
                                variant="secondary",
                                size="sm",
                                scale=0,
                                icon=icon_path("code"),
                            )
                        content_preview = gr.HTML(label="Xem trước nội dung", visible=True, max_height=480)
                        edit_content = gr.Code(
                            label="Nội dung HTML",
                            language="html",
                            lines=14,
                            visible=False,
                            interactive=True,
                        )

                with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                    save_remote_btn = gr.Button(
                        "Lưu lên WordPress",
                        variant="primary",
                        size="sm",
                        scale=0,
                        icon=icon_path("save"),
                    )
                    save_remote_status = gr.HTML(value="")

            with gr.TabItem("Ảnh & Giữ nguyên URL"):
                with gr.Row(equal_height=False, elem_classes=["wpa-studio-bar"]):
                    plugin_status = gr.HTML(value=status_badge("neutral", "Chưa kiểm tra"), scale=1)
                    check_plugin_btn = gr.Button(
                        "Kiểm tra plugin",
                        variant="secondary",
                        icon=icon_path("plug"),
                        size="sm",
                        scale=0,
                    )
                    plugin_zip_btn = gr.DownloadButton(
                        "Tải plugin (.zip)",
                        value=_safe_plugin_zip(),
                        variant="secondary",
                        icon=icon_path("download"),
                        size="sm",
                        scale=0,
                    )

                with gr.Row(equal_height=False):
                    with gr.Column(scale=4, min_width=300):
                        with gr.Group(elem_classes=["wpa-wp-img-card"]):
                            remote_vlist_html = gr.HTML(value=render_remote_images_vlist([]))
                            remote_vlist_click = gr.Textbox(
                                value="",
                                show_label=False,
                                container=False,
                                interactive=True,
                                visible=True,
                                elem_id=REMOTE_VLIST_TARGET_ID,
                                elem_classes=["wpa-vlist-bridge"],
                            )
                            post_images_gallery = gr.Gallery(
                                label="Ảnh trong bài (đại diện, album, trong nội dung)",
                                columns=4,
                                rows=1,
                                height=130,
                                interactive=False,
                                object_fit="contain",
                                visible=False,
                            )
                            post_image_picker = gr.Dropdown(
                                label="Chọn ảnh để chỉnh sửa",
                                choices=[],
                                value=None,
                                interactive=True,
                            )
                            selected_url_html = gr.HTML(value=_format_selected_image_url_html(None))

                    with gr.Column(scale=8, min_width=520):
                        with gr.Accordion("Chỉnh ảnh nhanh", open=True):
                            mini = build_mini_editor(
                                mode="wp_remote",
                                show_picker=False,
                                slider_height=340,
                                layout="horizontal",
                            )

    # ── Gắn kết sự kiện ──────────────────────────────────────────────────────
    has_crop_editor = "crop_editor" in mini
    detail_outputs = [
        detail_panel,
        active_detail_state,
        post_images_state,
        detail_header_html,
        edit_title,
        edit_status,
        price_row,
        edit_reg_price,
        edit_sale_price,
        edit_categories,
        edit_tags,
        edit_short_desc,
        content_preview,
        edit_content,
        save_remote_status,
        trash_confirm_chk,
        trash_remote_status,
        post_images_gallery,
        post_image_picker,
        selected_url_html,
        mini["active_original_state"],
        mini["active_edited_state"],
        mini["active_wp_item_state"],
        mini["transform_state"],
        mini["slider"],
        mini["meta_html"],
        mini["status_html"],
    ]
    if has_crop_editor:
        detail_outputs.append(mini["crop_editor"])
    detail_outputs.append(remote_vlist_html)

    def _with_detail_extras(res: tuple) -> tuple:
        extra: list[Any] = []
        if has_crop_editor:
            extra.append(res[20] or None)
        extra.append(render_remote_images_vlist(res[2], selected_index=0))
        return (*res, *extra)

    load_btn.click(
        fn=load_remote_with_choices,
        inputs=[site, post_type, status, search, page],
        outputs=[table, info, item_selector, remote_items_state],
    )

    def _on_table_select(evt: gr.SelectData, site_val, ptype_val):
        wp_id = None
        try:
            row = evt.row_value or []
            if row:
                wp_id = int(str(row[0]).lstrip("#").strip())
        except Exception as e:
            logger.warning("Không đọc được WP ID từ dòng bảng: %s", e)
        return _with_detail_extras(on_open_remote_detail(site_val, ptype_val, wp_id))

    table.select(
        fn=_on_table_select,
        inputs=[site, post_type],
        outputs=detail_outputs,
    )

    def _on_open_btn(choice_str, site_val, ptype_val):
        wp_id = _parse_wp_id_from_choice(choice_str)
        return _with_detail_extras(on_open_remote_detail(site_val, ptype_val, wp_id))

    open_detail_btn.click(
        fn=_on_open_btn,
        inputs=[item_selector, site, post_type],
        outputs=detail_outputs,
    )

    def _toggle_content_mode(is_html_mode, html_val):
        next_mode = not bool(is_html_mode)
        if next_mode:
            return gr.update(visible=False), gr.update(visible=True, value=html_val or ""), next_mode
        return gr.update(visible=True, value=_render_content_preview(html_val or "")), gr.update(visible=False), next_mode

    toggle_content_btn.click(
        fn=_toggle_content_mode,
        inputs=[content_edit_mode_state, edit_content],
        outputs=[content_preview, edit_content, content_edit_mode_state],
    )

    save_remote_btn.click(
        fn=on_save_remote_item,
        inputs=[
            site,
            post_type,
            active_detail_state,
            edit_title,
            edit_status,
            edit_reg_price,
            edit_sale_price,
            edit_categories,
            edit_tags,
            edit_short_desc,
            edit_content,
        ],
        outputs=[active_detail_state, detail_header_html, content_preview, save_remote_status],
    )

    trash_remote_btn.click(
        fn=on_trash_remote_item,
        inputs=[site, post_type, active_detail_state, trash_confirm_chk],
        outputs=[trash_confirm_chk, trash_remote_status],
    ).then(
        fn=load_remote_with_choices,
        inputs=[site, post_type, status, search, page],
        outputs=[table, info, item_selector, remote_items_state],
    )

    check_plugin_btn.click(
        fn=on_check_remote_plugin,
        inputs=[site],
        outputs=[plugin_status],
    )

    image_select_outputs = [
        selected_url_html,
        mini["active_original_state"],
        mini["active_edited_state"],
        mini["active_wp_item_state"],
        mini["transform_state"],
        mini["slider"],
        mini["meta_html"],
        mini["status_html"],
    ]
    if has_crop_editor:
        image_select_outputs.append(mini["crop_editor"])
    image_select_outputs.append(remote_vlist_html)

    def _on_pick_image(choice, site_val, images_list):
        images = list(images_list or [])
        idx = _parse_image_index(choice, len(images)) if images else 0
        res = on_select_post_image(choice, site_val, images)
        extra: list[Any] = []
        if has_crop_editor:
            extra.append(res[1] or None)
        extra.append(render_remote_images_vlist(images, selected_index=idx))
        return (*res, *extra)

    post_image_picker.input(
        fn=_on_pick_image,
        inputs=[post_image_picker, site, post_images_state],
        outputs=image_select_outputs,
    )

    def _on_remote_vlist_click(payload, site_val, images_list):
        images = list(images_list or [])
        idx = parse_vlist_click(payload, len(images))
        if idx is None or not images:
            return (gr.update(), *[gr.update()] * len(image_select_outputs))
        choice = _format_image_choice(idx, images[idx])
        res = _on_pick_image(choice, site_val, images)
        return (gr.update(value=choice), *res)

    remote_vlist_click.change(
        fn=_on_remote_vlist_click,
        inputs=[remote_vlist_click, site, post_images_state],
        outputs=[post_image_picker, *image_select_outputs],
    )

    def _on_gallery_select(evt: gr.SelectData, site_val, images_list):
        images = list(images_list or [])
        idx = evt.index if isinstance(evt.index, int) else 0
        if not images or idx < 0 or idx >= len(images):
            return (gr.update(), *[gr.update()] * len(image_select_outputs))
        choice = _format_image_choice(idx, images[idx])
        res = _on_pick_image(choice, site_val, images)
        return (gr.update(value=choice), *res)

    post_images_gallery.select(
        fn=_on_gallery_select,
        inputs=[site, post_images_state],
        outputs=[post_image_picker, *image_select_outputs],
    )

    mini["replace_wp_btn"].click(
        fn=on_replace_post_wp_image,
        inputs=[site, mini["active_wp_item_state"], mini["active_edited_state"]],
        outputs=[mini["status_html"]],
    )

    mini["restore_wp_btn"].click(
        fn=on_restore_post_wp_image,
        inputs=[site, mini["active_wp_item_state"]],
        outputs=[mini["status_html"]],
    )

    return {
        "site": site,
        "post_type": post_type,
        "status": status,
        "search": search,
        "page": page,
        "load_btn": load_btn,
        "table": table,
        "info": info,
        "item_selector": item_selector,
        "open_detail_btn": open_detail_btn,
        "detail_panel": detail_panel,
        "edit_title": edit_title,
        "edit_status": edit_status,
        "edit_reg_price": edit_reg_price,
        "edit_sale_price": edit_sale_price,
        "edit_categories": edit_categories,
        "edit_tags": edit_tags,
        "edit_short_desc": edit_short_desc,
        "edit_content": edit_content,
        "save_remote_btn": save_remote_btn,
        "trash_confirm_chk": trash_confirm_chk,
        "trash_remote_btn": trash_remote_btn,
        "plugin_status": plugin_status,
        "check_plugin_btn": check_plugin_btn,
        "plugin_zip_btn": plugin_zip_btn,
        "post_images_gallery": post_images_gallery,
        "remote_vlist_html": remote_vlist_html,
        "remote_vlist_click": remote_vlist_click,
        "post_image_picker": post_image_picker,
        "mini_editor": mini,
    }
