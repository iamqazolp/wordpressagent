from __future__ import annotations

import html
import logging
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import gradio as gr
import pandas as pd

from core.timeutil import TZ_LABEL, fmt_vn, now_vn
from services import dashboard as dash_service
from services import media_studio
from services import posts as post_service
from services import sites as site_service
from services import sync as sync_service
from services import taxonomy as taxonomy_svc
from services.errors import PublishError, ServiceError
from services.media_studio import RemoteMediaItem
from ui import batch as batch_ui
from ui import taxonomy_records as tr
from ui.common import (
    extract_file_paths,
    extract_gallery_paths,
    extract_id_from_choice,
    merge_image_selection,
)
from ui.icons import icon_path, section_header, status_badge, svg_icon
from ui.image_list import parse_vlist_click, render_vertical_image_list
from ui.mini_image_editor import (
    DEFAULT_TRANSFORM,
    build_mini_editor,
    format_meta_html,
    format_status_html,
    make_indexed_choices,
    on_mini_select_image,
    parse_indexed_choice,
    resolve_slider_pair,
    wire_history_mini_editor,
)
from ui.preview import make_preview_html
from ui.sync_panel import build_history_sync

logger = logging.getLogger(__name__)

ALL = "Tất cả"
_STATUS_FILTERS = {
    "Đã lưu": post_service.STATUS_SAVED,
    "Đã đăng": ("published",),
    "Nháp WP": ("draft",),
    "Hẹn giờ": ("scheduled",),
    "Lỗi": post_service.STATUS_FAILED,
    "Thùng rác": ("trashed",),
}
_STATUS_FILTER_CHOICES = [ALL, "Đã lưu", "Đã đăng", "Nháp WP", "Hẹn giờ", "Lỗi", "Thùng rác"]
_STATUS_LABELS = {
    "saved": "Đã lưu",
    "published": "Đã đăng",
    "draft": "Nháp WP",
    "scheduled": "Hẹn giờ",
    "failed": "Lỗi",
    "trashed": "Thùng rác WP",
    "missing": "Mất trên WP",
}
_CHOICE_STATUS = {
    "saved": "Đã lưu",
    "published": "Đã đăng",
    "draft": "Nháp WP",
    "scheduled": "Hẹn giờ",
    "trashed": "Thùng rác WP",
    "missing": "Mất trên WP",
}

_SYNC_FILTERS = {
    "Đã đồng bộ": ("synced",),
    "Chưa đẩy WP": ("local_edited",),
    "Chỉ ở máy": ("local",),
    "Xung đột": ("conflict",),
}
_SYNC_FILTER_CHOICES = [ALL, "Đã đồng bộ", "Chưa đẩy WP", "Chỉ ở máy", "Xung đột"]
_SYNC_LABELS = {
    "synced": "Đã đồng bộ",
    "local_edited": "Chưa đẩy WP",
    "local": "Chỉ ở máy",
    "conflict": "Xung đột",
}

_SORT_MAP = {
    "Mới nhất": "newest",
    "Cũ nhất": "oldest",
    "Cập nhật WP": "wp_modified",
    "Tên A-Z": "title_asc",
}
_SORT_CHOICES = list(_SORT_MAP.keys())

DATE_ALL = "Mọi ngày"
_DATE_PRESET_MAP = {
    "Mọi ngày": "all",
    "Hôm nay": "today",
    "7 ngày qua": "7d",
    "30 ngày qua": "30d",
    "90 ngày qua": "90d",
    "Tháng này": "this_month",
    "Tùy chọn": "custom",
}
_DATE_PRESET_CHOICES = list(_DATE_PRESET_MAP.keys())

_STOCK_CHOICES = [
    ("Mặc định", ""),
    ("Còn hàng", "instock"),
    ("Hết hàng", "outofstock"),
    ("Đặt trước", "onbackorder"),
]
_STOCK_VALUES = {"", "instock", "outofstock", "onbackorder"}

_ROLE_LABELS = {
    "featured": "Ảnh đại diện",
    "gallery": "Album",
    "inline": "Trong bài",
}

_TABLE_COLUMNS = [
    "ID",
    "Sản phẩm",
    "Tiêu đề",
    "Website",
    "Loại",
    "Trạng thái",
    "Ảnh",
    "Giá gốc",
    "Giá KM",
    "Danh mục / Tag",
    "Ngày tạo (GMT+7)",
    "Đồng bộ",
]
_NO_DETAIL = ("", "", "", "", "Sản phẩm WooCommerce", "draft", "", "", "*(Chưa chọn bài viết)*", None, None)
_UNSET = object()
HISTORY_VLIST_TARGET_ID = "wpa-history-vlist-click"
HISTORY_VLIST_EMPTY_TEXT = "Bài viết chưa có ảnh."


def render_history_vlist(paths: list[str] | None, selected_index: int = 0) -> str:
    """Render danh sách ảnh dọc của bài viết (thumbnail vuông + tên file + W×H · KB)."""
    items = [p for p in (paths or []) if p]
    idx = max(0, min(int(selected_index or 0), len(items) - 1)) if items else 0
    return render_vertical_image_list(
        items,
        selected_index=idx,
        target_elem_id=HISTORY_VLIST_TARGET_ID,
        empty_text=HISTORY_VLIST_EMPTY_TEXT,
    )


def _site_arg(site_filter: str | None) -> str | None:
    return None if (not site_filter or site_filter == ALL) else site_filter


def _statuses(status_filter: str | None):
    return _STATUS_FILTERS.get(status_filter) if status_filter and status_filter != ALL else None


def _sync_states(sync_filter: str | None):
    return _SYNC_FILTERS.get(sync_filter) if sync_filter and sync_filter != ALL else None


def _sort_key(sort_label: str | None) -> str:
    return _SORT_MAP.get(sort_label or "", "newest")


def _resolve_date_preset(preset_label: str | None) -> tuple[str, str]:
    key = _DATE_PRESET_MAP.get((preset_label or "").strip(), "all")
    if key in ("all", "custom"):
        return "", ""
    resolver = getattr(dash_service, "resolve_date_preset", None)
    if not callable(resolver):
        return "", ""
    d_from, d_to = resolver(key)
    return (
        d_from.isoformat() if d_from is not None else "",
        d_to.isoformat() if d_to is not None else "",
    )


def _parse_category_id(cat_filter: Any) -> int | None:
    if cat_filter is None or cat_filter == "" or cat_filter == ALL or cat_filter == 0 or cat_filter == "0":
        return None
    if isinstance(cat_filter, int):
        return cat_filter if cat_filter > 0 else None
    text = str(cat_filter).strip()
    if not text or text == ALL:
        return None
    if text.startswith("#"):
        try:
            cid = int(text.split(" - ", 1)[0].lstrip("#").strip())
            return cid if cid > 0 else None
        except ValueError:
            return None
    try:
        cid = int(text)
        return cid if cid > 0 else None
    except ValueError:
        return None


def _load_category_filter_choices(site_filter: str = ALL) -> list[tuple[str, int]]:
    """Tải danh mục đã cache từ services.taxonomy cho bộ lọc nhanh."""
    choices: list[tuple[str, int]] = [(ALL, 0)]
    seen: set[int] = set()
    try:
        site = _site_arg(site_filter)
        site_names = [site] if site else site_service.list_site_names()
    except Exception:
        site_names = []
    multi_site = len(site_names) > 1
    for sname in site_names:
        if not sname:
            continue
        for scope in ("product", "post"):
            try:
                ctrl = taxonomy_svc.article_controls({sname: {}}, sname, scope)
                for label, cid in (ctrl.choices or []):
                    cid_int = int(cid)
                    if cid_int in seen:
                        continue
                    seen.add(cid_int)
                    disp = f"{label} ({sname})" if multi_site else str(label)
                    choices.append((disp, cid_int))
            except Exception:
                continue
    return choices


def _count_total(site_filter: str = ALL) -> int:
    site = _site_arg(site_filter)
    fn = getattr(post_service, "count_total_posts", None) or getattr(post_service, "count_posts", None)
    if callable(fn):
        try:
            return int(fn(site))
        except Exception:
            pass
    try:
        rows = post_service.list_posts(site)
        return len(rows or [])
    except Exception:
        return 0


def format_filter_count_html(shown: int, total: int) -> str:
    """Hiển thị badge số bài viết khớp bộ lọc."""
    n_shown = max(0, int(shown or 0))
    n_total = max(n_shown, int(total or 0))
    return (
        '<div class="wpa-filter-meta">'
        f'{status_badge("neutral", f"Hiển thị {n_shown} / {n_total} bài")}'
        "</div>"
    )


def _list_rows(
    site_filter: str = ALL,
    status_filter: str = ALL,
    *,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = None,
    post_type: str | None = None,
    missing_images: bool = False,
    missing_category: bool = False,
    sort_by: str = "Mới nhất",
    date_from: str | None = None,
    date_to: str | None = None,
) -> list | None:
    site = _site_arg(site_filter)
    sts = _statuses(status_filter)
    sync_sts = _sync_states(sync_filter)
    cat_id = _parse_category_id(cat_filter)
    sort_k = _sort_key(sort_by)
    q = (search or "").strip()
    d_from = (date_from or "").strip() or None
    d_to = (date_to or "").strip() or None

    has_rich = bool(
        q
        or sync_sts is not None
        or cat_id is not None
        or post_type is not None
        or missing_images
        or missing_category
        or sort_k != "newest"
        or d_from is not None
        or d_to is not None
    )
    try:
        if not has_rich:
            return post_service.list_posts(site, sts)
        return post_service.list_posts(
            site,
            sts,
            search=q,
            sync_states=sync_sts,
            category_id=cat_id,
            post_type=post_type,
            missing_images=bool(missing_images),
            missing_category=bool(missing_category),
            sort_by=sort_k,
            date_from=d_from,
            date_to=d_to,
        )
    except TypeError:
        try:
            return post_service.list_posts(site, sts)
        except Exception as e:
            logger.error("Lỗi khi lấy kho bài viết: %s", e)
            return None
    except Exception as e:
        logger.error("Lỗi khi lấy kho bài viết: %s", e)
        return None


def _sync_cell_text(r: Any) -> str:
    sync_st = getattr(r, "sync_state", "local") or "local"
    wp_id = str(getattr(r, "wp_post_id", "") or "").strip()
    label = _SYNC_LABELS.get(sync_st, sync_st)
    return f"{label} (#{wp_id})" if wp_id else label


def _rows_to_df(rows: list | None) -> pd.DataFrame:
    if rows is None:
        return pd.DataFrame()
    data = [
        {
            "ID": r.id,
            "Sản phẩm": r.product_name,
            "Tiêu đề": r.title,
            "Website": r.site_name,
            "Loại": "WooCommerce" if r.post_type == "product" else "Blog",
            "Trạng thái": _STATUS_LABELS.get(r.status, r.status),
            "Ảnh": f"{r.image_count} ảnh" if r.image_count > 0 else "-",
            "Giá gốc": r.regular_price or "-",
            "Giá KM": r.sale_price or "-",
            "Danh mục / Tag": r.taxonomy_summary,
            "Ngày tạo (GMT+7)": fmt_vn(r.created_at, "%Y-%m-%d %H:%M", ""),
            "Đồng bộ": _sync_cell_text(r),
        }
        for r in rows
    ]
    return pd.DataFrame(data) if data else pd.DataFrame(columns=_TABLE_COLUMNS)


