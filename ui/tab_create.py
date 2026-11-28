from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any
import gradio as gr

from core.image_processor import format_processing_summary
from core.timeutil import now_vn, to_vn_naive, VN_TZ, TZ_LABEL, TZ_NAME
from services import generation as generation_service
from services import images as image_service
from services import publishing as publishing_service
from services import schedules as schedule_service
from services import sites as site_service
from services import templates as template_service
from services.errors import ServiceError
from ui.common import extract_file_paths, friendly_error
from ui.icons import icon_path, section_header, svg_icon
from ui.image_list import parse_vlist_click, render_vertical_image_list
from ui.mini_image_editor import (
    build_mini_editor,
    make_indexed_choices,
    on_mini_select_image,
    parse_indexed_choice,
    wire_create_mini_editor,
)
from ui.preview import make_preview_html
from ui.seo_panel import EMPTY_PANEL as EMPTY_SEO_PANEL

logger = logging.getLogger(__name__)
CREATE_VLIST_ELEM_ID = "wpa-create-vlist"

EMPTY_EDITORIAL_PREVIEW_HTML: str = (
    '<div class="wpa-editorial-empty">'
    '<div class="wpa-editorial-empty-head">'
    f'{svg_icon("file-text", size=18, cls="wpa-sec-ico")}'
    '<span>Bản xem trước bài viết sẽ hiển thị tại đây</span>'
    '</div>'
    '<p class="wpa-editorial-empty-desc">'
    'Nhập tên sản phẩm ở thanh phía trên, chọn website đích và bấm <strong>Tạo bài viết</strong> '
    '(hoặc nhấn <code>Ctrl/Cmd + Enter</code>). Bạn có thể bổ sung URL tham khảo hoặc thông số kỹ thuật '
    'trong mục <strong>Ghi chú AI</strong> trước khi tạo.'
    '</p>'
    '<div class="wpa-editorial-steps">'
    '<div class="wpa-editorial-step"><strong>1. Nhập sản phẩm &amp; ghi chú</strong><span>Tên sản phẩm, thông số kỹ thuật và các website đích.</span></div>'
    '<div class="wpa-editorial-step"><strong>2. Chuẩn bị ảnh &amp; SEO</strong><span>Tải ảnh ở tab Ảnh &amp; Chỉnh nhanh, kiểm tra danh mục &amp; điểm SEO.</span></div>'
    '<div class="wpa-editorial-step"><strong>3. Lưu kho hoặc Đăng WP</strong><span>Xem trạng thái Nháp/Công khai ngay trên thanh đáy trước khi đăng.</span></div>'
    '</div>'
    '</div>'
)


def format_publish_mode_pill(post_status: str | None, selected_sites: list[str] | None, regular_price: str | None = "") -> str:
    """Hiển thị tóm tắt chế độ đăng ngay trên sticky bar để tránh đăng nhầm."""
    is_live = (post_status or "draft").strip() == "publish"
    status_lbl = "Công khai" if is_live else "Nháp WP"
    n_sites = len(selected_sites or [])
    site_txt = f"{n_sites} website" if n_sites else "Chưa chọn website"
    price_txt = f"Giá: {(regular_price or '').strip()}" if (regular_price or "").strip() else "Chưa nhập giá"
    cls = "wpa-publish-pill wpa-publish-pill-live" if is_live else "wpa-publish-pill"
    return f'<div class="{cls}"><span>Chế độ: <strong>{status_lbl}</strong> · {site_txt} · {price_txt}</span></div>'


