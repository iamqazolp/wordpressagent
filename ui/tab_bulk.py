from __future__ import annotations

import logging
import pandas as pd
import gradio as gr

from services import bulk as bulk_service
from services import templates as template_service
from services.errors import ServiceError
from ui.batch import PUBLISH, SCHEDULE, build_batch_controls, wire_batch
from ui.icons import icon_path, section_header

logger = logging.getLogger(__name__)

_RESULT_COLUMNS = ["STT", "Tên sản phẩm", "Trạng thái", "Website", "Link WP", "Chi tiết / Lỗi"]


def load_sites() -> list[str]:
    try:
        return bulk_service.list_site_names()
    except Exception as e:
        logger.error(f"Lỗi tải danh sách website: {e}")
        return []


def load_templates() -> list[str]:
    try:
        return [template_service.DEFAULT_CHOICE] + template_service.list_template_names()
    except Exception as e:
        logger.error(f"Lỗi tải danh sách template: {e}")
        return [template_service.DEFAULT_CHOICE]


def parse_csv_file(file) -> tuple:
    """Phân tích file CSV hoặc Excel (.xlsx, .xls)."""
    if not file:
        return pd.DataFrame(), [], "Lỗi: Vui lòng tải lên file CSV hoặc Excel."

    file_path = file.name if hasattr(file, "name") else str(file)
    try:
        products, file_type = bulk_service.parse_product_file(file_path)
    except ServiceError as e:
        return pd.DataFrame(), [], f"Lỗi: {e.message}"

    display_df = pd.DataFrame(products).rename(columns={
        "product_name": "Tên sản phẩm",
        "ref_urls": "URL tham khảo",
        "notes": "Ghi chú AI",
        "regular_price": "Giá gốc",
        "sale_price": "Giá KM",
    })
    return display_df, products, f"Đã tải {len(products)} sản phẩm từ file {file_type}."


def run_bulk_generate(
    parsed_products: list[dict],
    selected_sites: list[str],
    template_choice: str,
    randomize_enabled: bool,
    progress=gr.Progress(),
) -> tuple:
    """Tạo bài viết hàng loạt từ danh sách sản phẩm (chưa đăng)."""
    try:
        results_state = bulk_service.generate_and_save(
            parsed_products, selected_sites, template_choice, randomize_enabled,
            progress=lambda val, desc: progress(val, desc=desc),
        )
    except ServiceError as e:
        return [], pd.DataFrame(), f"Lỗi: {e.message}"

    rows = []
    for item in results_state:
        if item["status"] == "success":
            for s_name, post_id in item.get("saved", ()):
                rows.append([len(rows) + 1, item["product_name"], "Đã lưu", s_name, "-", f"Kho bài #{post_id}"])
        else:
            rows.append([len(rows) + 1, item["product_name"], "Lỗi tạo bài", "-", "-", item["error"]])

    df_res = pd.DataFrame(rows, columns=_RESULT_COLUMNS)
    ok = sum(1 for i in results_state if i["status"] == "success")
    msg = f"Đã tạo và lưu {ok}/{len(parsed_products)} sản phẩm vào kho."
    return results_state, df_res, msg


def run_bulk_generate_and_publish(
    parsed_products: list[dict],
    selected_sites: list[str],
    template_choice: str,
    randomize_enabled: bool,
    post_type: str,
    post_status: str,
    progress=gr.Progress(),
) -> tuple:
    """Tạo và đăng bài viết hàng loạt."""
    try:
        outcome = bulk_service.generate_and_publish(
            parsed_products, selected_sites, template_choice, randomize_enabled, post_type, post_status,
            progress=lambda val, desc: progress(val, desc=desc),
        )
    except ServiceError as e:
        return pd.DataFrame(), f"Lỗi: {e.message}"

    rows = []
    for r in outcome:
        if r.kind == "create_failed":
            rows.append([len(rows) + 1, r.product_name, "Lỗi tạo bài", "-", "-", r.detail])
        elif r.kind == "published":
            rows.append([len(rows) + 1, r.product_name, f"Đã đăng ({r.wp_status})", r.site_name, r.url, ""])
        else:
            rows.append([len(rows) + 1, r.product_name, "Lỗi đăng", r.site_name, r.url, r.detail])

    df_res = pd.DataFrame(rows, columns=_RESULT_COLUMNS)
    return df_res, f"Hoàn tất tạo và đăng {len(parsed_products)} sản phẩm."