def _rows_to_choices(rows: list | None) -> list[str]:
    choices = [
        f"#{r.id} - {r.product_name[:35]} ({r.site_name}) [{_CHOICE_STATUS.get(r.status, 'Lỗi')}]"
        for r in (rows or [])
    ]
    return choices if choices else ["(Chưa có bài viết nào)"]


def fetch_history_data(site_filter: str = ALL, status_filter: str = ALL) -> pd.DataFrame:
    """Lấy dữ liệu kho bài viết từ CSDL với bộ lọc."""
    return _rows_to_df(_list_rows(site_filter, status_filter))


def get_history_post_choices(site_filter: str = ALL, status_filter: str = ALL) -> list[str]:
    """Danh sách lựa chọn bài viết cho Dropdown."""
    return _rows_to_choices(_list_rows(site_filter, status_filter))


def fetch_history_view(site_filter: str = ALL, status_filter: str = ALL) -> tuple[pd.DataFrame, list[str]]:
    """Bảng + danh sách chọn bài từ một lần truy vấn."""
    rows = _list_rows(site_filter, status_filter)
    return _rows_to_df(rows), _rows_to_choices(rows)


def fetch_history_filtered(
    site_filter: str = ALL,
    status_filter: str = ALL,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = 0,
    sort_by: str = "Mới nhất",
    missing_images: bool = False,
    missing_category: bool = False,
    date_from: str = "",
    date_to: str = "",
) -> tuple[pd.DataFrame, list[str], str]:
    """Lấy bảng + dropdown + badge đếm theo bộ lọc đầy đủ."""
    rows = _list_rows(
        site_filter,
        status_filter,
        search=search,
        sync_filter=sync_filter,
        cat_filter=cat_filter,
        missing_images=bool(missing_images),
        missing_category=bool(missing_category),
        sort_by=sort_by,
        date_from=date_from,
        date_to=date_to,
    )
    total = _count_total(site_filter)
    shown = len(rows or [])
    return _rows_to_df(rows), _rows_to_choices(rows), format_filter_count_html(shown, total)


def on_filter_posts(
    site_filter: str = ALL,
    status_filter: str = ALL,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = 0,
    sort_by: str = "Mới nhất",
    missing_images: bool = False,
    missing_category: bool = False,
    date_from: str = "",
    date_to: str = "",
):
    """Xử lý lọc bài viết tức thì từ SQLite."""
    df, choices, count_html = fetch_history_filtered(
        site_filter=site_filter,
        status_filter=status_filter,
        search=search,
        sync_filter=sync_filter,
        cat_filter=cat_filter,
        sort_by=sort_by,
        missing_images=missing_images,
        missing_category=missing_category,
        date_from=date_from,
        date_to=date_to,
    )
    new_val = choices[0] if choices else None
    return df, gr.update(choices=choices, value=new_val), count_html


def on_date_preset_change(
    date_preset: str = DATE_ALL,
    site_filter: str = ALL,
    status_filter: str = ALL,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = 0,
    sort_by: str = "Mới nhất",
    missing_images: bool = False,
    missing_category: bool = False,
    date_from: str = "",
    date_to: str = "",
):
    """Đổi preset ngày trong bộ lọc Bài viết: tự điền Từ ngày / Đến ngày và lọc ngay."""
    label = (date_preset or DATE_ALL).strip() or DATE_ALL
    key = _DATE_PRESET_MAP.get(label, "all")
    if key == "custom":
        new_from = (date_from or "").strip()
        new_to = (date_to or "").strip()
    elif key == "all":
        new_from, new_to = "", ""
    else:
        new_from, new_to = _resolve_date_preset(label)

    df, sel_upd, count_html = on_filter_posts(
        site_filter=site_filter,
        status_filter=status_filter,
        search=search,
        sync_filter=sync_filter,
        cat_filter=cat_filter,
        sort_by=sort_by,
        missing_images=missing_images,
        missing_category=missing_category,
        date_from=new_from,
        date_to=new_to,
    )
    return new_from, new_to, df, sel_upd, count_html


def on_reset_filters():
    """Đặt lại toàn bộ bộ lọc về mặc định và làm mới danh sách."""
    df, choices, count_html = fetch_history_filtered()
    new_val = choices[0] if choices else None
    cat_choices = _load_category_filter_choices(ALL)
    return (
        "",
        ALL,
        ALL,
        ALL,
        gr.update(choices=cat_choices, value=0),
        "Mới nhất",
        False,
        False,
        DATE_ALL,
        "",
        "",
        df,
        gr.update(choices=choices, value=new_val),
        count_html,
    )


