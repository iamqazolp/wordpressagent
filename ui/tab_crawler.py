"""
ui/tab_crawler.py — Tab "Crawl & Xào bài": Lấy danh sách sản phẩm từ Web A -> AI xào lại -> Lưu kho / Đăng / Hẹn giờ lên Web B.

Thiết kế Operate-mode nhất quán với tab Tạo bài:
  * Thanh nhập nguồn gọn phía trên (URL danh mục / danh sách link / hoặc site WP đã nối).
  * Bố cục 2 cột: Trái là danh sách SP có ô tích chọn trực tiếp + xem thử chi tiết SP; Phải là cấu hình xào lại & Web B.
  * Thanh hành động dính đáy kèm nhãn tóm tắt trạng thái để tránh đăng nhầm công khai.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from html import escape
from typing import Any

import gradio as gr
import pandas as pd

from core.crawler import CrawledProductSummary, adjust_price, format_price_vnd
from core.timeutil import TZ_LABEL, TZ_NAME, now_vn
from services import crawler as crawler_service
from services.errors import ServiceError
from ui.common import friendly_error
from ui.icons import icon_path, section_header, status_badge, svg_icon
from ui.tab_create import parse_scheduled_datetime

logger = logging.getLogger(__name__)

_QUEUE_HEADERS = ["Chọn", "#", "Tên sản phẩm", "Giá gốc", "Giá KM", "Ảnh"]
_QUEUE_DATATYPES = ["bool", "number", "str", "str", "str", "str"]
_RESULT_HEADERS = ["STT", "Sản phẩm", "Website B", "Trạng thái", "Link WP", "Chi tiết"]

_PRICE_CHOICES = [
    ("Giữ nguyên giá Web A", crawler_service.PRICE_KEEP),
    ("Tăng / giảm theo %", crawler_service.PRICE_PERCENT),
    ("Để trống giá", crawler_service.PRICE_CLEAR),
]

_OUTPUT_CHOICES = [
    ("Lưu vào Kho bài (duyệt trước)", crawler_service.OUTPUT_SAVE),
    ("Đăng ngay lên Web B", crawler_service.OUTPUT_PUBLISH),
    ("Hẹn giờ đăng rải", crawler_service.OUTPUT_SCHEDULE),
]

_ROUND_CHOICES = [
    ("Làm tròn 1.000₫", 1000),
    ("Làm tròn 10.000₫", 10000),
    ("Làm tròn 50.000₫", 50000),
    ("Không làm tròn", 1),
]

EMPTY_CRAWL_STATE_HTML: str = (
    '<div class="wpa-editorial-empty">'
    '<div class="wpa-editorial-empty-head">'
    f'{svg_icon("globe", size=18, cls="wpa-sec-ico")}'
    '<span>Lấy danh sách sản phẩm từ Web A để xào lại sang Web B</span>'
    '</div>'
    '<p class="wpa-editorial-empty-desc">'
    'Dán <strong>link danh mục sản phẩm</strong> (VD: <code>https://weba.com/danh-muc/den-led/</code>) '
    'hoặc dán <strong>nhiều link sản phẩm</strong> (mỗi dòng 1 link) ở thanh phía trên, rồi bấm <strong>Quét sản phẩm</strong>. '
    'Hệ thống tự nhận diện WooCommerce, JSON-LD và HTML của hầu hết website bán hàng.'
    '</p>'
    '<div class="wpa-editorial-steps">'
    '<div class="wpa-editorial-step"><strong>1. Quét danh sách Web A</strong><span>Tự lấy tên sản phẩm, giá, ảnh đại diện và link nguồn.</span></div>'
    '<div class="wpa-editorial-step"><strong>2. Tích chọn &amp; kiểm tra thử</strong><span>Chọn đúng các món muốn lấy; bấm vào 1 dòng để xem thông số và ảnh trước khi chạy.</span></div>'
    '<div class="wpa-editorial-step"><strong>3. AI xào lại &amp; đẩy Web B</strong><span>Giữ nguyên thông số, đổi hoàn toàn câu chữ SEO, tải ảnh đóng watermark Web B.</span></div>'
    '</div>'
    '</div>'
)


def _empty_queue_df() -> pd.DataFrame:
    return pd.DataFrame(columns=_QUEUE_HEADERS)


def _empty_results_df() -> pd.DataFrame:
    return pd.DataFrame(columns=_RESULT_HEADERS)


def _build_queue_df(items: list[CrawledProductSummary], selected_flags: list[bool] | None = None) -> pd.DataFrame:
    if not items:
        return _empty_queue_df()
    rows = []
    for idx, it in enumerate(items, 1):
        checked = True if selected_flags is None else (selected_flags[idx - 1] if idx - 1 < len(selected_flags) else True)
        img_txt = str(it.image_count) if it.image_count > 0 else ("1+" if it.image_url else "-")
        rows.append([
            bool(checked),
            idx,
            it.title,
            format_price_vnd(it.regular_price),
            format_price_vnd(it.sale_price),
            img_txt,
        ])
    return pd.DataFrame(rows, columns=_QUEUE_HEADERS)


def _extract_selected_indices(queue_df: Any, total_items: int) -> list[int]:
    """Đọc danh sách chỉ số (0-based) các dòng đang được tích Chọn trong bảng."""
    if total_items <= 0 or queue_df is None:
        return []
    indices: list[int] = []
    if isinstance(queue_df, pd.DataFrame):
        if queue_df.empty:
            return []
        for row_idx, row in queue_df.iterrows():
            val = row.iloc[0] if len(row) > 0 else False
            is_checked = str(val).strip().lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)
            if not is_checked:
                continue
            try:
                stt = int(row.iloc[1]) - 1 if len(row) > 1 else int(row_idx)
            except (TypeError, ValueError):
                stt = int(row_idx)
            if 0 <= stt < total_items and stt not in indices:
                indices.append(stt)
        return indices
    if isinstance(queue_df, list):
        for i, row in enumerate(queue_df):
            if not row:
                continue
            val = row[0]
            is_checked = str(val).strip().lower() in ("true", "1", "yes") if isinstance(val, str) else bool(val)
            if not is_checked:
                continue
            try:
                stt = int(row[1]) - 1 if len(row) > 1 else i
            except (TypeError, ValueError):
                stt = i
            if 0 <= stt < total_items and stt not in indices:
                indices.append(stt)
    return indices


def format_crawl_action_pill(
    items: list[CrawledProductSummary] | None,
    queue_df: Any,
    target_sites: list[str] | None,
    output_mode: str | None,
    post_status: str | None,
) -> str:
    """Hiển thị tóm tắt lô sắp chạy trên thanh dính đáy; cảnh báo màu đậm khi đăng Công khai."""
    total = len(items or [])
    selected_count = len(_extract_selected_indices(queue_df, total)) if total else 0
    n_sites = len(target_sites or [])
    site_txt = f"{n_sites} website đích" if n_sites else "Chưa chọn Web B"

    is_live = output_mode == crawler_service.OUTPUT_PUBLISH and (post_status or "draft") == "publish"
    if output_mode == crawler_service.OUTPUT_PUBLISH:
        out_txt = "Đăng Công khai" if is_live else "Đăng Nháp WP"
    elif output_mode == crawler_service.OUTPUT_SCHEDULE:
        st_lbl = "Công khai" if (post_status or "draft") == "publish" else "Nháp WP"
        out_txt = f"Hẹn giờ ({st_lbl})"
    else:
        out_txt = "Lưu Kho bài"

    cls = "wpa-publish-pill wpa-publish-pill-live" if is_live else "wpa-publish-pill"
    return (
        f'<div class="{cls}"><span>'
        f'Đã chọn: <strong>{selected_count}/{total} SP</strong> · {site_txt} · <strong>{out_txt}</strong>'
        '</span></div>'
    )


def _render_discovery_meta(source_label: str, total: int, pages: int, warnings: list[str]) -> str:
    badge_src = status_badge("info", source_label)
    badge_cnt = status_badge("ok" if total > 0 else "neutral", f"Tìm thấy {total} sản phẩm")
    # Dán nhiều link sản phẩm: "pages" chính là số link, ghi "Quét N trang" sẽ gây hiểu nhầm.
    pages_txt = f"Quét {pages} trang" if pages > 1 and pages != total else ""
    warn_html = ""
    if warnings:
        warn_html = (
            '<div class="wpa-crawl-warn">'
            f'{svg_icon("alert-triangle", size=14, cls="wpa-badge-ico")}'
            f'<span>{escape(" | ".join(warnings[:2]))}</span>'
            '</div>'
        )
    return (
        '<div class="wpa-crawl-meta">'
        f'<div class="wpa-crawl-meta-row">{badge_src}{badge_cnt}<span class="wpa-crawl-pages">{escape(pages_txt)}</span></div>'
        f'{warn_html}'
        '</div>'
    )


def _render_product_inspector(
    summary: CrawledProductSummary,
    price_mode: str = crawler_service.PRICE_KEEP,
    price_percent: float = 0.0,
    round_step: int = 1000,
) -> str:
    """Hiển thị thẻ xem thử nhanh thông tin sản phẩm đọc được từ Web A (không dùng modal)."""
    detail = summary.prefetched_detail
    title = detail.title if detail else summary.title
    url = detail.url if detail else summary.url
    reg = detail.regular_price if detail else summary.regular_price
    sale = detail.sale_price if detail else summary.sale_price
    sku = detail.sku if detail else ""
    imgs = detail.image_urls if detail else ([summary.image_url] if summary.image_url else [])
    specs = (detail.specs_text if detail else "") or ""
    desc = (detail.description_text if detail else "") or (detail.short_description if detail else "")

    adj_reg = adjust_price(reg, price_mode, price_percent, round_step)
    adj_sale = adjust_price(sale, price_mode, price_percent, round_step)
    if adj_sale and adj_reg and int(adj_sale) >= int(adj_reg):
        adj_sale = ""      # cùng quy tắc với lúc chạy lô: giá KM không thấp hơn giá gốc thì bỏ
    safe_url = url if str(url).lower().startswith(("http://", "https://")) else ""

    price_bits = [f"Giá gốc Web A: <strong>{escape(format_price_vnd(reg))}</strong>"]
    if sale:
        price_bits.append(f"Giá KM Web A: <strong>{escape(format_price_vnd(sale))}</strong>")
    if price_mode == crawler_service.PRICE_PERCENT and reg:
        price_bits.append(f"Giá dự kiến Web B: <strong>{escape(format_price_vnd(adj_reg))}</strong>")
    elif price_mode == crawler_service.PRICE_CLEAR:
        price_bits.append("Giá Web B: <strong>Để trống</strong>")
    if sku:
        price_bits.append(f"SKU: <code>{escape(sku)}</code>")
    if adj_sale and price_mode == crawler_service.PRICE_PERCENT and sale:
        price_bits.append(f"KM Web B: <strong>{escape(format_price_vnd(adj_sale))}</strong>")

    thumbs_html = ""
    if imgs:
        cards = "".join(
            f'<img src="{escape(u, quote=True)}" alt="{escape(title, quote=True)}" loading="lazy" referrerpolicy="no-referrer" />'
            for u in imgs[:5]
        )
        extra = f'<span class="wpa-crawl-more">+{len(imgs) - 5} ảnh</span>' if len(imgs) > 5 else ""
        thumbs_html = f'<div class="wpa-crawl-thumbs">{cards}{extra}</div>'

    snippet = (specs or desc).strip()
    if len(snippet) > 420:
        snippet = snippet[:420].rstrip() + "..."
    snippet_html = (
        f'<div class="wpa-crawl-snippet">{escape(snippet)}</div>'
        if snippet
        else '<div class="wpa-crawl-snippet wpa-crawl-snippet-muted">Thông tin chi tiết và toàn bộ ảnh sẽ được bóc tách đầy đủ khi chạy xào bài (hoặc bấm "Đọc chi tiết SP đang xem").</div>'
    )

    link_html = (
        f'<a href="{escape(safe_url, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(safe_url)}</a>'
        if safe_url
        else escape(str(url or ""))
    )
    return (
        '<div class="wpa-crawl-inspector">'
        '<div class="wpa-crawl-inspector-head">'
        f'<div><strong>{escape(title)}</strong>'
        f'<div class="wpa-crawl-url">{link_html}</div></div>'
        f'{status_badge("neutral", f"{len(imgs)} ảnh")}'
        '</div>'
        f'<div class="wpa-crawl-facts">{" · ".join(price_bits)}</div>'
        f'{thumbs_html}'
        f'{snippet_html}'
        '</div>'
    )


def _scan_failed(err_html: str) -> tuple:
    """Quét lỗi: chỉ báo lỗi, giữ nguyên danh sách và các dòng đã tích của lần quét trước."""
    keep = gr.skip()
    return keep, keep, keep, err_html, keep, keep, keep, keep


def handle_refresh_inspector(
    items: list[CrawledProductSummary] | None,
    active_idx: int,
    price_mode: str,
    price_percent: float,
    round_step: int,
) -> str:
    """Vẽ lại thẻ sản phẩm đang xem khi đổi quy tắc giá, để giá dự kiến luôn khớp cấu hình."""
    if not items:
        return ""
    idx = max(0, min(int(active_idx or 0), len(items) - 1))
    return _render_product_inspector(items[idx], price_mode, price_percent or 0.0, int(round_step or 1000))


def handle_discover_products(
    source_mode: str,
    raw_urls: str,
    connected_site: str | None,
    search_query: str,
    max_pages: int,
    target_sites: list[str] | None,
    output_mode: str,
    post_status: str,
    price_mode: str,
    price_percent: float,
    round_step: int,
):
    """Quét danh sách sản phẩm từ Web A và nạp vào bảng chọn."""
    try:
        res = crawler_service.discover_products(
            source_mode=source_mode,
            raw_urls=raw_urls,
            connected_site=connected_site,
            search_query=search_query,
            max_pages=int(max_pages or 1),
        )
    except ServiceError as exc:
        err_html = (
            '<div class="wpa-crawl-meta">'
            f'<div class="wpa-crawl-warn">{svg_icon("x-circle", size=14, cls="wpa-badge-ico")}<span>{escape(exc.message)}</span></div>'
            '</div>'
        )
        return _scan_failed(err_html)
    except Exception as exc:
        logger.exception("Lỗi không xác định khi quét Web A")
        err_html = (
            '<div class="wpa-crawl-meta">'
            f'<div class="wpa-crawl-warn">{svg_icon("x-circle", size=14, cls="wpa-badge-ico")}<span>{escape(friendly_error(exc))}</span></div>'
            '</div>'
        )
        return _scan_failed(err_html)

    df = _build_queue_df(res.items)
    meta_html = _render_discovery_meta(res.source_label, len(res.items), res.pages_scanned, res.warnings)
    inspector_html = _render_product_inspector(res.items[0], price_mode, price_percent, int(round_step or 1000)) if res.items else ""
    pill = format_crawl_action_pill(res.items, df, target_sites, output_mode, post_status)
    return (
        res.items,
        gr.update(visible=False),
        gr.update(visible=True),
        meta_html,
        df,
        inspector_html,
        0,
        pill,
    )


def handle_toggle_all(
    items: list[CrawledProductSummary] | None,
    select_all: bool,
    target_sites: list[str] | None,
    output_mode: str,
    post_status: str,
):
    items = items or []
    flags = [bool(select_all)] * len(items)
    df = _build_queue_df(items, flags)
    pill = format_crawl_action_pill(items, df, target_sites, output_mode, post_status)
    return df, pill


def handle_select_queue_row(
    evt: gr.SelectData,
    items: list[CrawledProductSummary] | None,
    price_mode: str,
    price_percent: float,
    round_step: int,
):
    items = items or []
    if not items or evt is None:
        return "", 0
    raw_idx = getattr(evt, "index", 0)
    row_idx = int(raw_idx[0]) if isinstance(raw_idx, (list, tuple)) else int(raw_idx or 0)
    row_idx = max(0, min(row_idx, len(items) - 1))
    return _render_product_inspector(items[row_idx], price_mode, price_percent, int(round_step or 1000)), row_idx


def handle_inspect_deep(
    items: list[CrawledProductSummary] | None,
    active_idx: int,
    queue_df: Any,
    price_mode: str,
    price_percent: float,
    round_step: int,
):
    """Đọc trước toàn bộ thông số & gallery ảnh của sản phẩm đang chọn để kiểm tra."""
    items = list(items or [])
    if not items:
        return items, queue_df, ""
    idx = max(0, min(int(active_idx or 0), len(items) - 1))
    try:
        crawler_service.fetch_product_detail(items[idx])
    except Exception as exc:
        warn_html = (
            '<div class="wpa-crawl-inspector">'
            f'<div class="wpa-crawl-warn">{svg_icon("alert-triangle", size=14, cls="wpa-badge-ico")}'
            f'<span>Không đọc được chi tiết sản phẩm: {escape(friendly_error(exc))}</span></div>'
            '</div>'
        )
        return items, queue_df, warn_html

    selected_indices = set(_extract_selected_indices(queue_df, len(items)))
    flags = [(i in selected_indices) for i in range(len(items))]
    new_df = _build_queue_df(items, flags)
    inspector_html = _render_product_inspector(items[idx], price_mode, price_percent, int(round_step or 1000))
    return items, new_df, inspector_html


def handle_reset_queue(target_sites: list[str] | None, output_mode: str, post_status: str):
    return (
        [],
        gr.update(visible=True),
        gr.update(visible=False),
        "",
        _empty_queue_df(),
        "",
        0,
        gr.update(visible=False),
        _empty_results_df(),
        "",
        format_crawl_action_pill([], None, target_sites, output_mode, post_status),
    )


def handle_run_crawl_batch(
    items: list[CrawledProductSummary] | None,
    queue_df: Any,
    target_sites: list[str] | None,
    template_choice: str,
    randomize_enabled: bool,
    price_mode: str,
    price_percent: float,
    round_step: int,
    download_images: bool,
    max_images: int,
    optimize_images: bool,
    apply_watermark: bool,
    auto_taxonomy: bool,
    user_notes: str,
    output_mode: str,
    post_status: str,
    schedule_start: Any,
    post_gap_minutes: int,
    site_gap_minutes: int,
    progress=gr.Progress(),
):
    """Chạy lô Crawl chi tiết -> Xào lại AI -> Lưu Kho / Đăng ngay / Hẹn giờ."""
    all_items = items or []
    selected_indices = _extract_selected_indices(queue_df, len(all_items))
    selected_items = [all_items[i] for i in selected_indices]
    if not selected_items:
        gr.Warning("Chưa tích chọn sản phẩm nào trong danh sách.")
        return gr.update(visible=True), _empty_results_df(), "Lỗi: Vui lòng tích chọn ít nhất 1 sản phẩm trước khi chạy."

    sched_dt = parse_scheduled_datetime(schedule_start) if output_mode == crawler_service.OUTPUT_SCHEDULE else None
    try:
        outcome = crawler_service.run_crawl_rewrite_batch(
            items=selected_items,
            target_sites=list(target_sites or []),
            template_choice=template_choice,
            randomize=bool(randomize_enabled),
            price_mode=price_mode,
            price_percent=float(price_percent or 0.0),
            price_round_step=int(round_step or 1000),
            download_images=bool(download_images),
            max_images=int(max_images or 5),
            optimize_images=bool(optimize_images),
            apply_watermark=bool(apply_watermark),
            auto_taxonomy=bool(auto_taxonomy),
            user_notes=user_notes or "",
            output_mode=output_mode,
            post_status=post_status or "draft",
            schedule_start=sched_dt,
            post_gap_minutes=int(post_gap_minutes or 0),
            site_gap_minutes=int(site_gap_minutes or 0),
            progress=lambda val, desc: progress(val, desc=desc),
        )
    except ServiceError as exc:
        gr.Warning(exc.message)
        return gr.update(visible=True), _empty_results_df(), f"Lỗi: {exc.message}"
    except Exception as exc:
        logger.exception("Lỗi chạy lô Crawl & Xào bài")
        msg = friendly_error(exc)
        gr.Warning(msg)
        return gr.update(visible=True), _empty_results_df(), f"Lỗi: {msg}"

    status_map = {
        "saved": "Đã lưu kho",
        "published": "Đã đăng WP",
        "scheduled": "Đã hẹn giờ",
        "error": "Lỗi",
    }
    rows = [
        [
            idx,
            r.product_name,
            r.site_name,
            status_map.get(r.status, r.status),
            f"[Xem bài]({r.post_url})" if str(r.post_url).startswith(("http://", "https://")) else "Chưa có",
            r.detail,
        ]
        for idx, r in enumerate(outcome.rows, 1)
    ]
    res_df = pd.DataFrame(rows, columns=_RESULT_HEADERS)

    tail = ""
    if output_mode == crawler_service.OUTPUT_SAVE and outcome.succeeded_products:
        tail = " Mở tab **Kho bài** để duyệt, chỉnh sửa hoặc đăng lên website."
    elif output_mode == crawler_service.OUTPUT_SCHEDULE and outcome.succeeded_products:
        tail = " Mở tab **Hẹn đăng** để theo dõi các mốc giờ đã đặt."

    summary = (
        f"**Hoàn tất {outcome.succeeded_products}/{outcome.total_products} sản phẩm**"
        + (f" · Thất bại: {outcome.failed_products}" if outcome.failed_products else "")
        + (f" · Chưa đặt được lịch: {outcome.failed_schedules} bài (đã lưu trong Kho bài)" if outcome.failed_schedules else "")
        + f".{tail}"
    )
    if outcome.failed_schedules:
        gr.Warning(f"{outcome.failed_schedules} bài đã viết xong nhưng chưa đặt được lịch.", duration=12)
    if outcome.failed_products:
        gr.Warning(f"Hoàn tất {outcome.succeeded_products}/{outcome.total_products} SP ({outcome.failed_products} lỗi).", duration=12)
    else:
        gr.Info(f"Đã xào xong {outcome.succeeded_products}/{outcome.total_products} sản phẩm.")
    return gr.update(visible=True), res_df, summary


def build_tab_crawler() -> dict:
    """Dựng giao diện tab Crawl & Xào bài (Web A -> AI xào lại -> Web B)."""
    site_names = crawler_service.list_site_names()
    template_choices = crawler_service.list_template_choices()
    default_start = now_vn() + timedelta(hours=1)

    items_state = gr.State([])
    active_row_state = gr.State(0)

    # 1. Thanh nhập nguồn Web A
    with gr.Row(equal_height=False, elem_classes=["wpa-filter-bar"]):
        source_mode = gr.Radio(
            label="Nguồn Web A",
            choices=[crawler_service.SOURCE_URL_MODE, "Site WP đã kết nối"],
            value=crawler_service.SOURCE_URL_MODE,
            scale=2,
            min_width=210,
        )
        urls_input = gr.Textbox(
            label="URL danh mục hoặc danh sách link sản phẩm Web A",
            placeholder="Dán link danh mục (VD: https://weba.com/danh-muc/den-led/) hoặc nhiều link sản phẩm (mỗi dòng 1 link)",
            lines=2,
            max_lines=5,
            scale=5,
            min_width=280,
            visible=True,
        )
        connected_site = gr.Dropdown(
            label="Chọn website nguồn đã nối",
            choices=site_names,
            value=site_names[0] if site_names else None,
            scale=3,
            min_width=190,
            visible=False,
        )
        connected_search = gr.Textbox(
            label="Từ khóa lọc (tùy chọn)",
            placeholder="VD: đèn chùm, quạt...",
            lines=1,
            scale=2,
            min_width=150,
            visible=False,
        )
        max_pages = gr.Dropdown(
            label="Số trang quét",
            choices=[("1 trang", 1), ("2 trang", 2), ("3 trang", 3), ("5 trang", 5)],
            value=1,
            scale=1,
            min_width=110,
        )
        scan_btn = gr.Button(
            "Quét sản phẩm",
            variant="primary",
            icon=icon_path("globe"),
            scale=0,
            elem_classes=["wpa-shortcut-submit"],
        )

    # 2. Bố cục 2 cột: Trái là danh sách SP & xem thử + kết quả · Phải là cấu hình xào lại & Web B
    with gr.Row(equal_height=False):
        with gr.Column(scale=7, min_width=460):
            discovery_meta_html = gr.HTML(value="", elem_classes=["wpa-live-status"])
            # Đặt trên danh sách sản phẩm: bấm "Bắt đầu xào bài" là thấy tiến độ ngay, không bị thanh dính đáy che.
            with gr.Column(visible=False, elem_classes=["wpa-crawl-results"]) as results_panel:
                gr.HTML(section_header("Kết quả xào bài & xuất bản", icon="check-circle"))
                run_status_md = gr.Markdown("", elem_classes=["wpa-live-status", "wpa-run-status"])
                results_table = gr.Dataframe(
                    value=_empty_results_df(),
                    headers=_RESULT_HEADERS,
                    column_widths=["7%", "27%", "19%", "13%", "11%", "23%"],
                    datatype=["number", "str", "str", "str", "markdown", "str"],
                    interactive=False,
                    wrap=True,
                    max_height=260,
                    visible=False,
                )

            empty_state_html = gr.HTML(value=EMPTY_CRAWL_STATE_HTML, visible=True)

            with gr.Column(visible=False) as queue_panel:
                with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                    select_all_btn = gr.Button("Chọn tất cả", variant="secondary", size="sm", scale=0, icon=icon_path("check"))
                    deselect_all_btn = gr.Button("Bỏ chọn", variant="secondary", size="sm", scale=0, icon=icon_path("x"))
                    inspect_deep_btn = gr.Button("Đọc chi tiết SP đang xem", variant="secondary", size="sm", scale=0, icon=icon_path("eye"))
                    reset_btn = gr.Button("Xóa danh sách", variant="secondary", size="sm", scale=0, icon=icon_path("trash"))

                queue_table = gr.Dataframe(
                    value=_empty_queue_df(),
                    headers=_QUEUE_HEADERS,
                    datatype=_QUEUE_DATATYPES,
                    static_columns=[1, 2, 3, 4, 5],
                    column_widths=["80px", "54px", "44%", "15%", "14%", "74px"],
                    interactive=True,
                    show_search="search",
                    wrap=False,
                    max_height=340,
                    label="Danh sách sản phẩm từ Web A (tích cột Chọn để xào bài)",
                )
                inspector_html = gr.HTML(value="", elem_classes=["wpa-crawl-inspector-wrap"])

        with gr.Column(scale=5, min_width=340):
            gr.HTML(section_header("Cấu hình xào lại & Website đích (Web B)", icon="sparkles"))
            target_sites = gr.CheckboxGroup(
                label="Website đích (Web B)",
                choices=site_names,
                value=site_names,
            )
            with gr.Row(equal_height=False):
                template_selector = gr.Dropdown(
                    label="Mẫu prompt xào bài",
                    choices=template_choices,
                    value=crawler_service.REWRITE_TEMPLATE_CHOICE,
                    scale=3,
                    min_width=220,
                )
                randomize_chk = gr.Checkbox(
                    label="Riêng mỗi site",
                    value=True,
                    scale=0,
                    min_width=145,
                )
            auto_taxonomy_chk = gr.Checkbox(
                label="Tự động gợi ý danh mục & tag (AI)",
                value=True,
            )

            with gr.Accordion("Giá bán & ảnh sản phẩm", open=True):
                price_mode = gr.Radio(
                    label="Quy tắc giá sang Web B",
                    choices=_PRICE_CHOICES,
                    value=crawler_service.PRICE_KEEP,
                )
                with gr.Row(equal_height=False, visible=False) as price_percent_row:
                    price_percent = gr.Number(
                        label="Tăng / giảm (%)",
                        value=10,
                        precision=1,
                        scale=1,
                        info="VD: 10 = tăng 10%, -5 = giảm 5%",
                    )
                    price_round_step = gr.Dropdown(
                        label="Làm tròn giá",
                        choices=_ROUND_CHOICES,
                        value=1000,
                        scale=1,
                    )

                download_images_chk = gr.Checkbox(
                    label="Tải ảnh sản phẩm từ Web A sang Web B",
                    value=True,
                )
                with gr.Row(equal_height=False, visible=True, elem_classes=["wpa-inline-opts"]) as image_opts_row:
                    max_images_num = gr.Number(
                        label="Ảnh tối đa / SP",
                        value=5,
                        minimum=1,
                        maximum=10,
                        precision=0,
                        scale=1,
                        min_width=130,
                    )
                    img_optimize_chk = gr.Checkbox(label="Nén WebP", value=True, scale=0, min_width=115)
                    img_watermark_chk = gr.Checkbox(label="Watermark Web B", value=True, scale=0, min_width=155)

            with gr.Accordion("Ghi chú bổ sung cho AI", open=False):
                user_notes_input = gr.Textbox(
                    label="Yêu cầu riêng khi xào lại",
                    placeholder="VD: Đổi tên thương hiệu thành Shop của tôi, bảo hành 24 tháng, bỏ toàn bộ tên shop và SĐT của web nguồn.",
                    lines=3,
                )

            with gr.Accordion("Đầu ra sau khi xào bài", open=True):
                output_mode = gr.Radio(
                    label="Hành động sau khi AI viết xong",
                    choices=_OUTPUT_CHOICES,
                    value=crawler_service.OUTPUT_SAVE,
                )
                post_status = gr.Radio(
                    label="Trạng thái trên WordPress",
                    choices=[("Nháp WP", "draft"), ("Công khai", "publish")],
                    value="draft",
                    visible=False,
                )
                with gr.Group(visible=False) as schedule_group:
                    schedule_start = gr.DateTime(
                        label=f"Giờ bắt đầu ({TZ_LABEL})",
                        type="datetime",
                        timezone=TZ_NAME,
                        value=default_start,
                        include_time=True,
                    )
                    with gr.Row(equal_height=False):
                        post_gap_num = gr.Number(label="Giãn cách SP (phút)", value=30, precision=0, minimum=0)
                        site_gap_num = gr.Number(label="Giãn cách site (phút)", value=0, precision=0, minimum=0)

    # 3. Thanh hành động dính đáy
    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        run_btn = gr.Button(
            "Bắt đầu xào bài",
            variant="primary",
            icon=icon_path("sparkles"),
            scale=0,
        )
        action_pill = gr.HTML(
            value=format_crawl_action_pill([], None, site_names, crawler_service.OUTPUT_SAVE, "draft"),
        )

    # ── Event wiring nội bộ tab ──────────────────────────────────────────────
    def _on_source_mode_change(mode: str):
        is_url = mode == crawler_service.SOURCE_URL_MODE
        return gr.update(visible=is_url), gr.update(visible=not is_url), gr.update(visible=not is_url)

    source_mode.change(
        fn=_on_source_mode_change,
        inputs=[source_mode],
        outputs=[urls_input, connected_site, connected_search],
    )

    price_mode.change(
        fn=lambda m: gr.update(visible=(m == crawler_service.PRICE_PERCENT)),
        inputs=[price_mode],
        outputs=[price_percent_row],
    )

    download_images_chk.change(
        fn=lambda on: gr.update(visible=bool(on)),
        inputs=[download_images_chk],
        outputs=[image_opts_row],
    )

    def _on_output_mode_change(mode: str):
        return (
            gr.update(visible=(mode in (crawler_service.OUTPUT_PUBLISH, crawler_service.OUTPUT_SCHEDULE))),
            gr.update(visible=(mode == crawler_service.OUTPUT_SCHEDULE)),
        )

    output_mode.change(
        fn=_on_output_mode_change,
        inputs=[output_mode],
        outputs=[post_status, schedule_group],
    )

    def _scan(*args):
        res = handle_discover_products(*args)
        scanned = isinstance(res[0], list)
        # Có danh sách mới thì cất kết quả của lô cũ; quét lỗi thì giữ nguyên màn hình.
        return (*res, gr.update(visible=False) if scanned else gr.skip())

    scan_btn.click(
        fn=_scan,
        inputs=[
            source_mode,
            urls_input,
            connected_site,
            connected_search,
            max_pages,
            target_sites,
            output_mode,
            post_status,
            price_mode,
            price_percent,
            price_round_step,
        ],
        outputs=[
            items_state,
            empty_state_html,
            queue_panel,
            discovery_meta_html,
            queue_table,
            inspector_html,
            active_row_state,
            action_pill,
            results_panel,
        ],
        show_progress=True,
        show_progress_on=[discovery_meta_html, empty_state_html, queue_table],
    )

    select_all_btn.click(
        fn=lambda its, ts, om, ps: handle_toggle_all(its, True, ts, om, ps),
        inputs=[items_state, target_sites, output_mode, post_status],
        outputs=[queue_table, action_pill],
    )
    deselect_all_btn.click(
        fn=lambda its, ts, om, ps: handle_toggle_all(its, False, ts, om, ps),
        inputs=[items_state, target_sites, output_mode, post_status],
        outputs=[queue_table, action_pill],
    )

    queue_table.select(
        fn=handle_select_queue_row,
        inputs=[items_state, price_mode, price_percent, price_round_step],
        outputs=[inspector_html, active_row_state],
    )

    inspect_deep_btn.click(
        fn=handle_inspect_deep,
        inputs=[items_state, active_row_state, queue_table, price_mode, price_percent, price_round_step],
        outputs=[items_state, queue_table, inspector_html],
        show_progress="minimal",
    )

    reset_btn.click(
        fn=handle_reset_queue,
        inputs=[target_sites, output_mode, post_status],
        outputs=[
            items_state,
            empty_state_html,
            queue_panel,
            discovery_meta_html,
            queue_table,
            inspector_html,
            active_row_state,
            results_panel,
            results_table,
            run_status_md,
            action_pill,
        ],
    )

    for ctrl in (price_mode, price_percent, price_round_step):
        ctrl.change(
            fn=handle_refresh_inspector,
            inputs=[items_state, active_row_state, price_mode, price_percent, price_round_step],
            outputs=[inspector_html],
            show_progress="hidden",
        )

    # Cập nhật pill tóm tắt tức thì khi đổi lựa chọn
    for ctrl in (queue_table, target_sites, output_mode, post_status):
        ctrl.change(
            fn=format_crawl_action_pill,
            inputs=[items_state, queue_table, target_sites, output_mode, post_status],
            outputs=[action_pill],
        )

    return {
        "items_state": items_state,
        "active_row_state": active_row_state,
        "source_mode": source_mode,
        "urls_input": urls_input,
        "connected_site": connected_site,
        "connected_search": connected_search,
        "max_pages": max_pages,
        "scan_btn": scan_btn,
        "empty_state_html": empty_state_html,
        "queue_panel": queue_panel,
        "discovery_meta_html": discovery_meta_html,
        "queue_table": queue_table,
        "inspector_html": inspector_html,
        "select_all_btn": select_all_btn,
        "deselect_all_btn": deselect_all_btn,
        "inspect_deep_btn": inspect_deep_btn,
        "reset_btn": reset_btn,
        "results_panel": results_panel,
        "results_table": results_table,
        "run_status_md": run_status_md,
        "target_sites": target_sites,
        "template_selector": template_selector,
        "randomize_chk": randomize_chk,
        "auto_taxonomy_chk": auto_taxonomy_chk,
        "price_mode": price_mode,
        "price_percent": price_percent,
        "price_round_step": price_round_step,
        "download_images_chk": download_images_chk,
        "max_images_num": max_images_num,
        "img_optimize_chk": img_optimize_chk,
        "img_watermark_chk": img_watermark_chk,
        "user_notes_input": user_notes_input,
        "output_mode": output_mode,
        "post_status": post_status,
        "schedule_start": schedule_start,
        "post_gap_num": post_gap_num,
        "site_gap_num": site_gap_num,
        "run_btn": run_btn,
        "action_pill": action_pill,
    }