def run_pipeline_ui(
    product_name,
    image_files,
    extra_urls_text,
    user_notes_text,
    selected_sites,
    randomize_enabled,
    template_choice,
    short_desc_note="",
    progress=gr.Progress(),
):
    """Gọi services.generation.generate_for_sites() và dựng bản xem trước."""
    empty_dropdown = gr.Dropdown(choices=["(Chưa có bài viết)"], value="(Chưa có bài viết)")
    try:
        image_paths = extract_file_paths(image_files)
        articles = generation_service.generate_for_sites(
            product_name=product_name,
            site_names=selected_sites,
            image_paths=image_paths,
            extra_urls=[] if not extra_urls_text else [u.strip() for u in extra_urls_text.splitlines() if u.strip()],
            user_notes=user_notes_text,
            randomize=randomize_enabled,
            template_name=template_choice,
            progress=lambda val, desc: progress(val, desc=desc),
            short_desc_note=short_desc_note or "",
        )

        for art in articles.values():
            art["preview_html"] = make_preview_html(art["raw_html"], image_paths)

        first_site = list(articles.keys())[0]
        first_article = articles[first_site]

        updated_dropdown = gr.Dropdown(
            choices=selected_sites,
            value=first_site,
            interactive=True,
        )

        status_msg = f"Đã tạo bài cho {len(selected_sites)} website."
        warns = sorted({a["short_desc_warning"] for a in articles.values() if a.get("short_desc_warning")})
        if warns:
            status_msg += "\nCảnh báo: " + " ".join(warns)

        return (
            updated_dropdown,
            first_article.get("title", ""),
            first_article.get("short_description", ""),
            first_article.get("preview_html", ""),
            articles,
            first_site,
            status_msg,
        )
    except ServiceError as e:
        return empty_dropdown, "", "", EMPTY_EDITORIAL_PREVIEW_HTML, {}, "", f"Lỗi: {e.message}"
    except Exception as e:
        logger.exception("Lỗi trong pipeline UI")
        return empty_dropdown, "", "", EMPTY_EDITORIAL_PREVIEW_HTML, {}, "", f"Lỗi: {friendly_error(e)}"


def publish_to_sites_ui(
    articles_state,
    image_files,
    post_status,
    post_type,
    regular_price="",
    sale_price="",
    optimize_images: bool = True,
    remove_bg: bool = False,
    progress=gr.Progress(),
    apply_watermark: bool = True,
):
    """Đăng bài lên các website và ghi PostHistory."""
    if not articles_state:
        gr.Warning("Chưa có nội dung bài viết. Hãy tạo bài viết trước khi đăng.")
        return "Lỗi: Chưa có nội dung bài viết để đăng."

    results = publishing_service.publish_and_record(
        articles=articles_state,
        image_paths=extract_file_paths(image_files),
        post_type=post_type,
        post_status=post_status,
        regular_price=regular_price,
        sale_price=sale_price,
        optimize_images=optimize_images,
        remove_bg=remove_bg,
        apply_watermark=apply_watermark,
        progress=lambda val, desc: progress(val, desc=desc),
    )

    report = ["### Kết quả đăng bài\n"]
    ok = [r for r in results if r["success"]]
    no_image = [r for r in ok if r.get("image_warning")]
    failed = [r for r in results if not r["success"]]
    summary = f"**{len(ok)}/{len(results)} website thành công**"
    if no_image:
        summary += " · Thiếu ảnh: " + ", ".join(r["site_name"] for r in no_image)
    if failed:
        summary += " · Thất bại: " + ", ".join(r["site_name"] for r in failed)
    report.append(summary)
    for r in results:
        if r["success"]:
            status_lbl = "Nháp" if r["status"] == "draft" else "Công khai"
            line = f"- **{r['site_name']}**: Thành công ({status_lbl}) | [Xem]({r['post_url']}) | [Sửa]({r['edit_url']})"
            if r.get("image_warning"):
                line += f"\n  - Cảnh báo ảnh: **{r['image_warning']}** (thiếu ảnh)."
            if r.get("taxonomy_warning"):
                line += f"\n  - Cảnh báo tag: {r['taxonomy_warning']}"
            if r.get("category_warning"):
                line += f"\n  - Cảnh báo danh mục: {r['category_warning']}"
            report.append(line)
        else:
            report.append(f"- **{r['site_name']}**: Thất bại: {r['error']}")
    if failed or no_image:
        gr.Warning(summary.replace("**", ""), duration=15)
    else:
        gr.Info(f"Đã đăng {len(ok)}/{len(results)} website.")
    return "\n\n".join(report)


def save_draft_articles_ui(
    articles_state,
    image_files,
    post_type,
    regular_price="",
    sale_price="",
):
    """Lưu bài đã tạo vào kho với trạng thái saved."""
    if not articles_state:
        gr.Warning("Chưa có nội dung bài viết để lưu vào kho.")
        return "Lỗi: Chưa có nội dung bài viết để lưu."

    try:
        res = publishing_service.save_drafts(
            articles_state,
            extract_file_paths(image_files),
            post_type,
            regular_price,
            sale_price,
        )
    except Exception as e:
        logger.exception("Lỗi khi lưu bài viết vào hệ thống")
        return f"Lỗi khi lưu bài viết: {friendly_error(e)}"

    gr.Info(f"Đã lưu {res.saved_count} bài vào kho.")
    return f"### Đã lưu {res.saved_count} bài vào kho\n\n{res.image_count} ảnh gốc đã lưu."


