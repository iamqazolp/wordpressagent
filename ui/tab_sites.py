from __future__ import annotations

import logging
import gradio as gr

from core.image_processor import WATERMARK_POSITIONS
from services import sites as site_service
from services.errors import ServiceError
from ui.icons import icon_path, section_header

logger = logging.getLogger(__name__)

NEW_SITE_CHOICE = "Thêm website mới"


def get_sites_table_md() -> str:
    """Trả về bảng Markdown danh sách website và trạng thái Watermark."""
    sites = site_service.list_sites_overview()
    if not sites:
        return "Chưa có website nào."

    md = "| Website | URL | WC Key | App Pass | Watermark |\n"
    md += "| :--- | :--- | :--- | :--- | :--- |\n"
    for site in sites:
        ck_masked = site.client_key_preview + "..." if site.client_key_preview else "Chưa có"
        has_wp = "Đã cấu hình" if site.has_wp_credentials else "Chưa có"
        if site.watermark_path:
            wm_pos_lbl = WATERMARK_POSITIONS.get(site.watermark_position, "Dưới phải")
            wm_status = f"Có logo ({wm_pos_lbl})"
        else:
            wm_status = "Chưa có"
        md += f"| **{site.name}** | {site.url} | `{ck_masked}` | {has_wp} | {wm_status} |\n"
    return md


def on_select_site_for_edit(selected_choice: str):
    """Khi chọn 1 website trong dropdown để xem hoặc sửa."""
    if not selected_choice or selected_choice == NEW_SITE_CHOICE:
        return "", "", "", "", "", "", "bottom-right", 0.7, None, None, "Nhập thông tin để thêm website mới."

    config = site_service.get_site_config(selected_choice)
    if not config:
        return "", "", "", "", "", "", "bottom-right", 0.7, None, None, "Không tìm thấy dữ liệu website."

    return (
        config.get("name", ""),
        config.get("url", ""),
        config.get("client_key", ""),
        config.get("client_secret", ""),
        config.get("wp_user", ""),
        config.get("wp_app_password", ""),
        config.get("watermark_position", "bottom-right") or "bottom-right",
        float(config.get("watermark_opacity", 0.7) or 0.7),
        site_service.get_watermark_preview(selected_choice),
        None,
        f"Đang xem: {selected_choice}",
    )


def handle_save_site(
    name: str,
    url: str,
    client_key: str,
    client_secret: str,
    wp_user: str,
    wp_app_password: str,
    watermark_file,
    watermark_pos: str,
    watermark_opacity: float,
    edit_dropdown_value: str,
):
    """Lưu thêm mới hoặc cập nhật website vào CSDL."""
    name = (name or "").strip()
    url = (url or "").strip()

    if not name or not url:
        return (
            "Lỗi: Nhập tên website và URL.",
            get_sites_table_md(),
            gr.update(),
            gr.update(),
            gr.update(),
            gr.update(),
        )

    wm_source = None
    if watermark_file:
        wm_source = watermark_file.name if hasattr(watermark_file, "name") else str(watermark_file)
    current = None if (not edit_dropdown_value or edit_dropdown_value == NEW_SITE_CHOICE) else edit_dropdown_value

    try:
        _, created = site_service.save_site(
            name, url, client_key, client_secret, wp_user, wp_app_password,
            wm_source, watermark_pos, watermark_opacity, current,
        )
        ok = True
        msg = f"Đã thêm website: {name}" if created else f"Đã cập nhật website: {name}"
    except ServiceError as e:
        ok = False
        msg = f"Lỗi: {e.message}"

    site_names = site_service.list_site_names()
    shown = name if ok else edit_dropdown_value
    return (
        msg,
        get_sites_table_md(),
        gr.update(choices=[NEW_SITE_CHOICE] + site_names, value=shown),
        gr.update(choices=site_names, value=site_names),
        site_service.get_watermark_preview(shown) if shown else None,
        None,
    )