def on_pull_from_wordpress(
    site_filter: str = ALL,
    status_filter: str = ALL,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = 0,
    sort_by: str = "Mới nhất",
    missing_images: bool = False,
    missing_category: bool = False,
    date_from: str = "",
    date_to: str = "",
):
    """Kéo bài viết / sản phẩm từ WordPress vào SQLite (2-way pull sync)."""
    site = _site_arg(site_filter)
    try:
        targets = [site] if site else site_service.list_site_names()
    except Exception as e:
        logger.exception("Lỗi đọc danh sách website khi đồng bộ từ WP")
        return (
            gr.update(value=format_status_html("err", "Không đọc được danh sách website", str(e)), visible=True),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    if not targets:
        return (
            gr.update(value=format_status_html("warn", "Chưa có website nào để đồng bộ"), visible=True),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    total_fetched = 0
    total_created = 0
    total_updated = 0
    total_conflicts = 0
    errors: list[str] = []

    for sname in targets:
        try:
            rep = sync_service.pull_from_wordpress(sname)
            total_fetched += int(getattr(rep, "fetched", 0) or 0)
            total_created += int(getattr(rep, "created", 0) or 0)
            total_updated += int(getattr(rep, "updated", 0) or 0)
            total_conflicts += int(getattr(rep, "conflicts", 0) or 0)
            for err in (getattr(rep, "errors", None) or []):
                errors.append(f"{sname}: {err}")
        except ServiceError as e:
            errors.append(f"{sname}: {e.message}")
        except Exception as e:
            logger.exception("Lỗi kéo dữ liệu từ WordPress (%s)", sname)
            errors.append(f"{sname}: {e}")

    summary = f"Đã kéo {total_fetched} bài ({total_created} mới, {total_updated} cập nhật, {total_conflicts} xung đột)"
    if errors and total_fetched == 0:
        banner_html = format_status_html("err", "Đồng bộ từ WP thất bại", "; ".join(errors[:2]))
    elif errors or total_conflicts > 0:
        detail = "; ".join(errors[:2]) if errors else "Có bài xung đột cần xử lý"
        banner_html = format_status_html("warn", summary, detail)
    else:
        banner_html = format_status_html("ok", summary)

    df, choices, count_html = fetch_history_filtered(
        site_filter=site_filter,
        status_filter=status_filter,
        search=search,
        sync_filter=sync_filter,
        cat_filter=cat_filter,
        sort_by=sort_by,
        missing_images=missing_images,
        missing_category=missing_category,
        date_from=date_from,
        date_to=date_to,
    )
    new_val = choices[0] if choices else None
    cat_choices = _load_category_filter_choices(site_filter)
    return (
        gr.update(value=banner_html, visible=True),
        df,
        gr.update(choices=choices, value=new_val),
        count_html,
        gr.update(choices=cat_choices),
    )


def _status_text(d: post_service.PostDetail) -> str:
    return _STATUS_LABELS.get(d.status, d.status)


def _info_md(
    d: post_service.PostDetail,
    date_label: str,
    date_value: str,
    image_count: int,
    status_text: str | None = None,
    link_label: str = "Xem trên web",
    extra: list[str] | None = None,
) -> str:
    """Khung thông tin bài viết hiển thị phía trên form."""
    sync_st = getattr(d, "sync_state", "local") or "local"
    sync_lbl = _SYNC_LABELS.get(sync_st, sync_st)
    wp_id = str(getattr(d, "wp_post_id", "") or "").strip()
    sync_line = f"`{sync_lbl}`" + (f" · WP #{wp_id}" if wp_id else "")
    lines = [
        f"## Bài viết #{d.id}: **{d.product_name}**",
        f"- **Website:** `{d.site_name}` ({d.site_url})",
        f"- **Trạng thái:** `{status_text or _status_text(d)}` · **Đồng bộ:** {sync_line}",
        f"- **Ảnh đính kèm:** {image_count} ảnh",
        f"- **{date_label} ({TZ_LABEL}):** {date_value}",
    ]
    lines += extra or []
    if d.wp_post_url:
        lines.append(f"- **Link WP:** [{link_label}]({d.wp_post_url})")
    return "\n".join(lines)


def _format_builder_banner(d: post_service.PostDetail | None) -> tuple[bool, str]:
    hint = str(getattr(d, "builder_hint", "") or "").strip() if d else ""
    if not hint:
        return False, ""
    wp_id = str(getattr(d, "wp_post_id", "") or "").strip()
    site_url = str(getattr(d, "site_url", "") or "").strip()
    link_url = sync_service.edit_url(site_url, wp_id) if (site_url and wp_id) else (getattr(d, "wp_post_url", "") or "")
    link_html = (
        f' <a href="{html.escape(link_url, quote=True)}" target="_blank" rel="noopener noreferrer" '
        f'class="wpa-url-pill">{svg_icon("settings", size=13)} Mở wp-admin</a>'
        if link_url
        else ""
    )
    msg = f"Trang dùng {hint} — tránh sửa cấu trúc shortcode"
    banner = (
        '<div class="wpa-builder-banner wpa-studio-bar">'
        f'{status_badge("warn", msg)}{link_html}'
        "</div>"
    )
    return True, banner


def _format_conflict_banner(d: post_service.PostDetail | None, message: str = "") -> tuple[bool, str]:
    if not d:
        return False, ""
    sync_st = getattr(d, "sync_state", "local") or "local"
    if sync_st != "conflict":
        return False, ""
    detail = message or "Bản trên WordPress đã thay đổi sau lần đồng bộ cuối. Chọn Ghi đè lên WP hoặc Lấy bản từ WP."
    banner = (
        '<div class="wpa-conflict-banner wpa-studio-bar">'
        f'{status_badge("err", "Xung đột đồng bộ")}'
        f'<span class="wpa-studio-detail">{html.escape(detail)}</span>'
        "</div>"
    )
    return True, banner


def _filename_from_url(url: str) -> str:
    if not url:
        return "image"
    path = unquote(urlparse(url).path)
    return Path(path).name or "image"


def _format_remote_image_choice(idx: int, item: dict[str, Any]) -> str:
    role = str(item.get("role") or "inline")
    role_lbl = _ROLE_LABELS.get(role, role)
    url = str(item.get("url") or "")
    return f"#{idx + 1} [{role_lbl}] {_filename_from_url(url)}"


def _parse_remote_image_index(choice: str | None, total: int) -> int:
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


def _format_remote_image_url_html(item: dict[str, Any] | None, resolved_id: int | None = None) -> str:
    if not item or not item.get("url"):
        return ""
    role = str(item.get("role") or "inline")
    role_lbl = _ROLE_LABELS.get(role, role)
    url = str(item.get("url") or "")
    mid = resolved_id if resolved_id is not None else item.get("id")
    id_part = f"Media #{mid} · " if mid else "Ảnh nhúng · "
    return (
        '<div class="wpa-studio-meta">'
        f'{status_badge("ok", "URL gốc được giữ nguyên")}'
        f'{status_badge("neutral", role_lbl)}'
        f'<span class="wpa-url-pill">{svg_icon("link", size=13)} {html.escape(id_part + url)}</span>'
        "</div>"
    )


def _final_images(gallery_images, new_images_input) -> list[str] | None:
    if gallery_images is _UNSET:
        return extract_file_paths(new_images_input) or None
    if gallery_images is None and not extract_file_paths(new_images_input):
        return None
    return merge_image_selection(gallery_images, new_images_input)


def _call_save_post(
    post_id: int,
    title: str,
    short_desc: str,
    reg_price: str,
    sale_price: str,
    raw_html: str,
    final_images: list[str] | None,
    *,
    slug: str | None = None,
    sku: str | None = None,
    stock_status: str | None = None,
):
    extra_kw: dict[str, Any] = {}
    if slug is not None:
        extra_kw["slug"] = slug
    if sku is not None:
        extra_kw["sku"] = sku
    if stock_status is not None:
        extra_kw["stock_status"] = stock_status

    if not extra_kw:
        return post_service.save_post_edits(
            post_id, title, short_desc, reg_price, sale_price, raw_html, final_images
        )

    save_fn = getattr(post_service, "update_saved_post", None) or post_service.save_post_edits
    try:
        return save_fn(
            post_id, title, short_desc, reg_price, sale_price, raw_html, final_images, **extra_kw
        )
    except TypeError:
        return post_service.save_post_edits(
            post_id, title, short_desc, reg_price, sale_price, raw_html, final_images
        )


def on_select_history_post(choice_str: str) -> tuple:
    """Tải chi tiết và hình ảnh của bài viết được chọn (giữ nguyên hợp đồng 11 phần tử)."""
    post_id = extract_id_from_choice(choice_str)
    if not post_id:
        return _NO_DETAIL

    d = post_service.get_post(post_id)
    if not d:
        return "", "", "", "", "Sản phẩm WooCommerce", "draft", "", "", "Lỗi: Không tìm thấy bài viết.", None, None

    existing = d.existing_image_paths
    extra = [f"- **Lỗi trước đó:** `{d.error_message}`"] if d.error_message else []
    info_md = _info_md(d, "Ngày lưu", fmt_vn(d.created_at, "%Y-%m-%d %H:%M", ""), len(existing))
    if any("_optimized" in Path(p).stem for p in existing):
        info_md += (
            "\n- Cảnh báo: Ảnh có `_optimized` (có thể đã có watermark). "
            "Xoá ảnh khỏi album và thêm lại ảnh gốc trước khi đăng."
        )
    if extra:
        info_md += "\n" + "\n".join(extra)

    return (
        d.title,
        d.short_description,
        d.regular_price,
        d.sale_price,
        "Sản phẩm WooCommerce" if d.post_type == "product" else "Bài viết Blog",
        "draft" if d.status != "published" else "publish",
        make_preview_html(d.raw_html, existing),
        d.raw_html,
        info_md,
        existing if existing else None,
        None,
    )


def on_select_history_post_extra(choice_str: str) -> tuple:
    """Nạp các trường mở rộng (SKU, kho hàng, slug, banner page-builder/xung đột, ảnh WP từ xa)."""
    post_id = extract_id_from_choice(choice_str)
    d = post_service.get_post(post_id) if post_id else None
    if not d:
        return (
            "",
            "",
            "",
            gr.update(value="", visible=False),
            gr.update(value="", visible=False),
            gr.update(visible=False),
            [],
            gr.update(visible=False),
            gr.update(choices=[], value=None),
            "",
            "",
        )

    sku = str(getattr(d, "sku", "") or "")
    raw_stock = str(getattr(d, "stock_status", "") or "")
    stock_val = raw_stock if raw_stock in _STOCK_VALUES else ""
    slug = str(getattr(d, "slug", "") or "")

    b_vis, b_html = _format_builder_banner(d)
    c_vis, c_html = _format_conflict_banner(d)

    raw_remote = list(getattr(d, "remote_images", None) or [])
    remote_imgs = [img for img in raw_remote if isinstance(img, dict) and img.get("url")]
    remote_choices = [_format_remote_image_choice(i, img) for i, img in enumerate(remote_imgs)]
    first_remote = remote_choices[0] if remote_choices else None
    first_url_html = _format_remote_image_url_html(remote_imgs[0]) if remote_imgs else ""

    return (
        sku,
        stock_val,
        slug,
        gr.update(value=b_html, visible=b_vis),
        gr.update(value=c_html, visible=c_vis),
        gr.update(visible=c_vis),
        remote_imgs,
        gr.update(visible=bool(remote_imgs)),
        gr.update(choices=remote_choices, value=first_remote),
        first_url_html,
        "",
    )


def on_gallery_image_select(
    evt: gr.SelectData | Any,
    paths: list[str] | None,
    gallery_val: Any = None,
):
    """Click bất kỳ ảnh nào trong gallery -> chọn trực tiếp ảnh đó trong Chỉnh ảnh nhanh."""
    items = [p for p in (paths or []) if p] or extract_gallery_paths(gallery_val)
    if not items:
        return (
            gr.update(),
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

    raw_idx = getattr(evt, "index", 0) if evt is not None else 0
    if isinstance(raw_idx, (list, tuple)) and raw_idx:
        raw_idx = raw_idx[0]
    try:
        idx = max(0, min(int(raw_idx), len(items) - 1))
    except (TypeError, ValueError):
        idx = 0

    choices = make_indexed_choices(items)
    chosen = choices[idx]
    orig, edited, tf, slider_val, crop_val, meta_html, status_html = on_mini_select_image(chosen, items)
    return (
        gr.update(open=True),
        items,
        gr.update(choices=choices, value=chosen),
        orig,
        edited,
        tf,
        slider_val,
        crop_val,
        meta_html,
        status_html,
    )


def on_history_vlist_click(
    payload: str | None,
    paths: list[str] | None,
    gallery_val: Any = None,
):
    """Click bất kỳ ảnh nào trong danh sách ảnh dọc -> nạp vào Chỉnh ảnh nhanh và tô sáng dòng đang sửa."""
    items = [p for p in (paths or []) if p] or extract_gallery_paths(gallery_val)
    idx = parse_vlist_click(payload, len(items))
    if idx is None or not items:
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
            gr.update(),
        )

    choices = make_indexed_choices(items)
    chosen = choices[idx]
    orig, edited, tf, slider_val, crop_val, meta_html, status_html = on_mini_select_image(chosen, items)
    vlist_html = render_history_vlist(items, selected_index=idx)
    return (
        vlist_html,
        gr.update(open=True),
        items,
        gr.update(choices=choices, value=chosen),
        orig,
        edited,
        tf,
        slider_val,
        crop_val,
        meta_html,
        status_html,
    )


def on_load_history_remote_image(
    choice_str: str | None,
    remote_choice: str | None,
    remote_images: list[dict[str, Any]] | None,
):
    """Tải ảnh WP của bài viết vào Chỉnh ảnh nhanh để chỉnh sửa & ghi đè giữ nguyên URL."""
    post_id = extract_id_from_choice(choice_str)
    images = list(remote_images or [])
    if not post_id or not images:
        return (
            gr.update(),
            "",
            "",
            "",
            None,
            dict(DEFAULT_TRANSFORM),
            None,
            None,
            format_meta_html(None),
            format_status_html("warn", "Bài viết chưa có ảnh WordPress"),
            format_status_html("warn", "Bài viết chưa có ảnh WordPress"),
        )

    d = post_service.get_post(post_id)
    if not d or not d.site_name:
        return (
            gr.update(),
            "",
            "",
            "",
            None,
            dict(DEFAULT_TRANSFORM),
            None,
            None,
            format_meta_html(None),
            format_status_html("err", "Không tìm thấy bài viết"),
            format_status_html("err", "Không tìm thấy bài viết"),
        )

    idx = _parse_remote_image_index(remote_choice, len(images))
    img_dict = images[idx]
    url = str(img_dict.get("url") or "").strip()
    media_id = img_dict.get("id")

    wp_item: RemoteMediaItem | None = None
    if media_id is None:
        try:
            wp_item = media_studio.lookup_wp_media_by_url(d.site_name, url)
        except ServiceError as e:
            st = format_status_html("warn", "Không tìm thấy trong Media Library", e.message)
            return (
                gr.update(open=True),
                _format_remote_image_url_html(img_dict),
                "",
                "",
                None,
                dict(DEFAULT_TRANSFORM),
                None,
                None,
                format_meta_html(None),
                st,
                st,
            )
        except Exception as e:
            logger.exception("Lỗi tra cứu ảnh WP theo URL")
            st = format_status_html("err", "Lỗi tra cứu ảnh", str(e))
            return (
                gr.update(open=True),
                _format_remote_image_url_html(img_dict),
                "",
                "",
                None,
                dict(DEFAULT_TRANSFORM),
                None,
                None,
                format_meta_html(None),
                st,
                st,
            )
    else:
        wp_item = RemoteMediaItem(
            id=int(media_id),
            title=str(img_dict.get("alt") or _filename_from_url(url)),
            url=url,
            filename=_filename_from_url(url),
            mime_type="",
            width=0,
            height=0,
            file_size=0,
            date="",
        )

    try:
        local_path = media_studio.download_wp_media(d.site_name, wp_item)
    except ServiceError as e:
        st = format_status_html("err", "Không tải được ảnh WP", e.message)
        return (
            gr.update(open=True),
            _format_remote_image_url_html(img_dict, resolved_id=wp_item.id if wp_item else None),
            "",
            "",
            wp_item,
            dict(DEFAULT_TRANSFORM),
            None,
            None,
            format_meta_html(None, None, wp_item),
            st,
            st,
        )
    except Exception as e:
        logger.exception("Lỗi tải ảnh WordPress")
        st = format_status_html("err", "Không tải được ảnh WP", str(e))
        return (
            gr.update(open=True),
            _format_remote_image_url_html(img_dict, resolved_id=wp_item.id if wp_item else None),
            "",
            "",
            wp_item,
            dict(DEFAULT_TRANSFORM),
            None,
            None,
            format_meta_html(None, None, wp_item),
            st,
            st,
        )

    ok_st = format_status_html("ok", "Đã nạp ảnh WP", f"#{wp_item.id} · {wp_item.filename}")
    return (
        gr.update(open=True),
        _format_remote_image_url_html(img_dict, resolved_id=wp_item.id),
        local_path,
        "",
        wp_item,
        dict(DEFAULT_TRANSFORM),
        resolve_slider_pair(local_path, ""),
        local_path,
        format_meta_html(local_path, None, wp_item),
        ok_st,
        ok_st,
    )


def on_replace_history_wp_image(
    choice_str: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
    active_edited: str | None,
) -> str:
    """Ghi đè ảnh WordPress của bài viết tại chỗ và giữ nguyên 100% URL gốc."""
    post_id = extract_id_from_choice(choice_str)
    d = post_service.get_post(post_id) if post_id else None
    if not d or not d.site_name:
        return format_status_html("warn", "Chưa chọn bài viết")
    if not active_wp_item:
        return format_status_html("warn", "Bấm Nạp ảnh WP để sửa trước khi ghi đè")
    if not active_edited or not Path(active_edited).is_file():
        return format_status_html("warn", "Bấm Áp dụng chỉnh sửa trước khi ghi đè")

    media_id = active_wp_item.id if isinstance(active_wp_item, RemoteMediaItem) else int(active_wp_item["id"])
    orig_url = (
        active_wp_item.url
        if isinstance(active_wp_item, RemoteMediaItem)
        else str(active_wp_item.get("url") or "")
    )
    try:
        res = media_studio.replace_wp_media_in_place(d.site_name, media_id, active_edited, original_url=orig_url)
    except ServiceError as e:
        return format_status_html("err", "Ghi đè thất bại", e.message)
    except Exception as e:
        logger.exception("Lỗi ghi đè ảnh WordPress từ tab Bài viết")
        return format_status_html("err", "Ghi đè thất bại", str(e))

    if isinstance(res, dict) and res.get("success") is False:
        return format_status_html("err", "Ghi đè thất bại", str(res.get("error") or res.get("message") or ""))

    verified_url = (res.get("url") if isinstance(res, dict) else None) or orig_url
    url_preserved = res.get("url_preserved", True) if isinstance(res, dict) else True
    if url_preserved:
        return format_status_html("ok", "Đã ghi đè · URL giữ nguyên 100%", verified_url)
    return format_status_html("warn", "Đã ghi đè nhưng URL thay đổi", verified_url)


def on_restore_history_wp_image(
    choice_str: str | None,
    active_wp_item: RemoteMediaItem | dict[str, Any] | None,
) -> str:
    """Khôi phục ảnh gốc WordPress từ bản sao lưu."""
    post_id = extract_id_from_choice(choice_str)
    d = post_service.get_post(post_id) if post_id else None
    if not d or not d.site_name:
        return format_status_html("warn", "Chưa chọn bài viết")
    if not active_wp_item:
        return format_status_html("warn", "Chưa chọn ảnh WordPress")

    media_id = active_wp_item.id if isinstance(active_wp_item, RemoteMediaItem) else int(active_wp_item["id"])
    try:
        res = media_studio.restore_wp_media_backup(d.site_name, media_id)
    except ServiceError as e:
        return format_status_html("err", "Khôi phục thất bại", e.message)
    except Exception as e:
        logger.exception("Lỗi khôi phục ảnh gốc WordPress từ tab Bài viết")
        return format_status_html("err", "Khôi phục thất bại", str(e))

    if isinstance(res, dict) and res.get("success") is False:
        return format_status_html("err", "Khôi phục thất bại", str(res.get("error") or res.get("message") or ""))

    msg = (res.get("message") if isinstance(res, dict) else None) or f"Media #{media_id}"
    return format_status_html("ok", "Đã khôi phục ảnh gốc", str(msg))


def on_save_history_edits(
    choice_str: str,
    title: str,
    short_desc: str,
    reg_price: str,
    sale_price: str,
    raw_html: str,
    new_images_input=None,
    site_filter: str = ALL,
    status_filter: str = ALL,
    gallery_images=_UNSET,
    slug: str | None = None,
    sku: str | None = None,
    stock_status: str | None = None,
) -> tuple:
    """Lưu thay đổi nội dung và ảnh của bài viết vào CSDL (giữ nguyên hợp đồng 7 phần tử)."""
    post_id = extract_id_from_choice(choice_str)
    if not post_id:
        return (
            "Lỗi: Vui lòng chọn một bài viết để lưu.",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    try:
        d = _call_save_post(
            post_id,
            title,
            short_desc,
            reg_price,
            sale_price,
            raw_html,
            _final_images(gallery_images, new_images_input),
            slug=slug,
            sku=sku,
            stock_status=stock_status,
        )
    except ServiceError as e:
        return f"Lỗi: {e.message}", gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update()
    except Exception as e:
        logger.exception("Lỗi khi lưu bài viết đã chọn")
        return f"Lỗi khi lưu: {str(e)}", gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update()

    existing = d.existing_image_paths
    history_df, choices = fetch_history_view(site_filter, status_filter)
    current_choice = next((c for c in choices if c.startswith(f"#{d.id} - ")), choice_str)
    info_md = _info_md(d, "Ngày cập nhật", now_vn().strftime("%Y-%m-%d %H:%M"), len(existing))

    gr.Info(f"Đã lưu bài #{d.id}.")
    return (
        f"**Đã lưu bài #{d.id} ({d.product_name})** · {len(existing)} ảnh.",
        make_preview_html(d.raw_html, existing),
        existing if existing else None,
        history_df,
        gr.update(choices=choices, value=current_choice),
        info_md,
        None,
    )


def on_push_history_post(
    choice_str: str,
    force: bool = False,
    site_filter: str = ALL,
    status_filter: str = ALL,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = 0,
    sort_by: str = "Mới nhất",
    missing_images: bool = False,
    missing_category: bool = False,
    date_from: str = "",
    date_to: str = "",
) -> tuple:
    """Đẩy bài viết từ kho lên WordPress (hỗ trợ phát hiện xung đột và ghi đè force=True)."""
    post_id = extract_id_from_choice(choice_str)
    if not post_id:
        return (
            "Lỗi: Vui lòng chọn một bài viết để đẩy lên WordPress.",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    try:
        res = sync_service.push_to_wordpress(post_id, force=bool(force))
    except ServiceError as e:
        return (
            f"Lỗi: {e.message}",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )
    except Exception as e:
        logger.exception("Lỗi đẩy bài #%s lên WordPress", post_id)
        return (
            f"Lỗi: Đẩy lên WordPress thất bại: {e}",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    df, choices, count_html = fetch_history_filtered(
        site_filter=site_filter,
        status_filter=status_filter,
        search=search,
        sync_filter=sync_filter,
        cat_filter=cat_filter,
        sort_by=sort_by,
        missing_images=missing_images,
        missing_category=missing_category,
        date_from=date_from,
        date_to=date_to,
    )
    current_choice = next((c for c in choices if c.startswith(f"#{post_id} - ")), choice_str)
    d = post_service.get_post(post_id)

    if getattr(res, "conflict", False) or getattr(res, "sync_state", "") == "conflict":
        msg = res.message or "Bài trên WordPress vừa được sửa bởi người khác. Chọn Ghi đè lên WP hoặc Lấy bản từ WP."
        c_html = (
            '<div class="wpa-conflict-banner wpa-studio-bar">'
            f'{status_badge("err", "Xung đột đồng bộ")}'
            f'<span class="wpa-studio-detail">{html.escape(msg)}</span>'
            "</div>"
        )
        info_md = (
            _info_md(d, "Ngày cập nhật", now_vn().strftime("%Y-%m-%d %H:%M"), len(d.existing_image_paths))
            if d
            else gr.update()
        )
        gr.Warning(msg)
        return (
            f"**Xung đột đồng bộ:** {msg}",
            df,
            gr.update(choices=choices, value=current_choice),
            count_html,
            info_md,
            gr.update(value=c_html, visible=True),
            gr.update(visible=True),
        )

    wp_id = getattr(res, "wp_post_id", "") or ""
    wp_url = getattr(res, "wp_post_url", "") or ""
    ok_msg = res.message or f"Đã đẩy bài #{post_id} lên WordPress"
    if wp_id:
        ok_msg = f"**{ok_msg}** · WP #{wp_id}"
    if wp_url:
        ok_msg += f" · [Xem trên web]({wp_url})"

    info_md = (
        _info_md(d, "Ngày đồng bộ", now_vn().strftime("%Y-%m-%d %H:%M"), len(d.existing_image_paths))
        if d
        else gr.update()
    )
    gr.Info(f"Đã đồng bộ bài #{post_id} lên WordPress.")
    return (
        ok_msg,
        df,
        gr.update(choices=choices, value=current_choice),
        count_html,
        info_md,
        gr.update(value="", visible=False),
        gr.update(visible=False),
    )


def on_pull_single_history_post(
    choice_str: str,
    site_filter: str = ALL,
    status_filter: str = ALL,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = 0,
    sort_by: str = "Mới nhất",
    missing_images: bool = False,
    missing_category: bool = False,
    date_from: str = "",
    date_to: str = "",
) -> tuple:
    """Lấy bản mới nhất từ WordPress cho 1 bài viết (giải quyết xung đột)."""
    post_id = extract_id_from_choice(choice_str)
    if not post_id:
        return (
            "Lỗi: Vui lòng chọn một bài viết để lấy bản từ WordPress.",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    try:
        msg = sync_service.pull_single_post(post_id)
    except ServiceError as e:
        return f"Lỗi: {e.message}", gr.update(), gr.update(), gr.update(), gr.update(), gr.update()
    except Exception as e:
        logger.exception("Lỗi kéo bản mới nhất từ WP cho bài #%s", post_id)
        return f"Lỗi: {e}", gr.update(), gr.update(), gr.update(), gr.update(), gr.update()

    df, choices, count_html = fetch_history_filtered(
        site_filter=site_filter,
        status_filter=status_filter,
        search=search,
        sync_filter=sync_filter,
        cat_filter=cat_filter,
        sort_by=sort_by,
        missing_images=missing_images,
        missing_category=missing_category,
        date_from=date_from,
        date_to=date_to,
    )
    current_choice = next((c for c in choices if c.startswith(f"#{post_id} - ")), choice_str)
    gr.Info(f"Đã lấy bản từ WordPress cho bài #{post_id}.")
    return (
        str(msg or f"Đã lấy bản từ WordPress cho bài #{post_id}."),
        df,
        gr.update(choices=choices, value=current_choice),
        count_html,
        gr.update(value="", visible=False),
        gr.update(visible=False),
    )


def on_bulk_quick_update(
    picked,
    new_status: str | None,
    price_delta_pct: float | int | None,
    push_to_wp: bool,
    site_filter: str = ALL,
    status_filter: str = ALL,
    search: str = "",
    sync_filter: str = ALL,
    cat_filter: Any = 0,
    sort_by: str = "Mới nhất",
    missing_images: bool = False,
    missing_category: bool = False,
    date_from: str = "",
    date_to: str = "",
) -> tuple:
    """Cập nhật hàng loạt trạng thái / điều chỉnh giá (%) / đẩy lên WordPress."""
    ids = batch_ui.ids_from(picked)
    if not ids:
        return "Lỗi: Chưa chọn bài viết nào.", gr.update(), gr.update(), gr.update(), gr.update()

    status_arg = (new_status or "").strip() or None
    pct_val: float | None = None
    try:
        if price_delta_pct not in (None, "") and float(price_delta_pct) != 0.0:
            pct_val = float(price_delta_pct)
    except (TypeError, ValueError):
        pct_val = None

    if status_arg is None and pct_val is None and not push_to_wp:
        return (
            "Lỗi: Chọn ít nhất 1 thay đổi (trạng thái, % giá hoặc Đẩy lên WP).",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    try:
        results = sync_service.bulk_update_posts(
            ids,
            new_status=status_arg,
            price_delta_pct=pct_val,
            push_to_wp=bool(push_to_wp),
        )
    except ServiceError as e:
        return f"Lỗi: {e.message}", gr.update(), gr.update(), gr.update(), gr.update()
    except Exception as e:
        logger.exception("Lỗi cập nhật hàng loạt")
        return f"Lỗi: {e}", gr.update(), gr.update(), gr.update(), gr.update()

    ok_cnt = sum(1 for r in (results or []) if r.get("success"))
    lines = [
        f"- {'[OK]' if r.get('success') else '[Lỗi]'} #{r.get('post_id')}: {r.get('message', '')}"
        for r in (results or [])
    ]
    msg = f"**Đã xử lý {ok_cnt}/{len(ids)} bài.**" + ("\n\n" + "\n".join(lines) if lines else "")

    df, choices, count_html = fetch_history_filtered(
        site_filter=site_filter,
        status_filter=status_filter,
        search=search,
        sync_filter=sync_filter,
        cat_filter=cat_filter,
        sort_by=sort_by,
        missing_images=missing_images,
        missing_category=missing_category,
        date_from=date_from,
        date_to=date_to,
    )
    multi_upd = gr.update(choices=[c for c in choices if c.startswith("#")], value=[])
    return msg, df, gr.update(choices=choices, value=choices[0] if choices else None), count_html, multi_upd


def on_publish_history_post(
    choice_str: str,
    title: str,
    short_desc: str,
    reg_price: str,
    sale_price: str,
    raw_html: str,
    post_type: str,
    post_status: str,
    new_images_input=None,
    site_filter: str = ALL,
    status_filter: str = ALL,
    gallery_images=_UNSET,
    optimize_images: bool = True,
    apply_watermark: bool = True,
    remove_bg: bool = False,
) -> tuple:
    """Đăng mới bài viết từ kho lên WordPress."""
    return _publish_history(
        False,
        choice_str,
        title,
        short_desc,
        reg_price,
        sale_price,
        raw_html,
        post_type,
        post_status,
        new_images_input,
        site_filter,
        status_filter,
        gallery_images,
        optimize_images,
        apply_watermark,
        remove_bg,
    )


def on_update_history_post(
    choice_str: str,
    title: str,
    short_desc: str,
    reg_price: str,
    sale_price: str,
    raw_html: str,
    post_type: str,
    post_status: str,
    new_images_input=None,
    site_filter: str = ALL,
    status_filter: str = ALL,
    gallery_images=_UNSET,
    optimize_images: bool = True,
    apply_watermark: bool = True,
    remove_bg: bool = False,
) -> tuple:
    """Cập nhật (ghi đè) bài WordPress đã liên kết."""
    return _publish_history(
        True,
        choice_str,
        title,
        short_desc,
        reg_price,
        sale_price,
        raw_html,
        post_type,
        post_status,
        new_images_input,
        site_filter,
        status_filter,
        gallery_images,
        optimize_images,
        apply_watermark,
        remove_bg,
    )


def _publish_history(
    update_existing: bool,
    choice_str: str,
    title: str,
    short_desc: str,
    reg_price: str,
    sale_price: str,
    raw_html: str,
    post_type: str,
    post_status: str,
    new_images_input=None,
    site_filter: str = ALL,
    status_filter: str = ALL,
    gallery_images=_UNSET,
    optimize_images: bool = True,
    apply_watermark: bool = True,
    remove_bg: bool = False,
) -> tuple:
    verb = "cập nhật" if update_existing else "đăng"
    post_id = extract_id_from_choice(choice_str)
    if not post_id:
        return (
            f"Lỗi: Vui lòng chọn một bài viết để {verb}.",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    try:
        out = post_service.publish_saved_post(
            post_id,
            title,
            short_desc,
            reg_price,
            sale_price,
            raw_html,
            post_type,
            post_status,
            _final_images(gallery_images, new_images_input),
            update_existing=update_existing,
            optimize_images=optimize_images,
            apply_watermark=apply_watermark,
            remove_bg=remove_bg,
        )
    except PublishError as e:
        logger.error("Đăng bài đã lưu #%s thất bại: %s", post_id, e.message)
        return (
            f"Lỗi: {verb.capitalize()} thất bại: {e.message}",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )
    except ServiceError as e:
        return f"Lỗi: {e.message}", gr.update(), gr.update(), gr.update(), gr.update(), gr.update()
    except Exception as e:
        logger.exception("Lỗi khi đăng bài đã lưu")
        return (
            f"Lỗi: {verb.capitalize()} thất bại: {str(e)}",
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    status_lbl = "Công khai" if out.post_status == "publish" else "Nháp"
    heading = (
        f"### Đã cập nhật bài trên {out.site_name}\n\n"
        if out.updated
        else f"### Đã đăng lên {out.site_name}\n\n"
        if out.post_status == "publish"
        else f"### Đã lưu nháp lên {out.site_name}\n\n"
    )
    result_msg = (
        heading
        + f"- **Trạng thái:** {status_lbl}\n"
        + f"- **Ảnh tải lên WP:** {out.uploaded_count}/{len(out.image_paths)} ảnh\n"
        + f"- **Xem:** [{out.post_url}]({out.post_url})\n"
        + f"- **Sửa WP:** [Mở trình sửa]({out.edit_url})\n"
    )
    if out.image_warning:
        result_msg += f"- Cảnh báo ảnh: {out.image_warning}\n"
    if out.taxonomy_warning:
        result_msg += f"- Cảnh báo tag: {out.taxonomy_warning}\n"
    if out.category_warning:
        result_msg += f"- Cảnh báo danh mục: {out.category_warning}\n"

    if out.image_warning:
        gr.Warning(f"{out.site_name}: {out.image_warning}", duration=15)
    gr.Info(
        f"Đã cập nhật trên {out.site_name}."
        if out.updated
        else f"Đã đăng lên {out.site_name}."
        if out.post_status == "publish"
        else f"Đã lưu nháp lên {out.site_name}."
    )
    history_df, updated_choices = fetch_history_view(site_filter, status_filter)
    current_choice = next((c for c in updated_choices if c.startswith(f"#{out.post_id} - ")), None)

    d = post_service.get_post(out.post_id)
    info_md = "\n".join(
        [
            f"### Bài viết #{d.id}: **{d.product_name}**",
            f"- **Website:** `{d.site_name}` ({d.site_url})",
            f"- **Trạng thái:** `{'Đã đăng công khai' if out.post_status == 'publish' else 'Nháp WP'}`",
            f"- **Ảnh đính kèm:** {len(out.image_paths)} ảnh",
            f"- **Ngày đăng ({TZ_LABEL}):** {fmt_vn(d.published_at, '%Y-%m-%d %H:%M', '')}",
            f"- **Link WP:** [Xem trên web]({out.post_url})",
        ]
    )
    return (
        result_msg,
        history_df,
        gr.update(choices=updated_choices, value=current_choice),
        out.image_paths if out.image_paths else None,
        info_md,
        None,
    )


def on_delete_history_post(choice_str: str, site_filter: str = ALL, status_filter: str = ALL) -> tuple:
    """Xóa bài viết khỏi CSDL và làm mới danh sách."""
    post_id = extract_id_from_choice(choice_str)
    if not post_id:
        return "Lỗi: Vui lòng chọn bài viết cần xóa.", gr.update(), gr.update(), None, "*(Chưa chọn bài viết)*"

    try:
        post_service.delete_post(post_id)
        gr.Info(f"Đã xóa bài viết #{post_id}.")
        msg = f"Đã xóa bài viết #{post_id}."
    except ServiceError as e:
        msg = f"Lỗi: {e.message}"

    history_df, updated_choices = fetch_history_view(site_filter, status_filter)
    return (
        msg,
        history_df,
        gr.update(choices=updated_choices, value=updated_choices[0] if updated_choices else None),
        None,
        "*(Đã xóa bài viết)*",
    )


def build_tab_history(db_session=None) -> dict:
    """Xây dựng giao diện hub Bài viết hợp nhất (đồng bộ WP 2 chiều + bộ lọc nhanh + sửa bài & ảnh)."""
    filter_choices = [ALL] + site_service.list_site_names()
    init_cat_choices = _load_category_filter_choices(ALL)
    init_rows = _list_rows(ALL, ALL) or []
    init_df = _rows_to_df(init_rows)
    initial_choices = _rows_to_choices(init_rows)
    init_total = max(len(init_rows), _count_total(ALL))

    first_choice = initial_choices[0] if (initial_choices and not initial_choices[0].startswith("(")) else None
    (
        init_title,
        init_short_desc,
        init_reg_price,
        init_sale_price,
        init_post_type,
        init_post_status,
        init_preview_html,
        init_raw_html,
        init_info_md,
        init_images,
        _,
    ) = (
        on_select_history_post(first_choice)
        if first_choice
        else ("", "", "", "", "Sản phẩm WooCommerce", "draft", "", "", "*(Chưa có bài viết nào trong kho)*", None, None)
    )

    init_sku = ""
    init_stock = ""
    init_slug = ""
    init_builder_vis, init_builder_html = False, ""
    init_conflict_vis, init_conflict_html = False, ""
    init_remote_imgs: list[dict[str, Any]] = []
    d0 = None
    if first_choice:
        pid0 = extract_id_from_choice(first_choice)
        d0 = post_service.get_post(pid0) if pid0 else None
        if d0:
            init_sku = str(getattr(d0, "sku", "") or "")
            raw_s0 = str(getattr(d0, "stock_status", "") or "")
            init_stock = raw_s0 if raw_s0 in _STOCK_VALUES else ""
            init_slug = str(getattr(d0, "slug", "") or "")
            init_builder_vis, init_builder_html = _format_builder_banner(d0)
            init_conflict_vis, init_conflict_html = _format_conflict_banner(d0)
            init_remote_imgs = [
                img for img in (getattr(d0, "remote_images", None) or []) if isinstance(img, dict) and img.get("url")
            ]

    init_remote_choices = [_format_remote_image_choice(i, img) for i, img in enumerate(init_remote_imgs)]
    init_remote_first = init_remote_choices[0] if init_remote_choices else None
    init_remote_url_html = _format_remote_image_url_html(init_remote_imgs[0]) if init_remote_imgs else ""
    init_is_linked = bool(getattr(d0, "wp_post_id", "") or "") if d0 else False

    # ── Row 1: Core Filter (4 primary controls) + Count Pill ─────────────────
    with gr.Row(equal_height=False, elem_classes=["wpa-filter-bar"]):
        search_input = gr.Textbox(
            label="Tìm bài viết",
            placeholder="Tên, ID, SKU...",
            lines=1,
            scale=3,
            min_width=170,
        )
        site_filter = gr.Dropdown(
            label="Website",
            choices=filter_choices,
            value=ALL,
            scale=2,
            min_width=130,
        )
        status_filter = gr.Dropdown(
            label="Trạng thái",
            choices=_STATUS_FILTER_CHOICES,
            value=ALL,
            scale=2,
            min_width=120,
        )
        pull_wp_btn = gr.Button(
            "Đồng bộ từ WP",
            variant="secondary",
            icon=icon_path("refresh"),
            scale=0,
            min_width=145,
        )
        refresh_btn = gr.Button(
            "Làm mới",
            variant="secondary",
            size="sm",
            icon=icon_path("refresh"),
            scale=0,
            min_width=90,
        )
        with gr.Column(scale=0, min_width=155):
            filter_count_html = gr.HTML(
                value=format_filter_count_html(len(init_rows), init_total),
            )

    # ── Collapsible Row 2: Advanced Filters & Date Range ─────────────────────
    with gr.Accordion("Bộ lọc nâng cao (Đồng bộ, Danh mục, Ngày tạo)", open=False):
        with gr.Row(equal_height=False, elem_classes=["wpa-adv-filter-row"]):
            sync_filter = gr.Dropdown(
                label="Đồng bộ",
                choices=_SYNC_FILTER_CHOICES,
                value=ALL,
                scale=2,
                min_width=120,
            )
            cat_filter = gr.Dropdown(
                label="Danh mục",
                choices=init_cat_choices,
                value=0,
                scale=2,
                min_width=130,
            )
            sort_by = gr.Dropdown(
                label="Sắp xếp",
                choices=_SORT_CHOICES,
                value="Mới nhất",
                scale=1,
                min_width=110,
            )
            date_preset = gr.Dropdown(
                label="Ngày tạo",
                choices=_DATE_PRESET_CHOICES,
                value=DATE_ALL,
                scale=1,
                min_width=110,
            )
            date_from = gr.Textbox(
                label="Từ ngày",
                placeholder="DD/MM/YYYY",
                value="",
                lines=1,
                scale=1,
                min_width=105,
            )
            date_to = gr.Textbox(
                label="Đến ngày",
                placeholder="DD/MM/YYYY",
                value="",
                lines=1,
                scale=1,
                min_width=105,
            )
        with gr.Row(equal_height=False, elem_classes=["wpa-adv-filter-row", "wpa-toolbar-row"]):
            missing_img_chk = gr.Checkbox(label="Thiếu ảnh", value=False, scale=0, min_width=105)
            missing_cat_chk = gr.Checkbox(label="Chưa có danh mục", value=False, scale=0, min_width=175)
            reset_filter_btn = gr.Button("Xóa lọc", variant="secondary", size="sm", icon=icon_path("x"), scale=0, min_width=90)

    pull_status_banner = gr.HTML(value="", visible=False, elem_classes=["wpa-sync-banner"])

    # ── Collapsible Multi-Select & Bulk Bar ──────────────────────────────────
    with gr.Accordion("Thao tác hàng loạt", open=False) as multi_box:
        multi_pick = gr.CheckboxGroup(label="Chọn bài", choices=[], value=[])
        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
            multi_all_btn = gr.Button("Chọn tất cả", size="sm", scale=0)
            multi_none_btn = gr.Button("Bỏ chọn", size="sm", scale=0)

        with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bulk"]):
            bulk_status_dd = gr.Dropdown(
                label="Đổi trạng thái",
                choices=[("Không đổi", ""), ("Đã đăng", "publish"), ("Nháp WP", "draft")],
                value="",
                scale=2,
            )
            bulk_price_pct = gr.Number(label="Điều chỉnh giá (%)", value=0, precision=1, scale=1)
            bulk_push_chk = gr.Checkbox(label="Đẩy lên WP", value=False, scale=0, min_width=115)
            bulk_apply_btn = gr.Button(
                "Cập nhật hàng loạt",
                variant="primary",
                size="sm",
                icon=icon_path("check"),
                scale=0,
            )
        bulk_quick_result = gr.Markdown("")

        multi = batch_ui.build_batch_controls()

    # ── Master Posts Table ───────────────────────────────────────────────────
    history_table = gr.Dataframe(
        value=init_df,
        headers=_TABLE_COLUMNS,
        interactive=False,
        wrap=True,
        max_height=220,
    )

    with gr.Row(equal_height=False):
        post_selector = gr.Dropdown(
            label="Bài viết đang mở (hoặc bấm trực tiếp vào dòng trong bảng)",
            choices=initial_choices,
            value=first_choice if first_choice else (initial_choices[0] if initial_choices else None),
            interactive=True,
        )

    # ── Contextual Banners (hidden when empty) ───────────────────────────────
    builder_banner = gr.HTML(value=init_builder_html, visible=init_builder_vis)
    conflict_banner = gr.HTML(value=init_conflict_html, visible=init_conflict_vis)
    with gr.Row(visible=init_conflict_vis, equal_height=False, elem_classes=["wpa-conflict-banner"]) as conflict_row:
        force_push_btn = gr.Button("Ghi đè lên WP", variant="stop", size="sm", icon=icon_path("upload"), scale=0)
        pull_one_btn = gr.Button("Lấy bản từ WP", variant="secondary", size="sm", icon=icon_path("download"), scale=0)

    # ── Full-Width Sub-Tabs Post Detail Editor ───────────────────────────────
    remote_images_state = gr.State(init_remote_imgs)

    with gr.Tabs():
        with gr.TabItem("Nội dung & Xem trước"):
            with gr.Row(equal_height=False):
                with gr.Column(scale=5, min_width=360):
                    post_info_box = gr.Markdown(init_info_md)
                    title_input = gr.Textbox(label="Tiêu đề", value=init_title, lines=1, interactive=True)

                    with gr.Row(equal_height=False):
                        reg_price_input = gr.Textbox(label="Giá gốc", value=init_reg_price, lines=1, interactive=True)
                        sale_price_input = gr.Textbox(
                            label="Giá khuyến mại", value=init_sale_price, lines=1, interactive=True
                        )

                    with gr.Row(equal_height=False):
                        sku_input = gr.Textbox(label="SKU", value=init_sku, lines=1, interactive=True, scale=1)
                        stock_status_dd = gr.Dropdown(
                            label="Kho hàng",
                            choices=_STOCK_CHOICES,
                            value=init_stock,
                            interactive=True,
                            scale=1,
                        )
                        slug_input = gr.Textbox(label="Slug", value=init_slug, lines=1, interactive=True, scale=2)

                    with gr.Row(equal_height=False):
                        post_type_selector = gr.Radio(
                            choices=["Sản phẩm WooCommerce", "Bài viết Blog"], value=init_post_type, visible=False
                        )
                        post_status_selector = gr.Radio(
                            label="Trạng thái đăng",
                            choices=[("Nháp WP", "draft"), ("Công khai", "publish")],
                            value=init_post_status,
                        )

                    with gr.Accordion("Mô tả ngắn (HTML)", open=False):
                        short_desc_input = gr.Code(
                            label="HTML", value=init_short_desc, language="html", lines=4, interactive=True
                        )

                    tax = tr.build_taxonomy_widgets(section_header("Danh mục & tag", icon="sliders"))

                with gr.Column(scale=7, min_width=460):
                    with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                        toggle_history_edit_btn = gr.Button(
                            "Xem / sửa HTML", size="sm", icon=icon_path("code"), scale=0
                        )
                    history_edit_mode = gr.State(False)

                    preview_output = gr.HTML(label="Xem trước", value=init_preview_html, visible=True, max_height=560)
                    html_editor = gr.Code(
                        label="Mã HTML", value=init_raw_html, language="html", visible=False, interactive=True
                    )

        with gr.TabItem("Ảnh & Chỉnh nhanh"):
            with gr.Row(equal_height=False):
                with gr.Column(scale=4, min_width=300):
                    gr.HTML(
                        section_header(
                            "Danh sách ảnh bài viết",
                            icon="image",
                            subtitle="Bấm ảnh để mở ngay trong Chỉnh ảnh nhanh",
                        )
                    )
                    history_vlist_html = gr.HTML(value=render_history_vlist(init_images or [], selected_index=0))
                    history_vlist_click = gr.Textbox(
                        value="",
                        show_label=False,
                        container=False,
                        interactive=True,
                        visible=True,
                        elem_id=HISTORY_VLIST_TARGET_ID,
                        elem_classes=["wpa-vlist-bridge"],
                    )
                    # Giữ images_gallery ẩn để tương thích 100% với main_ui.py & tests/test_service_posts.py
                    images_gallery = gr.Gallery(
                        label="Ảnh bài viết",
                        value=init_images,
                        columns=4,
                        rows=1,
                        height=120,
                        object_fit="contain",
                        allow_preview=False,
                        interactive=True,
                        visible=False,
                    )
                    images_upload = gr.File(
                        label="Thêm ảnh",
                        file_count="multiple",
                        file_types=["image"],
                        height=84,
                        interactive=True,
                        elem_classes=["wpa-upload-paired"],
                    )
                    with gr.Row(equal_height=False):
                        opt_img_chk = gr.Checkbox(label="Nén WebP", value=True, scale=0, min_width=95)
                        watermark_chk = gr.Checkbox(label="Watermark", value=True, scale=0, min_width=105)
                        remove_bg_chk = gr.Checkbox(label="Tách nền", value=False, scale=0, min_width=95)

                    with gr.Group(visible=bool(init_remote_imgs), elem_classes=["wpa-wp-img-card"]) as remote_img_box:
                        remote_img_picker = gr.Dropdown(
                            label="Ảnh trên WordPress (ghi đè giữ nguyên URL)",
                            choices=init_remote_choices,
                            value=init_remote_first,
                            interactive=True,
                        )
                        remote_img_url_html = gr.HTML(value=init_remote_url_html)
                        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                            load_remote_img_btn = gr.Button(
                                "Nạp ảnh WP", size="sm", icon=icon_path("download"), scale=0
                            )
                            replace_wp_img_btn = gr.Button(
                                "Ghi đè giữ URL",
                                variant="primary",
                                size="sm",
                                icon=icon_path("upload"),
                                scale=0,
                            )
                            with gr.Row(visible=False, elem_classes=["wpa-confirm-inline"]) as confirm_wp_img_row:
                                confirm_wp_img_label = gr.HTML('<span class="wpa-confirm-label">Ghi đè ảnh WP?</span>')
                                confirm_wp_img_yes = gr.Button(
                                    "Xác nhận ghi đè",
                                    variant="stop",
                                    size="sm",
                                    icon=icon_path("check"),
                                    scale=0,
                                )
                                confirm_wp_img_no = gr.Button(
                                    "Hủy",
                                    variant="secondary",
                                    size="sm",
                                    icon=icon_path("x"),
                                    scale=0,
                                    elem_classes=["wpa-confirm-cancel"],
                                )
                            restore_wp_img_btn = gr.Button(
                                "Khôi phục gốc",
                                variant="secondary",
                                size="sm",
                                icon=icon_path("undo"),
                                scale=0,
                            )
                        remote_img_status = gr.HTML(value="", elem_classes=["wpa-live-status"])

                with gr.Column(scale=8, min_width=520):
                    with gr.Accordion("Chỉnh ảnh nhanh", open=True) as mini_editor_acc:
                        mini_editor = build_mini_editor(
                            mode="history",
                            show_picker=True,
                            hide_picker=True,
                            slider_height=340,
                            initial_paths=init_images or [],
                            layout="horizontal",
                        )

        with gr.TabItem("Đồng bộ WP"):
            sync_comps = build_history_sync(
                post_selector, site_filter, status_filter, history_table, fetch_history_data
            )

    # ── Sticky Bottom Action Bar (1 context-aware primary WP button + 2-step delete) ──
    action_result_box = gr.Markdown("", elem_classes=["wpa-live-status"])
    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        save_edits_btn = gr.Button(
            "Lưu",
            variant="secondary",
            icon=icon_path("save"),
            scale=0,
            elem_classes=["wpa-shortcut-submit"],
        )
        push_wp_btn = gr.Button(
            "Cập nhật lên WP",
            variant="primary",
            icon=icon_path("upload"),
            scale=0,
            visible=init_is_linked,
        )
        publish_single_btn = gr.Button(
            "Đăng lên WP",
            variant="primary",
            icon=icon_path("send"),
            scale=0,
            visible=not init_is_linked,
        )
        update_single_btn = gr.Button(
            "Cập nhật WP",
            variant="secondary",
            icon=icon_path("refresh"),
            scale=0,
            visible=False,
        )
        delete_btn = gr.Button("Xóa", variant="stop", icon=icon_path("trash"), scale=0)
        with gr.Row(visible=False, elem_classes=["wpa-confirm-inline"]) as confirm_delete_row:
            confirm_delete_label = gr.HTML('<span class="wpa-confirm-label">Xóa bài viết này?</span>')
            confirm_delete_yes_btn = gr.Button(
                "Xác nhận xóa",
                variant="stop",
                size="sm",
                icon=icon_path("check"),
                scale=0,
            )
            confirm_delete_no_btn = gr.Button(
                "Hủy",
                variant="secondary",
                size="sm",
                icon=icon_path("x"),
                scale=0,
                elem_classes=["wpa-confirm-cancel"],
            )

    # ── Event Wiring ─────────────────────────────────────────────────────────
    filter_inputs = [
        site_filter,
        status_filter,
        search_input,
        sync_filter,
        cat_filter,
        sort_by,
        missing_img_chk,
        missing_cat_chk,
        date_from,
        date_to,
    ]
    filter_outputs = [history_table, post_selector, filter_count_html]

    detail_outputs = [
        title_input,
        short_desc_input,
        reg_price_input,
        sale_price_input,
        post_type_selector,
        post_status_selector,
        preview_output,
        html_editor,
        post_info_box,
        images_gallery,
        images_upload,
    ]
    extra_detail_outputs = [
        sku_input,
        stock_status_dd,
        slug_input,
        builder_banner,
        conflict_banner,
        conflict_row,
        remote_images_state,
        remote_img_box,
        remote_img_picker,
        remote_img_url_html,
        remote_img_status,
    ]

    def _sync_post_action_buttons(choice: str | None):
        pid = extract_id_from_choice(choice)
        is_linked = False
        if pid:
            try:
                post_obj = post_service.get_post(pid)
                is_linked = bool(getattr(post_obj, "wp_post_id", "") or "") if post_obj else False
            except Exception:
                is_linked = False
        return (
            gr.update(visible=is_linked),
            gr.update(visible=not is_linked),
            gr.update(visible=True),
            gr.update(visible=False),
        )

    def _wire_select_detail(ev):
        return ev.then(
            fn=on_select_history_post,
            inputs=[post_selector],
            outputs=detail_outputs,
        ).then(
            fn=on_select_history_post_extra,
            inputs=[post_selector],
            outputs=extra_detail_outputs,
        ).then(
            fn=_sync_post_action_buttons,
            inputs=[post_selector],
            outputs=[push_wp_btn, publish_single_btn, delete_btn, confirm_delete_row],
        )

    def _multi_choices(site_f, status_f, search_q, sync_f, cat_f, sort_f, miss_i, miss_c, d_from="", d_to=""):
        _, choices, _ = fetch_history_filtered(
            site_filter=site_f,
            status_filter=status_f,
            search=search_q,
            sync_filter=sync_f,
            cat_filter=cat_f,
            sort_by=sort_f,
            missing_images=miss_i,
            missing_category=miss_c,
            date_from=d_from,
            date_to=d_to,
        )
        return gr.update(choices=[c for c in choices if c.startswith("#")], value=[])

    def _multi_select_all(site_f, status_f, search_q, sync_f, cat_f, sort_f, miss_i, miss_c, d_from="", d_to=""):
        _, choices, _ = fetch_history_filtered(
            site_filter=site_f,
            status_filter=status_f,
            search=search_q,
            sync_filter=sync_f,
            cat_filter=cat_f,
            sort_by=sort_f,
            missing_images=miss_i,
            missing_category=miss_c,
            date_from=d_from,
            date_to=d_to,
        )
        return gr.update(value=[c for c in choices if c.startswith("#")])

    _multi_args = dict(fn=_multi_choices, inputs=filter_inputs, outputs=[multi_pick])
    multi_box.expand(**_multi_args)
    multi_all_btn.click(fn=_multi_select_all, inputs=filter_inputs, outputs=[multi_pick])
    multi_none_btn.click(fn=lambda: gr.update(value=[]), outputs=[multi_pick])

    def _after_batch(site_f, status_f, search_q, sync_f, cat_f, sort_f, miss_i, miss_c, d_from="", d_to=""):
        df, choices, count_html = fetch_history_filtered(
            site_filter=site_f,
            status_filter=status_f,
            search=search_q,
            sync_filter=sync_f,
            cat_filter=cat_f,
            sort_by=sort_f,
            missing_images=miss_i,
            missing_category=miss_c,
            date_from=d_from,
            date_to=d_to,
        )
        multi_update = gr.update(choices=[c for c in choices if c.startswith("#")], value=[])
        return df, gr.update(choices=choices, value=choices[0] if choices else None), multi_update, count_html

    batch_ui.wire_batch(
        multi,
        multi_pick,
        then_fn=_after_batch,
        then_inputs=filter_inputs,
        then_outputs=[history_table, post_selector, multi_pick, filter_count_html],
    )

    bulk_apply_btn.click(
        fn=on_bulk_quick_update,
        inputs=[multi_pick, bulk_status_dd, bulk_price_pct, bulk_push_chk, *filter_inputs],
        outputs=[bulk_quick_result, history_table, post_selector, filter_count_html, multi_pick],
        show_progress=True,
    )

    # Wire every rich filter control instantaneously
    for ctrl in (
        status_filter,
        sync_filter,
        cat_filter,
        sort_by,
        missing_img_chk,
        missing_cat_chk,
    ):
        _wire_select_detail(ctrl.change(fn=on_filter_posts, inputs=filter_inputs, outputs=filter_outputs))
        ctrl.change(**_multi_args)

    _wire_select_detail(search_input.submit(fn=on_filter_posts, inputs=filter_inputs, outputs=filter_outputs))
    _wire_select_detail(search_input.change(fn=on_filter_posts, inputs=filter_inputs, outputs=filter_outputs))

    _wire_select_detail(
        date_preset.input(
            fn=on_date_preset_change,
            inputs=[date_preset, *filter_inputs],
            outputs=[date_from, date_to, *filter_outputs],
        ).then(**_multi_args)
    )

    def _on_manual_date_filter(*f_args):
        df, sel_upd, count_html = on_filter_posts(*f_args)
        d_from = (f_args[-2] or "").strip() if len(f_args) >= 2 else ""
        d_to = (f_args[-1] or "").strip() if len(f_args) >= 2 else ""
        preset_val = "Tùy chọn" if (d_from or d_to) else DATE_ALL
        return preset_val, df, sel_upd, count_html

    for date_ctrl in (date_from, date_to):
        _wire_select_detail(
            date_ctrl.submit(
                fn=_on_manual_date_filter,
                inputs=filter_inputs,
                outputs=[date_preset, *filter_outputs],
            ).then(**_multi_args)
        )
        _wire_select_detail(
            date_ctrl.blur(
                fn=_on_manual_date_filter,
                inputs=filter_inputs,
                outputs=[date_preset, *filter_outputs],
            ).then(**_multi_args)
        )

    def _on_site_filter_change(site_f, status_f, search_q, sync_f, _cat_f, sort_f, miss_i, miss_c, d_from="", d_to=""):
        cat_choices = _load_category_filter_choices(site_f)
        df, choices, count_html = fetch_history_filtered(
            site_filter=site_f,
            status_filter=status_f,
            search=search_q,
            sync_filter=sync_f,
            cat_filter=0,
            sort_by=sort_f,
            missing_images=miss_i,
            missing_category=miss_c,
            date_from=d_from,
            date_to=d_to,
        )
        return (
            df,
            gr.update(choices=choices, value=choices[0] if choices else None),
            count_html,
            gr.update(choices=cat_choices, value=0),
        )

    _wire_select_detail(
        site_filter.change(
            fn=_on_site_filter_change,
            inputs=filter_inputs,
            outputs=[history_table, post_selector, filter_count_html, cat_filter],
        )
    )
    site_filter.change(**_multi_args)

    _wire_select_detail(refresh_btn.click(fn=on_filter_posts, inputs=filter_inputs, outputs=filter_outputs))
    refresh_btn.click(**_multi_args)

    _wire_select_detail(
        reset_filter_btn.click(
            fn=on_reset_filters,
            inputs=[],
            outputs=[
                search_input,
                site_filter,
                status_filter,
                sync_filter,
                cat_filter,
                sort_by,
                missing_img_chk,
                missing_cat_chk,
                date_preset,
                date_from,
                date_to,
                history_table,
                post_selector,
                filter_count_html,
            ],
        )
    )

    _wire_select_detail(
        pull_wp_btn.click(
            fn=lambda: gr.update(value=format_status_html("info", "Đang kéo dữ liệu từ WordPress..."), visible=True),
            outputs=[pull_status_banner],
            queue=False,
        ).then(
            fn=on_pull_from_wordpress,
            inputs=filter_inputs,
            outputs=[pull_status_banner, history_table, post_selector, filter_count_html, cat_filter],
            show_progress=True,
        )
    )

    def _on_table_row_select(evt: gr.SelectData, *f_args):
        try:
            row = evt.row_value or []
            if row:
                selected_id = int(str(row[0]).lstrip("#"))
                _, choices, _ = fetch_history_filtered(*f_args)
                matched = next((c for c in choices if c.startswith(f"#{selected_id} - ")), None)
                if matched:
                    return gr.update(value=matched)
        except Exception as e:
            logger.warning("Lỗi select table row: %s", e)
        return gr.update()

    _wire_select_detail(
        history_table.select(
            fn=_on_table_row_select,
            inputs=filter_inputs,
            outputs=[post_selector],
        )
    )

    post_selector.change(
        fn=on_select_history_post,
        inputs=[post_selector],
        outputs=detail_outputs,
    ).then(
        fn=on_select_history_post_extra,
        inputs=[post_selector],
        outputs=extra_detail_outputs,
    ).then(
        fn=_sync_post_action_buttons,
        inputs=[post_selector],
        outputs=[push_wp_btn, publish_single_btn, delete_btn, confirm_delete_row],
    )

    tax_outputs = [tax["categories"], tax["tags"], tax["status"]]
    post_selector.change(fn=tr.history_load, inputs=[post_selector, post_type_selector], outputs=tax_outputs)
    post_type_selector.change(fn=tr.history_load, inputs=[post_selector, post_type_selector], outputs=tax_outputs)
    _refresh_table = dict(fn=fetch_history_data, inputs=[site_filter, status_filter], outputs=[history_table])
    tax["categories"].input(
        fn=tr.history_save_categories,
        inputs=[tax["categories"], post_selector, post_type_selector],
        outputs=[tax["status"]],
    ).then(**_refresh_table)
    tax["tags"].blur(fn=tr.history_save_tags, inputs=[tax["tags"], post_selector], outputs=[tax["status"]]).then(
        **_refresh_table
    )
    tax["tags"].submit(fn=tr.history_save_tags, inputs=[tax["tags"], post_selector], outputs=[tax["status"]]).then(
        **_refresh_table
    )
    tax["btn_ai"].click(fn=tr.history_ai_suggest, inputs=[post_selector, post_type_selector], outputs=tax_outputs).then(
        **_refresh_table
    )
    tax["btn_sync"].click(fn=tr.history_sync, inputs=[post_selector, post_type_selector], outputs=tax_outputs)

    def _on_toggle_history_mode(mode_val, html_val):
        new_mode = not bool(mode_val)
        return (
            gr.update(visible=not new_mode),
            gr.update(visible=new_mode, value=html_val),
            new_mode,
        )

    toggle_history_edit_btn.click(
        fn=_on_toggle_history_mode,
        inputs=[history_edit_mode, html_editor],
        outputs=[preview_output, html_editor, history_edit_mode],
    )

    save_edits_btn.click(
        fn=on_save_history_edits,
        inputs=[
            post_selector,
            title_input,
            short_desc_input,
            reg_price_input,
            sale_price_input,
            html_editor,
            images_upload,
            site_filter,
            status_filter,
            images_gallery,
            slug_input,
            sku_input,
            stock_status_dd,
        ],
        outputs=[
            action_result_box,
            preview_output,
            images_gallery,
            history_table,
            post_selector,
            post_info_box,
            images_upload,
        ],
    )

    def _busy_msg(verb):
        return lambda: f"Đang {verb}..."

    push_wp_btn.click(fn=_busy_msg("đẩy lên WordPress"), outputs=[action_result_box], queue=False).then(
        fn=lambda choice, *f_args: on_push_history_post(choice, False, *f_args),
        inputs=[post_selector, *filter_inputs],
        outputs=[
            action_result_box,
            history_table,
            post_selector,
            filter_count_html,
            post_info_box,
            conflict_banner,
            conflict_row,
        ],
        show_progress=True,
    )

    force_push_btn.click(fn=_busy_msg("ghi đè lên WordPress"), outputs=[action_result_box], queue=False).then(
        fn=lambda choice, *f_args: on_push_history_post(choice, True, *f_args),
        inputs=[post_selector, *filter_inputs],
        outputs=[
            action_result_box,
            history_table,
            post_selector,
            filter_count_html,
            post_info_box,
            conflict_banner,
            conflict_row,
        ],
        show_progress=True,
    )

    _wire_select_detail(
        pull_one_btn.click(fn=_busy_msg("lấy bản từ WordPress"), outputs=[action_result_box], queue=False).then(
            fn=on_pull_single_history_post,
            inputs=[post_selector, *filter_inputs],
            outputs=[
                action_result_box,
                history_table,
                post_selector,
                filter_count_html,
                conflict_banner,
                conflict_row,
            ],
            show_progress=True,
        )
    )

    publish_single_btn.click(fn=_busy_msg("đăng bài"), outputs=[action_result_box], queue=False).then(
        fn=on_publish_history_post,
        inputs=[
            post_selector,
            title_input,
            short_desc_input,
            reg_price_input,
            sale_price_input,
            html_editor,
            post_type_selector,
            post_status_selector,
            images_upload,
            site_filter,
            status_filter,
            images_gallery,
            opt_img_chk,
            watermark_chk,
            remove_bg_chk,
        ],
        outputs=[action_result_box, history_table, post_selector, images_gallery, post_info_box, images_upload],
        show_progress=True,
    )

    update_single_btn.click(fn=_busy_msg("cập nhật bài"), outputs=[action_result_box], queue=False).then(
        fn=on_update_history_post,
        inputs=[
            post_selector,
            title_input,
            short_desc_input,
            reg_price_input,
            sale_price_input,
            html_editor,
            post_type_selector,
            post_status_selector,
            images_upload,
            site_filter,
            status_filter,
            images_gallery,
            opt_img_chk,
            watermark_chk,
            remove_bg_chk,
        ],
        outputs=[action_result_box, history_table, post_selector, images_gallery, post_info_box, images_upload],
        show_progress=True,
    )

    def _on_request_delete_post(choice: str | None):
        pid = extract_id_from_choice(choice)
        if not pid:
            return (
                gr.update(visible=True),
                gr.update(visible=False),
                gr.update(),
                "Lỗi: Vui lòng chọn bài viết cần xóa.",
            )
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            f'<span class="wpa-confirm-label">Xóa bài viết #{pid}?</span>',
            f"Bấm 'Xác nhận xóa' để xóa vĩnh viễn bài viết #{pid} khỏi kho.",
        )

    def _on_cancel_delete_post():
        return gr.update(visible=True), gr.update(visible=False), "Đã hủy xóa bài viết."

    delete_btn.click(
        fn=_on_request_delete_post,
        inputs=[post_selector],
        outputs=[delete_btn, confirm_delete_row, confirm_delete_label, action_result_box],
    )
    confirm_delete_no_btn.click(
        fn=_on_cancel_delete_post,
        inputs=[],
        outputs=[delete_btn, confirm_delete_row, action_result_box],
    )
    _wire_select_detail(
        confirm_delete_yes_btn.click(
            fn=on_delete_history_post,
            inputs=[post_selector, site_filter, status_filter],
            outputs=[action_result_box, history_table, post_selector, images_gallery, post_info_box],
        )
    )

    # Wire Mini Image Editor + Vertical Image List + Remote WP Image Replace
    wire_history_mini_editor(mini_editor, post_selector, images_gallery)

    def _sync_vlist_from_gallery(gal, cur_choice):
        paths = extract_gallery_paths(gal)
        idx = parse_indexed_choice(cur_choice, len(paths)) if paths else 0
        return render_history_vlist(paths, selected_index=idx)

    images_gallery.change(
        fn=_sync_vlist_from_gallery,
        inputs=[images_gallery, mini_editor["picker"]],
        outputs=[history_vlist_html],
    )

    if mini_editor.get("picker") is not None:
        def _sync_vlist_from_picker(choice, paths):
            items = [p for p in (paths or []) if p]
            idx = parse_indexed_choice(choice, len(items)) if items else 0
            return render_history_vlist(items, selected_index=idx)

        mini_editor["picker"].input(
            fn=_sync_vlist_from_picker,
            inputs=[mini_editor["picker"], mini_editor["paths_state"]],
            outputs=[history_vlist_html],
        )

    history_vlist_click.change(
        fn=on_history_vlist_click,
        inputs=[history_vlist_click, mini_editor["paths_state"], images_gallery],
        outputs=[
            history_vlist_html,
            mini_editor_acc,
            mini_editor["paths_state"],
            mini_editor["picker"],
            mini_editor["active_original_state"],
            mini_editor["active_edited_state"],
            mini_editor["transform_state"],
            mini_editor["slider"],
            mini_editor["crop_editor"],
            mini_editor["meta_html"],
            mini_editor["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini_editor["active_original_state"]],
        outputs=[mini_editor["source_original_state"]],
    )

    images_gallery.select(
        fn=on_gallery_image_select,
        inputs=[mini_editor["paths_state"], images_gallery],
        outputs=[
            mini_editor_acc,
            mini_editor["paths_state"],
            mini_editor["picker"],
            mini_editor["active_original_state"],
            mini_editor["active_edited_state"],
            mini_editor["transform_state"],
            mini_editor["slider"],
            mini_editor["crop_editor"],
            mini_editor["meta_html"],
            mini_editor["status_html"],
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini_editor["active_original_state"]],
        outputs=[mini_editor["source_original_state"]],
    )

    remote_load_outputs = [
        mini_editor_acc,
        remote_img_url_html,
        mini_editor["active_original_state"],
        mini_editor["active_edited_state"],
        mini_editor["active_wp_item_state"],
        mini_editor["transform_state"],
        mini_editor["slider"],
        mini_editor["crop_editor"],
        mini_editor["meta_html"],
        mini_editor["status_html"],
        remote_img_status,
    ]
    remote_img_picker.input(
        fn=on_load_history_remote_image,
        inputs=[post_selector, remote_img_picker, remote_images_state],
        outputs=remote_load_outputs,
    ).then(
        fn=lambda orig: orig,
        inputs=[mini_editor["active_original_state"]],
        outputs=[mini_editor["source_original_state"]],
    )
    load_remote_img_btn.click(
        fn=on_load_history_remote_image,
        inputs=[post_selector, remote_img_picker, remote_images_state],
        outputs=remote_load_outputs,
    ).then(
        fn=lambda orig: orig,
        inputs=[mini_editor["active_original_state"]],
        outputs=[mini_editor["source_original_state"]],
    )

    def _on_request_wp_img_replace(choice, wp_item, edited):
        if not extract_id_from_choice(choice):
            return gr.update(visible=True), gr.update(visible=False), gr.update(), format_status_html("warn", "Chưa chọn bài viết")
        if not wp_item:
            return gr.update(visible=True), gr.update(visible=False), gr.update(), format_status_html("warn", "Chưa nạp ảnh WordPress")
        if not edited:
            return gr.update(visible=True), gr.update(visible=False), gr.update(), format_status_html("warn", "Bấm Áp dụng chỉnh sửa trước khi ghi đè")
        fname = wp_item.filename if isinstance(wp_item, RemoteMediaItem) else str(wp_item.get("filename") or "ảnh WP")
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            f'<span class="wpa-confirm-label">Ghi đè {html.escape(fname)} trên WP?</span>',
            format_status_html("warn", "Xác nhận ghi đè giữ URL", "Bản gốc được tự động sao lưu trên server WordPress"),
        )

    def _on_cancel_wp_img_replace():
        return gr.update(visible=True), gr.update(visible=False), format_status_html("neutral", "Đã hủy ghi đè")

    def _on_confirm_wp_img_replace(choice, wp_item, edited):
        st = on_replace_history_wp_image(choice, wp_item, edited)
        return gr.update(visible=True), gr.update(visible=False), st

    replace_wp_img_btn.click(
        fn=_on_request_wp_img_replace,
        inputs=[post_selector, mini_editor["active_wp_item_state"], mini_editor["active_edited_state"]],
        outputs=[replace_wp_img_btn, confirm_wp_img_row, confirm_wp_img_label, remote_img_status],
    )
    confirm_wp_img_no.click(
        fn=_on_cancel_wp_img_replace,
        inputs=[],
        outputs=[replace_wp_img_btn, confirm_wp_img_row, remote_img_status],
    )
    confirm_wp_img_yes.click(
        fn=_on_confirm_wp_img_replace,
        inputs=[post_selector, mini_editor["active_wp_item_state"], mini_editor["active_edited_state"]],
        outputs=[replace_wp_img_btn, confirm_wp_img_row, remote_img_status],
        show_progress=True,
    )
    restore_wp_img_btn.click(
        fn=on_restore_history_wp_image,
        inputs=[post_selector, mini_editor["active_wp_item_state"]],
        outputs=[remote_img_status],
    )

    return {
        "site_filter": site_filter,
        "status_filter": status_filter,
        "search_input": search_input,
        "sync_filter": sync_filter,
        "pull_wp_btn": pull_wp_btn,
        "refresh_btn": refresh_btn,
        "cat_filter": cat_filter,
        "sort_by": sort_by,
        "date_preset": date_preset,
        "date_from": date_from,
        "date_to": date_to,
        "missing_img_chk": missing_img_chk,
        "missing_cat_chk": missing_cat_chk,
        "reset_filter_btn": reset_filter_btn,
        "filter_count_html": filter_count_html,
        "pull_status_banner": pull_status_banner,
        "history_table": history_table,
        "post_selector": post_selector,
        "builder_banner": builder_banner,
        "conflict_banner": conflict_banner,
        "conflict_row": conflict_row,
        "force_push_btn": force_push_btn,
        "pull_one_btn": pull_one_btn,
        "title_input": title_input,
        "short_desc_input": short_desc_input,
        "reg_price_input": reg_price_input,
        "sale_price_input": sale_price_input,
        "sku_input": sku_input,
        "stock_status_dd": stock_status_dd,
        "slug_input": slug_input,
        "images_gallery": images_gallery,
        "history_vlist_html": history_vlist_html,
        "history_vlist_click": history_vlist_click,
        "mini_editor": mini_editor,
        "mini_editor_acc": mini_editor_acc,
        "remote_images_state": remote_images_state,
        "remote_img_box": remote_img_box,
        "remote_img_picker": remote_img_picker,
        "remote_img_url_html": remote_img_url_html,
        "load_remote_img_btn": load_remote_img_btn,
        "replace_wp_img_btn": replace_wp_img_btn,
        "restore_wp_img_btn": restore_wp_img_btn,
        "remote_img_status": remote_img_status,
        "images_upload": images_upload,
        "post_type_selector": post_type_selector,
        "post_status_selector": post_status_selector,
        "save_edits_btn": save_edits_btn,
        "push_wp_btn": push_wp_btn,
        "publish_single_btn": publish_single_btn,
        "update_single_btn": update_single_btn,
        "sync": sync_comps,
        "delete_btn": delete_btn,
        "preview_output": preview_output,
        "html_editor": html_editor,
        "action_result_box": action_result_box,
        "post_info_box": post_info_box,
        "taxonomy": tax,
        "bulk_status_dd": bulk_status_dd,
        "bulk_price_pct": bulk_price_pct,
        "bulk_push_chk": bulk_push_chk,
        "bulk_apply_btn": bulk_apply_btn,
        "bulk_quick_result": bulk_quick_result,
    }