def handle_preview_processed_images(
    image_files,
    selected_site: str,
    do_optimize: bool,
    do_watermark: bool,
    do_remove_bg: bool,
) -> tuple:
    """Xử lý thử ảnh và hiển thị bản xem trước kèm báo cáo dung lượng."""
    paths = extract_file_paths(image_files)
    if not paths:
        return None, "Lỗi: Chưa có ảnh để xem trước."

    processed_paths, results = image_service.preview_processed(
        paths, selected_site, do_optimize, do_watermark, do_remove_bg
    )
    return processed_paths if processed_paths else None, format_processing_summary(results)


def parse_scheduled_datetime(val: Any) -> datetime | None:
    """Chuyển đổi các định dạng ngày giờ sang datetime."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return to_vn_naive(val)
    if isinstance(val, (int, float)):
        return to_vn_naive(datetime.fromtimestamp(val, VN_TZ))
    if isinstance(val, str):
        val = val.strip()
        if not val:
            return None
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M",
            "%d/%m/%Y %H:%M",
            "%d/%m/%Y %H:%M:%S",
        ):
            try:
                return datetime.strptime(val, fmt)
            except ValueError:
                continue
    return None


def format_time_preview(dt_val: Any) -> str:
    """Hiển thị thời gian dự kiến đăng bài."""
    dt = parse_scheduled_datetime(dt_val)
    if not dt:
        return "*Chưa chọn thời gian hợp lệ.*"
    now = now_vn()
    if dt <= now:
        return f"**Thời gian đã qua:** `{dt.strftime('%d/%m/%Y %H:%M')} ({TZ_LABEL})`. Chọn thời điểm trong tương lai."
    diff = dt - now
    total_seconds = int(diff.total_seconds())
    days = total_seconds // 86400
    hours = (total_seconds % 86400) // 3600
    minutes = (total_seconds % 3600) // 60

    parts = []
    if days > 0:
        parts.append(f"{days} ngày")
    if hours > 0:
        parts.append(f"{hours} giờ")
    if minutes > 0 or not parts:
        parts.append(f"{minutes} phút")
    human_diff = " ".join(parts)

    weekday_names = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
    weekday = weekday_names[dt.weekday()]
    return f"**Dự kiến đăng vào:** `{dt.strftime('%H:%M')} ({TZ_LABEL}) - {weekday}, {dt.strftime('%d/%m/%Y')}` *(sau khoảng {human_diff})*"


def set_quick_schedule(preset_type: str) -> tuple[datetime, str]:
    """Tính mốc thời gian đăng nhanh."""
    now = now_vn()
    if preset_type == "30m":
        target = now + timedelta(minutes=30)
    elif preset_type == "1h":
        target = now + timedelta(hours=1)
    elif preset_type == "2h":
        target = now + timedelta(hours=2)
    elif preset_type == "tomorrow_8am":
        tomorrow = now + timedelta(days=1)
        target = tomorrow.replace(hour=8, minute=0, second=0, microsecond=0)
    elif preset_type == "tomorrow_14pm":
        tomorrow = now + timedelta(days=1)
        target = tomorrow.replace(hour=14, minute=0, second=0, microsecond=0)
    elif preset_type == "tomorrow_20pm":
        tomorrow = now + timedelta(days=1)
        target = tomorrow.replace(hour=20, minute=0, second=0, microsecond=0)
    else:
        target = now + timedelta(hours=1)
    return target, format_time_preview(target)


def schedule_post_ui(
    articles_state,
    image_files,
    post_status,
    post_type,
    regular_price="",
    sale_price="",
    scheduled_datetime=None,
    per_site=False,
    site_names=(),
    *site_times,
) -> str:
    """Lên lịch đăng tự động: cùng một giờ hoặc mỗi website một giờ."""
    if not articles_state:
        return "Lỗi: Chưa có nội dung bài viết để lên lịch."

    try:
        if per_site:
            times = {n: parse_scheduled_datetime(t) for n, t in zip(site_names, site_times)}
            times = {n: t for n, t in times.items() if t and n in articles_state}
            results = schedule_service.schedule_post_per_site(
                articles_state, extract_file_paths(image_files), post_status, post_type, times,
                regular_price, sale_price,
            )
        else:
            target_time = parse_scheduled_datetime(scheduled_datetime)
            if not target_time:
                return "Lỗi: Chọn ngày giờ đăng hợp lệ."
            results = [schedule_service.schedule_post(
                articles=articles_state,
                image_paths=extract_file_paths(image_files),
                post_status=post_status,
                post_type=post_type,
                scheduled_time=target_time,
                regular_price=regular_price,
                sale_price=sale_price,
            )]
    except ServiceError as e:
        return f"Lỗi: {e}"
    except Exception as e:
        logger.exception("Lỗi khi lên lịch đăng bài")
        return f"Lỗi lên lịch: {str(e)}"

    lines = [f"### Đã đặt {len(results)} lịch"]
    for res in results:
        lines.append(
            f"- `#{res.job_id}` · {', '.join(res.site_names)} · "
            f"{res.scheduled_time.strftime('%H:%M %d/%m/%Y')} ({TZ_LABEL}) · `{res.post_status}`"
        )
        for site, err in res.errors.items():
            lines.append(f"  - Cảnh báo ({site}): chưa tạo bài hẹn giờ trên WP ({err}), sẽ thử lại khi đến giờ.")
    return "\n".join(lines)


def on_change_preview_site(selected_site, articles_state, edit_mode_active):
    """Đổi website xem trước."""
    if not articles_state or selected_site not in articles_state:
        return "", "", "", "", selected_site
    art = articles_state[selected_site]
    short_desc = art.get("short_description", "")
    if edit_mode_active:
        return art.get("title", ""), short_desc, gr.update(visible=False), gr.update(visible=True, value=art.get("raw_html", "")), selected_site
    return art.get("title", ""), short_desc, gr.update(visible=True, value=art.get("preview_html", "")), gr.update(visible=False), selected_site


def on_edit_title(new_title, current_site, articles_state):
    """Cập nhật tiêu đề website hiện tại."""
    if articles_state and current_site in articles_state:
        articles_state[current_site]["title"] = new_title
    return articles_state


def on_edit_short_desc(new_short_desc, current_site, articles_state):
    """Cập nhật mô tả ngắn website hiện tại."""
    if articles_state and current_site in articles_state:
        articles_state[current_site]["short_description"] = new_short_desc
    return articles_state


def on_toggle_edit_mode(edit_mode_active, current_site, articles_state):
    """Chuyển đổi giữa xem trước và sửa mã HTML."""
    new_mode = not bool(edit_mode_active)
    if not articles_state or current_site not in articles_state:
        return (
            gr.update(visible=not new_mode),
            gr.update(visible=new_mode),
            gr.update(visible=new_mode),
            new_mode,
        )
    art = articles_state[current_site]
    if new_mode:
        return (
            gr.update(visible=False),
            gr.update(visible=True, value=art.get("raw_html", "")),
            gr.update(visible=True),
            new_mode,
        )
    return (
        gr.update(visible=True, value=art.get("preview_html", "")),
        gr.update(visible=False),
        gr.update(visible=False),
        new_mode,
    )


def on_save_html_edit(new_html, current_site, articles_state, image_files):
    """Lưu mã HTML đã sửa vào articles_state và cập nhật xem trước."""
    if articles_state and current_site in articles_state:
        image_paths = extract_file_paths(image_files)
        articles_state[current_site]["raw_html"] = new_html
        articles_state[current_site]["preview_html"] = make_preview_html(new_html, image_paths)
        gr.Info("Đã lưu nội dung HTML.")
    return articles_state


MAX_SITE_PICKERS = 20


def refresh_site_pickers(n_pickers: int) -> tuple:
    """Cập nhật danh sách ô chọn giờ theo danh sách website hiện tại."""
    names = site_service.list_site_names()[:n_pickers]
    updates = [
        gr.update(label=f"{names[i]} ({TZ_LABEL})", visible=True) if i < len(names) else gr.update(visible=False)
        for i in range(n_pickers)
    ]
    return (names, *updates)


def render_create_vlist(paths: list[str] | None, selected_index: int = 0) -> str:
    """Render danh sách ảnh dọc (thumbnail vuông trái + thông tin phải) cho tab Tạo bài."""
    return render_vertical_image_list(
        list(paths or []),
        selected_index=selected_index,
        target_elem_id=CREATE_VLIST_ELEM_ID,
    )


def sync_create_vlist_from_picker(picker_choice: str | None, paths: list[str] | None) -> str:
    """Đồng bộ danh sách ảnh dọc theo danh sách ảnh và lựa chọn hiện tại của Mini Editor."""
    items = [p for p in (paths or []) if p]
    if not items:
        return render_create_vlist([], selected_index=0)
    idx = parse_indexed_choice(picker_choice, len(items))
    return render_create_vlist(items, selected_index=idx)


def on_click_create_vlist(
    payload: str | None,
    mini_paths: list[str] | None,
    image_files: Any = None,
):
    """Chọn ảnh trực tiếp khi người dùng bấm một dòng trong danh sách ảnh dọc."""
    items = list(mini_paths or []) or extract_file_paths(image_files)
    if not items:
        return (gr.update(),) * 10
    idx = parse_vlist_click(payload, len(items))
    if idx is None:
        return (gr.update(),) * 10
    choices = make_indexed_choices(items)
    choice = choices[idx]
    active_orig, active_ed, tf, slider_val, crop_val, meta_html, status_html = on_mini_select_image(choice, items)
    return (
        items,
        gr.update(choices=choices, value=choice),
        active_orig,
        active_ed,
        tf,
        slider_val,
        crop_val,
        meta_html,
        status_html,
        render_create_vlist(items, selected_index=idx),
    )


def sync_create_images_gallery(image_files):
    """Tiện ích tương thích ngược cho gallery ảnh thu nhỏ tab Tạo bài."""
    paths = extract_file_paths(image_files)
    return gr.update(value=paths, visible=bool(paths))


def on_select_create_gallery_image(
    evt: gr.SelectData | None,
    mini_paths: list[str] | None,
    image_files: Any = None,
):
    """Tiện ích tương thích ngược: chọn ảnh theo sự kiện SelectData trong Mini Editor."""
    items = list(mini_paths or []) or extract_file_paths(image_files)
    if not items:
        return (gr.update(),) * 10
    raw_idx = getattr(evt, "index", 0) if evt is not None else 0
    if isinstance(raw_idx, (list, tuple)):
        idx = int(raw_idx[0]) if raw_idx else 0
    else:
        try:
            idx = int(raw_idx)
        except (TypeError, ValueError):
            idx = 0
    idx = max(0, min(idx, len(items) - 1))
    choices = make_indexed_choices(items)
    choice = choices[idx]
    active_orig, active_ed, tf, slider_val, crop_val, meta_html, status_html = on_mini_select_image(choice, items)
    return (
        gr.update(open=True),
        items,
        gr.update(choices=choices, value=choice),
        active_orig,
        active_ed,
        tf,
        slider_val,
        crop_val,
        meta_html,
        status_html,
    )


def build_tab_create(db_session=None) -> dict:
    """Build the create & publish tab."""
    site_names = site_service.list_site_names()
    template_choices = [template_service.DEFAULT_CHOICE] + template_service.list_template_names()

    # 1. Thanh tiêu đề tạo bài gọn nhẹ (luôn hiển thị phía trên)
    with gr.Row(equal_height=False, elem_classes=["wpa-filter-bar"]):
        product_input = gr.Textbox(
            label="Tên sản phẩm",
            placeholder="VD: Pa lăng cáp điện 1T x 12M",
            scale=4,
            min_width=220,
        )
        sites_selector = gr.CheckboxGroup(
            label="Website",
            choices=site_names,
            value=site_names,
            scale=4,
            min_width=220,
        )
        template_selector = gr.Dropdown(
            label="Mẫu prompt",
            choices=template_choices,
            value="(Mặc định)",
            scale=2,
            min_width=140,
        )
        randomize_checkbox = gr.Checkbox(
            label="Riêng từng site",
            value=True,
            scale=0,
            min_width=148,
        )
        create_btn = gr.Button(
            "Tạo bài viết",
            variant="primary",
            icon=icon_path("sparkles"),
            scale=0,
            elem_classes=["wpa-shortcut-submit"],
        )

    # 2. Ba sub-tab rộng toàn khung (cân bằng, không cuộn dài, không bóp hẹp editor)
    with gr.Tabs():
        with gr.TabItem("Nội dung & Xem trước"):
            with gr.Row(equal_height=False):
                with gr.Column(scale=4, min_width=320):
                    with gr.Row(equal_height=False):
                        preview_site_selector = gr.Dropdown(
                            label="Website xem trước",
                            choices=site_names,
                            value=site_names[0] if site_names else None,
                            interactive=True,
                            scale=3,
                            min_width=175,
                        )
                        status_box = gr.Textbox(
                            label="Trạng thái",
                            placeholder="Sẵn sàng",
                            lines=1,
                            max_lines=2,
                            interactive=False,
                            scale=2,
                            min_width=130,
                            elem_classes=["wpa-live-status"],
                        )

                    title_output = gr.Textbox(label="Tiêu đề", lines=1, interactive=True)
                    short_desc_editor = gr.Code(language="html", visible=False, interactive=True)
                    seo_panel = gr.HTML(value=EMPTY_SEO_PANEL, label="Điểm SEO")

                    with gr.Accordion("Ghi chú AI (URL tham khảo & thông số)", open=False):
                        extra_urls_input = gr.Textbox(
                            label="URL tham khảo", placeholder="Mỗi URL một dòng (nhập trước khi bấm Tạo bài viết)", lines=2,
                        )
                        user_notes_input = gr.Textbox(
                            label="Ghi chú / thông số",
                            placeholder="VD: lõi đồng 100%, bảo hành 24 tháng",
                            lines=3,
                        )
                        short_desc_note = gr.Textbox(
                            label="Ghi chú mô tả ngắn",
                            placeholder="Để trống = lấy bảng thông số",
                            lines=1,
                        )

                    with gr.Accordion("Danh mục & tag", open=True):
                        category_dropdown = gr.Dropdown(
                            label="Danh mục", choices=[], value=[], multiselect=True, interactive=True,
                        )
                        tags_input = gr.Textbox(
                            label="Tag", placeholder="quạt công nghiệp, quạt hút xưởng", lines=1,
                        )
                        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                            btn_ai_taxonomy = gr.Button(
                                "AI gợi ý",
                                variant="secondary",
                                size="sm",
                                scale=0,
                                icon=icon_path("sparkles"),
                            )
                            btn_sync_categories = gr.Button(
                                "Làm mới danh mục",
                                variant="secondary",
                                size="sm",
                                scale=0,
                                icon=icon_path("refresh"),
                            )
                        taxonomy_status = gr.Markdown(value="", elem_classes=["wpa-live-status"])

                with gr.Column(scale=8, min_width=460):
                    with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                        toggle_edit_btn = gr.Button(
                            "Xem / sửa HTML",
                            variant="secondary",
                            size="sm",
                            scale=0,
                            icon=icon_path("code"),
                        )
                        save_html_btn = gr.Button(
                            "Lưu HTML",
                            variant="primary",
                            size="sm",
                            scale=0,
                            visible=False,
                            icon=icon_path("save"),
                        )
                    edit_mode_state = gr.State(False)

                    preview_output = gr.HTML(
                        label="Nội dung bài",
                        value=EMPTY_EDITORIAL_PREVIEW_HTML,
                        visible=True,
                        max_height=560,
                    )
                    html_editor = gr.Code(label="Mã HTML", language="html", visible=False, interactive=True)

        with gr.TabItem("Ảnh & Chỉnh nhanh"):
            with gr.Row(equal_height=False):
                with gr.Column(scale=4, min_width=300):
                    image_input = gr.File(
                        label="Tải ảnh sản phẩm",
                        file_count="multiple",
                        file_types=["image"],
                        height=86,
                        elem_classes=["wpa-upload-paired"],
                    )
                    create_vlist_html = gr.HTML(value=render_create_vlist([]))
                    create_vlist_click = gr.Textbox(
                        elem_id=CREATE_VLIST_ELEM_ID,
                        elem_classes=["wpa-vlist-bridge"],
                        visible=True,
                        interactive=True,
                        container=False,
                        show_label=False,
                    )
                    create_images_gallery = gr.Gallery(
                        columns=4,
                        rows=1,
                        height=110,
                        object_fit="contain",
                        show_label=False,
                        allow_preview=False,
                        interactive=False,
                        visible=False,
                    )

                    with gr.Accordion("Xử lý khi đăng", open=False):
                        with gr.Row():
                            img_optimize_chk = gr.Checkbox(label="Nén WebP", value=True)
                            img_watermark_chk = gr.Checkbox(label="Watermark", value=True)
                            img_remove_bg_chk = gr.Checkbox(label="Tách nền", value=False)
                        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                            btn_preview_images = gr.Button(
                                "Xem thử ảnh",
                                variant="secondary",
                                size="sm",
                                scale=0,
                                icon=icon_path("eye"),
                            )
                        processed_images_gallery = gr.Gallery(
                            label="Ảnh sau xử lý", columns=4, rows=1, height=130, interactive=False,
                        )
                        img_process_summary = gr.Markdown("")

                with gr.Column(scale=8, min_width=520):
                    gr.HTML(section_header("Chỉnh ảnh nhanh", icon="sparkles"))
                    mini_editor = build_mini_editor(
                        mode="create",
                        layout="horizontal",
                        show_picker=True,
                        hide_picker=True,
                        slider_height=340,
                    )

        with gr.TabItem("Đăng & Hẹn giờ"):
            with gr.Row(equal_height=False):
                with gr.Column(scale=5, min_width=320):
                    gr.HTML(section_header("Giá & Trạng thái đăng", icon="send"))
                    with gr.Row(equal_height=False):
                        regular_price_input = gr.Textbox(label="Giá gốc", placeholder="5500000", lines=1)
                        sale_price_input = gr.Textbox(label="Giá khuyến mại", placeholder="Để trống nếu không giảm", lines=1)

                    post_type_selector = gr.Radio(
                        choices=["Sản phẩm WooCommerce", "Bài viết Blog"], value="Sản phẩm WooCommerce", visible=False,
                    )
                    post_status_selector = gr.Radio(
                        label="Trạng thái đăng",
                        choices=[("Nháp WP", "draft"), ("Công khai", "publish")],
                        value="draft",
                    )

                with gr.Column(scale=7, min_width=400):
                    gr.HTML(section_header("Hẹn giờ đăng", icon="calendar"))
                    schedule_mode = gr.Radio(
                        label="Chế độ", choices=["Cùng một giờ", "Mỗi website một giờ"], value="Cùng một giờ",
                    )
                    with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                        btn_quick_30m = gr.Button("+30 phút", variant="secondary", size="sm", scale=0)
                        btn_quick_1h = gr.Button("+1 giờ", variant="secondary", size="sm", scale=0)
                        btn_quick_2h = gr.Button("+2 giờ", variant="secondary", size="sm", scale=0)
                        btn_quick_tomorrow_8am = gr.Button("Mai 08:00", variant="secondary", size="sm", scale=0)
                        btn_quick_tomorrow_14pm = gr.Button("Mai 14:00", variant="secondary", size="sm", scale=0)
                        btn_quick_tomorrow_20pm = gr.Button("Mai 20:00", variant="secondary", size="sm", scale=0)
                    default_init_time = now_vn() + timedelta(hours=1)
                    schedule_datetime_picker = gr.DateTime(
                        label=f"Ngày giờ đăng ({TZ_LABEL})",
                        type="datetime",
                        timezone=TZ_NAME,
                        value=default_init_time,
                        include_time=True,
                    )
                    site_names_state = gr.State(site_names)
                    with gr.Group(visible=False) as site_times_box:
                        site_time_pickers = [
                            gr.DateTime(
                                label=f"{site_names[i]} ({TZ_LABEL})" if i < len(site_names) else "",
                                type="datetime", timezone=TZ_NAME,
                                value=default_init_time, include_time=True, visible=i < len(site_names),
                            )
                            for i in range(max(MAX_SITE_PICKERS, len(site_names)))
                        ]
                    schedule_time_preview = gr.Markdown(value=format_time_preview(default_init_time))
                    with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                        schedule_btn = gr.Button(
                            "Đặt lịch",
                            variant="primary",
                            size="sm",
                            scale=0,
                            icon=icon_path("calendar"),
                        )
                    schedule_result = gr.Markdown("", elem_classes=["wpa-live-status"])

    # 3. Vùng phản hồi luôn hiển thị trên mọi sub-tab (kết quả kiểm tra trùng / đăng bài / lưu kho)
    with gr.Column(elem_classes=["wpa-create-feedback"]):
        dup_result = gr.Markdown("")
        publish_result = gr.Markdown("")

    # 4. Thanh hành động dính đáy kèm tóm tắt chế độ đăng hiện tại
    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        save_draft_btn = gr.Button("Lưu vào kho", variant="secondary", icon=icon_path("save"), scale=0)
        publish_btn = gr.Button("Đăng lên website", variant="primary", icon=icon_path("send"), scale=0)
        check_dup_btn = gr.Button("Kiểm tra trùng", variant="secondary", icon=icon_path("search"), scale=0)
        publish_mode_pill = gr.HTML(
            value=format_publish_mode_pill("draft", site_names, ""),
        )

    for _mode_ctrl in (post_status_selector, sites_selector, regular_price_input):
        _mode_ctrl.change(
            fn=format_publish_mode_pill,
            inputs=[post_status_selector, sites_selector, regular_price_input],
            outputs=[publish_mode_pill],
        )

    quick_outputs = [schedule_datetime_picker, schedule_time_preview, *site_time_pickers]

    def _quick(preset):
        def run():
            target, preview = set_quick_schedule(preset)
            return (target, preview, *[target] * len(site_time_pickers))
        return run

    for btn, preset in (
        (btn_quick_30m, "30m"), (btn_quick_1h, "1h"), (btn_quick_2h, "2h"),
        (btn_quick_tomorrow_8am, "tomorrow_8am"), (btn_quick_tomorrow_14pm, "tomorrow_14pm"),
        (btn_quick_tomorrow_20pm, "tomorrow_20pm"),
    ):
        btn.click(fn=_quick(preset), outputs=quick_outputs)
    schedule_mode.change(
        fn=lambda m: (gr.update(visible=(m == "Cùng một giờ")), gr.update(visible=(m != "Cùng một giờ"))),
        inputs=[schedule_mode],
        outputs=[schedule_datetime_picker, site_times_box],
    ).then(
        fn=lambda: refresh_site_pickers(len(site_time_pickers)),
        outputs=[site_names_state, *site_time_pickers],
    )
    schedule_datetime_picker.change(
        fn=format_time_preview,
        inputs=[schedule_datetime_picker],
        outputs=[schedule_time_preview],
    )

    btn_preview_images.click(
        fn=handle_preview_processed_images,
        inputs=[
            image_input,
            preview_site_selector,
            img_optimize_chk,
            img_watermark_chk,
            img_remove_bg_chk,
        ],
        outputs=[
            processed_images_gallery,
            img_process_summary,
        ],
    )

    ev_img, ev_save_one, ev_save_all = wire_create_mini_editor(mini_editor, image_input)
    for ev in (ev_img, ev_save_one, ev_save_all):
        ev.then(
            fn=sync_create_vlist_from_picker,
            inputs=[mini_editor["picker"], mini_editor["paths_state"]],
            outputs=[create_vlist_html],
        )

    mini_editor["picker"].input(
        fn=sync_create_vlist_from_picker,
        inputs=[mini_editor["picker"], mini_editor["paths_state"]],
        outputs=[create_vlist_html],
    )

    create_vlist_click.change(
        fn=on_click_create_vlist,
        inputs=[create_vlist_click, mini_editor["paths_state"], image_input],
        outputs=[
            mini_editor["paths_state"],
            mini_editor["picker"],
            mini_editor["active_original_state"],
            mini_editor["active_edited_state"],
            mini_editor["transform_state"],
            mini_editor["slider"],
            mini_editor["crop_editor"],
            mini_editor["meta_html"],
            mini_editor["status_html"],
            create_vlist_html,
        ],
    ).then(
        fn=lambda orig: orig,
        inputs=[mini_editor["active_original_state"]],
        outputs=[mini_editor["source_original_state"]],
    )

    return {
        "product_input": product_input,
        "image_input": image_input,
        "create_images_gallery": create_images_gallery,
        "create_vlist_html": create_vlist_html,
        "create_vlist_click": create_vlist_click,
        "mini_editor": mini_editor,
        "extra_urls_input": extra_urls_input,
        "user_notes_input": user_notes_input,
        "short_desc_note": short_desc_note,
        "template_selector": template_selector,
        "sites_selector": sites_selector,
        "randomize_checkbox": randomize_checkbox,
        "create_btn": create_btn,
        "status_box": status_box,
        "preview_site_selector": preview_site_selector,
        "title_output": title_output,
        "short_desc_editor": short_desc_editor,
        "regular_price_input": regular_price_input,
        "sale_price_input": sale_price_input,
        "toggle_edit_btn": toggle_edit_btn,
        "edit_mode_state": edit_mode_state,
        "preview_output": preview_output,
        "seo_panel": seo_panel,
        "category_dropdown": category_dropdown,
        "tags_input": tags_input,
        "btn_ai_taxonomy": btn_ai_taxonomy,
        "btn_sync_categories": btn_sync_categories,
        "taxonomy_status": taxonomy_status,
        "html_editor": html_editor,
        "save_html_btn": save_html_btn,
        "post_type_selector": post_type_selector,
        "post_status_selector": post_status_selector,
        "save_draft_btn": save_draft_btn,
        "publish_btn": publish_btn,
        "check_dup_btn": check_dup_btn,
        "publish_mode_pill": publish_mode_pill,
        "dup_result": dup_result,
        "publish_result": publish_result,
        "schedule_datetime_picker": schedule_datetime_picker,
        "schedule_btn": schedule_btn,
        "schedule_mode": schedule_mode,
        "site_time_pickers": site_time_pickers,
        "site_names": site_names,
        "site_names_state": site_names_state,
        "schedule_result": schedule_result,
        "img_optimize_chk": img_optimize_chk,
        "img_watermark_chk": img_watermark_chk,
        "img_remove_bg_chk": img_remove_bg_chk,
        "btn_preview_images": btn_preview_images,
        "processed_images_gallery": processed_images_gallery,
        "img_process_summary": img_process_summary,
    }