def _batch_choices(results_state) -> list[str]:
    return [
        f"#{post_id} · {item['product_name']} · {site}"
        for item in results_state if item.get("status") == "success"
        for site, post_id in item.get("saved", ())
    ]


def generate_and_offer(parsed_products, selected_sites, template_choice, randomize_enabled, progress=gr.Progress()):
    """Tạo bài hàng loạt và nạp danh sách bài vừa tạo vào ô chọn."""
    results_state, df_res, msg = run_bulk_generate(
        parsed_products, selected_sites, template_choice, randomize_enabled, progress=progress,
    )
    choices = _batch_choices(results_state)
    return results_state, df_res, msg, gr.update(choices=choices, value=choices), ""


def build_tab_bulk() -> dict:
    """Dựng giao diện tab Hàng loạt (2 cột gọn + thanh thao tác dính ở đáy)."""
    with gr.Row(equal_height=False):
        with gr.Column(scale=5, min_width=340):
            file_input = gr.File(
                label="File CSV / Excel",
                file_types=[".csv", ".xlsx", ".xls"],
                file_count="single",
                height=86,
            )
            gr.Markdown("`product_name` · `ref_urls` · `notes` · `regular_price` · `sale_price`")
            sites_selector = gr.CheckboxGroup(label="Website", choices=load_sites(), value=load_sites())
            with gr.Row(equal_height=False):
                template_selector = gr.Dropdown(
                    label="Mẫu prompt", choices=load_templates(), value="(Mặc định)", scale=2, min_width=150,
                )
                randomize_chk = gr.Checkbox(label="Riêng từng site", value=True, scale=0, min_width=130)
            post_type_radio = gr.Radio(
                choices=["Sản phẩm WooCommerce", "Bài viết Blog"], value="Sản phẩm WooCommerce", visible=False,
            )

        with gr.Column(scale=7, min_width=460):
            parse_status = gr.Markdown("")
            preview_df = gr.Dataframe(label="Dữ liệu đọc được", interactive=False, wrap=False, max_height=180)
            parsed_state = gr.State([])
            results_df = gr.Dataframe(
                label="Bài đã tạo",
                headers=_RESULT_COLUMNS,
                interactive=False,
                wrap=False,
                max_height=180,
            )
            results_state = gr.State([])

            gr.HTML(section_header("Đăng / Hẹn giờ bài đã tạo", icon="send"))
            batch_pick = gr.CheckboxGroup(label="Chọn bài", choices=[], value=[])
            batch = build_batch_controls((PUBLISH, SCHEDULE))
            post_status_radio = batch["status"]
            batch_result = batch["result"]
            batch_btn = batch["button"]

    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        parse_btn = gr.Button("Đọc file", variant="secondary", scale=0, icon=icon_path("file-text"))
        gen_btn = gr.Button("Tạo bài hàng loạt", variant="primary", scale=0, icon=icon_path("sparkles"))
        status_area = gr.Markdown("")

    parse_btn.click(
        fn=parse_csv_file,
        inputs=[file_input],
        outputs=[preview_df, parsed_state, parse_status],
    )

    gen_btn.click(
        fn=generate_and_offer,
        inputs=[parsed_state, sites_selector, template_selector, randomize_chk],
        outputs=[results_state, results_df, status_area, batch_pick, batch_result],
        show_progress=True,
    )

    wire_batch(batch, batch_pick)

    return {
        "file_input": file_input,
        "parse_btn": parse_btn,
        "preview_df": preview_df,
        "parsed_state": parsed_state,
        "sites_selector": sites_selector,
        "template_selector": template_selector,
        "randomize_chk": randomize_chk,
        "post_type_radio": post_type_radio,
        "post_status_radio": post_status_radio,
        "gen_btn": gen_btn,
        "batch_pick": batch_pick,
        "batch_btn": batch_btn,
        "results_df": results_df,
        "results_state": results_state,
        "status_area": status_area,
    }