def handle_delete_site(edit_dropdown_value: str):
    """Xóa website được chọn khỏi CSDL."""
    if not edit_dropdown_value or edit_dropdown_value == NEW_SITE_CHOICE:
        return (
            "Lỗi: Vui lòng chọn website cần xóa.",
            get_sites_table_md(),
            gr.update(),
            gr.update(),
            None,
        )

    try:
        site_service.delete_site(edit_dropdown_value)
        msg = f"Đã xóa website: {edit_dropdown_value}"
    except ServiceError as e:
        msg = f"Lỗi: {e.message}"

    site_names = site_service.list_site_names()
    return (
        msg,
        get_sites_table_md(),
        gr.update(choices=[NEW_SITE_CHOICE] + site_names, value=NEW_SITE_CHOICE),
        gr.update(choices=site_names, value=site_names),
        None,
    )


def handle_clear_watermark(edit_dropdown_value: str):
    """Xóa logo watermark của website đang chọn."""
    if not edit_dropdown_value or edit_dropdown_value == NEW_SITE_CHOICE:
        return "Lỗi: Vui lòng chọn website cần xóa watermark.", None, get_sites_table_md()
    try:
        site_service.clear_watermark(edit_dropdown_value)
    except ServiceError as e:
        return f"Lỗi: {e.message}", None, get_sites_table_md()
    return f"Đã xóa watermark của '{edit_dropdown_value}'.", None, get_sites_table_md()


def handle_test_connection_ui(url: str, client_key: str, client_secret: str, wp_user: str, wp_pass: str):
    """Kiểm tra kết nối trực tiếp với thông tin đang nhập."""
    try:
        res = site_service.test_connection(url, client_key, client_secret, wp_user, wp_pass)
    except ServiceError as e:
        return f"Lỗi: {e.message}"

    if res.wp_configured:
        if res.wp_ok:
            wp_info = f"\nWordPress App Password: OK (user: {wp_user})"
        else:
            wp_info = "\nWordPress App Password: Lỗi xác thực"
    else:
        wp_info = "\nChưa có Application Password (cần để tải ảnh và bài viết)."

    if res.wc_ok:
        return f"Kết nối WooCommerce thành công tới {url}.{wp_info}"
    return f"Lỗi: Không thể kết nối WooCommerce tới {url}.{wp_info}"


def build_tab_sites(db_session=None) -> dict:
    """Build the site management tab (2-column split: overview/selector left, config/watermark right, sticky action bar)."""
    site_names = site_service.list_site_names()
    dropdown_init_choices = [NEW_SITE_CHOICE] + site_names

    with gr.Row(equal_height=False):
        with gr.Column(scale=6, min_width=440):
            site_select_edit = gr.Dropdown(
                label="Chọn website để sửa",
                choices=dropdown_init_choices,
                value=NEW_SITE_CHOICE,
                interactive=True,
            )
            sites_table_view = gr.Markdown(value=get_sites_table_md())

        with gr.Column(scale=6, min_width=440):
            with gr.Row(equal_height=False):
                input_site_name = gr.Textbox(
                    label="Tên website",
                    placeholder="khodentrangtri.com",
                )
                input_site_url = gr.Textbox(
                    label="URL",
                    placeholder="https://khodentrangtri.com",
                )

            with gr.Row(equal_height=False):
                input_client_key = gr.Textbox(
                    label="WooCommerce Key",
                    placeholder="ck_...",
                    info="WooCommerce → Cài đặt → Nâng cao → REST API",
                )
                input_client_secret = gr.Textbox(
                    label="WooCommerce Secret",
                    placeholder="cs_...",
                    type="password",
                    info="Khóa bí mật đi kèm Consumer Key",
                )

            with gr.Row(equal_height=False):
                input_wp_user = gr.Textbox(
                    label="WP Username",
                    placeholder="admin",
                    info="Tên đăng nhập quản trị WordPress",
                )
                input_wp_pass = gr.Textbox(
                    label="WP App Password",
                    placeholder="xxxx xxxx xxxx xxxx",
                    type="password",
                    info="Thành viên → Hồ sơ → Mật khẩu ứng dụng",
                )

            with gr.Accordion("Watermark logo (tùy chọn)", open=False):
                with gr.Row(equal_height=False):
                    with gr.Column(scale=1, min_width=200):
                        input_watermark_file = gr.File(
                            label="Logo (PNG / WebP)",
                            file_types=["image"],
                            type="filepath",
                            height=86,
                        )
                        with gr.Row(equal_height=False, elem_classes=["wpa-toolbar-row"]):
                            btn_clear_watermark = gr.Button(
                                "Xóa logo",
                                variant="secondary",
                                size="sm",
                                scale=0,
                                icon=icon_path("trash"),
                            )

                    with gr.Column(scale=1, min_width=200):
                        input_watermark_pos = gr.Dropdown(
                            label="Vị trí",
                            choices=[
                                ("Dưới phải (Mặc định)", "bottom-right"),
                                ("Dưới trái", "bottom-left"),
                                ("Trên phải", "top-right"),
                                ("Trên trái", "top-left"),
                                ("Chính giữa", "center"),
                            ],
                            value="bottom-right",
                        )
                        input_watermark_opacity = gr.Slider(
                            label="Độ mờ",
                            minimum=0.1,
                            maximum=1.0,
                            value=0.7,
                            step=0.05,
                        )
                        current_watermark_preview = gr.Image(
                            label="Logo hiện tại",
                            interactive=False,
                            height=76,
                            visible=False,
                        )

    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        btn_test_site = gr.Button("Kiểm tra kết nối", variant="secondary", scale=0, icon=icon_path("plug"))
        btn_save_site = gr.Button(
            "Lưu cấu hình",
            variant="primary",
            scale=0,
            icon=icon_path("save"),
            elem_classes=["wpa-shortcut-submit"],
        )
        btn_delete_site = gr.Button("Xóa website", variant="stop", scale=0, icon=icon_path("trash"))
        with gr.Row(visible=False, elem_classes=["wpa-confirm-inline"]) as confirm_delete_site_row:
            confirm_delete_site_label = gr.HTML('<span class="wpa-confirm-label">Xác nhận xóa website?</span>')
            btn_confirm_delete_site = gr.Button(
                "Xác nhận xóa",
                variant="stop",
                size="sm",
                scale=0,
                icon=icon_path("check"),
            )
            btn_cancel_delete_site = gr.Button(
                "Hủy",
                variant="secondary",
                size="sm",
                scale=0,
                icon=icon_path("x"),
                elem_classes=["wpa-confirm-cancel"],
            )
        manage_status = gr.Textbox(
            label="Trạng thái",
            show_label=False,
            placeholder="Sẵn sàng",
            lines=1,
            max_lines=2,
            interactive=False,
            scale=1,
            elem_classes=["wpa-inline-status", "wpa-live-status"],
        )

    def _on_request_delete_site(selected_site: str):
        if not selected_site or selected_site == NEW_SITE_CHOICE:
            return (
                gr.update(visible=True),
                gr.update(visible=False),
                gr.update(),
                "Lỗi: Vui lòng chọn website cần xóa.",
            )
        from html import escape as _esc
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            f'<span class="wpa-confirm-label">Xóa website "{_esc(selected_site)}"?</span>',
            f"Bấm 'Xác nhận xóa' để xóa vĩnh viễn cấu hình của {selected_site}.",
        )

    def _on_cancel_delete_site():
        return gr.update(visible=True), gr.update(visible=False), "Đã hủy xóa website."

    btn_delete_site.click(
        fn=_on_request_delete_site,
        inputs=[site_select_edit],
        outputs=[btn_delete_site, confirm_delete_site_row, confirm_delete_site_label, manage_status],
    )
    btn_cancel_delete_site.click(
        fn=_on_cancel_delete_site,
        inputs=[],
        outputs=[btn_delete_site, confirm_delete_site_row, manage_status],
    )

    return {
        "sites_table_view": sites_table_view,
        "site_select_edit": site_select_edit,
        "input_site_name": input_site_name,
        "input_site_url": input_site_url,
        "input_client_key": input_client_key,
        "input_client_secret": input_client_secret,
        "input_wp_user": input_wp_user,
        "input_wp_pass": input_wp_pass,
        "input_watermark_file": input_watermark_file,
        "input_watermark_pos": input_watermark_pos,
        "input_watermark_opacity": input_watermark_opacity,
        "current_watermark_preview": current_watermark_preview,
        "btn_clear_watermark": btn_clear_watermark,
        "btn_save_site": btn_save_site,
        "btn_delete_site": btn_delete_site,
        "btn_confirm_delete_site": btn_confirm_delete_site,
        "btn_cancel_delete_site": btn_cancel_delete_site,
        "confirm_delete_site_row": confirm_delete_site_row,
        "btn_test_site": btn_test_site,
        "manage_status": manage_status,
    }
