from __future__ import annotations

import gradio as gr

from services import templates as template_service
from services.errors import ServiceError
from ui.icons import icon_path

NEW_TEMPLATE_CHOICE = "Tạo mới"
CATEGORIES = ["industrial", "electronics", "general", "fashion", "custom"]
CATEGORY_CHOICES = [
    ("Công nghiệp", "industrial"),
    ("Điện tử", "electronics"),
    ("Chung", "general"),
    ("Thời trang", "fashion"),
    ("Tùy chỉnh", "custom"),
]
_TEMPLATE_VARS = ("{product_name}", "{site_name}", "{reference_articles}", "{image_count}", "{user_notes}")


def _get_template_choices() -> list[str]:
    """Return list of template names for dropdown, with NEW_TEMPLATE_CHOICE first."""
    return [NEW_TEMPLATE_CHOICE] + template_service.list_template_names()


def _create_tab_choices(choices: list[str]) -> list[str]:
    return ["(Mặc định)"] + [c for c in choices if c != NEW_TEMPLATE_CHOICE]


def _error(msg: str) -> tuple:
    return (f"Lỗi: {msg}", gr.Dropdown(), gr.Dropdown(), gr.Dropdown())


def on_select_template(selected_choice: str) -> tuple:
    """Populate form fields when user selects a template."""
    if not selected_choice or selected_choice == NEW_TEMPLATE_CHOICE:
        return ("", "general", "", False, "")

    template = template_service.get_template(selected_choice)
    if not template:
        return ("", "general", "", False, "Lỗi: Không tìm thấy template.")
    return (template.name, template.category, template.content, template.is_default, "")


def handle_save_template(name: str, category: str, content: str, is_default: bool, current_selection: str) -> tuple:
    """Save (create or update) template."""
    current = None if (not current_selection or current_selection == NEW_TEMPLATE_CHOICE) else current_selection
    try:
        _, created = template_service.save_template(name, category, content, is_default, current)
    except ServiceError as e:
        return _error(e.message)

    msg = "Đã tạo template." if created else "Đã cập nhật template."
    choices = _get_template_choices()
    return (
        msg,
        gr.Dropdown(choices=choices, value=name),
        name,
        gr.Dropdown(choices=_create_tab_choices(choices)),
    )


def handle_delete_template(current_selection: str) -> tuple:
    """Delete the selected template."""
    if not current_selection or current_selection == NEW_TEMPLATE_CHOICE:
        return _error("Vui lòng chọn một template để xóa.")
    try:
        template_service.delete_template(current_selection)
    except ServiceError as e:
        return _error(e.message)

    choices = _get_template_choices()
    return (
        "Đã xóa template.",
        gr.Dropdown(choices=choices, value=NEW_TEMPLATE_CHOICE),
        NEW_TEMPLATE_CHOICE,
        gr.Dropdown(choices=_create_tab_choices(choices)),
    )


def _var_pills_html() -> str:
    pills = "".join(f'<code class="wpa-var-pill">{v}</code>' for v in _TEMPLATE_VARS)
    return f'<div class="wpa-var-pills"><span>Biến hỗ trợ:</span>{pills}</div>'


def build_tab_templates() -> dict:
    """Build the template management tab (2-column split: metadata left, editor right, sticky action bar)."""
    with gr.Row(equal_height=False):
        with gr.Column(scale=4, min_width=280):
            template_selector = gr.Dropdown(
                label="Template",
                choices=_get_template_choices(),
                value=NEW_TEMPLATE_CHOICE,
                interactive=True,
            )
            input_name = gr.Textbox(label="Tên template", lines=1)
            input_category = gr.Dropdown(
                label="Danh mục",
                choices=CATEGORY_CHOICES,
                value="general",
                interactive=True,
            )
            input_is_default = gr.Checkbox(label="Đặt làm mặc định", value=False)

        with gr.Column(scale=8, min_width=480):
            input_content = gr.Code(
                label="Nội dung template",
                language="markdown",
                lines=18,
                elem_classes=["wpa-template-code"],
            )
            gr.HTML(_var_pills_html())

    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        btn_save = gr.Button(
            "Lưu",
            variant="primary",
            scale=0,
            icon=icon_path("save"),
            elem_classes=["wpa-shortcut-submit"],
        )
        btn_delete = gr.Button("Xóa", variant="stop", scale=0, icon=icon_path("trash"))
        with gr.Row(visible=False, elem_classes=["wpa-confirm-inline"]) as confirm_delete_row:
            confirm_delete_label = gr.HTML('<span class="wpa-confirm-label">Xác nhận xóa template?</span>')
            btn_confirm_delete = gr.Button("Xác nhận xóa", variant="stop", size="sm", scale=0, icon=icon_path("check"))
            btn_cancel_delete = gr.Button(
                "Hủy",
                variant="secondary",
                size="sm",
                scale=0,
                icon=icon_path("x"),
                elem_classes=["wpa-confirm-cancel"],
            )
        status_output = gr.Textbox(
            label="Trạng thái",
            show_label=False,
            placeholder="Sẵn sàng",
            interactive=False,
            lines=1,
            max_lines=1,
            scale=1,
            elem_classes=["wpa-inline-status", "wpa-live-status"],
        )

    def _on_request_delete_tpl(selected_tpl: str):
        if not selected_tpl or selected_tpl == NEW_TEMPLATE_CHOICE:
            return (
                gr.update(visible=True),
                gr.update(visible=False),
                gr.update(),
                "Lỗi: Vui lòng chọn một template để xóa.",
            )
        from html import escape as _esc
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            f'<span class="wpa-confirm-label">Xóa template "{_esc(selected_tpl)}"?</span>',
            f"Bấm 'Xác nhận xóa' để xóa template {selected_tpl}.",
        )

    def _on_cancel_delete_tpl():
        return gr.update(visible=True), gr.update(visible=False), "Đã hủy xóa template."

    btn_delete.click(
        fn=_on_request_delete_tpl,
        inputs=[template_selector],
        outputs=[btn_delete, confirm_delete_row, confirm_delete_label, status_output],
    )
    btn_cancel_delete.click(
        fn=_on_cancel_delete_tpl,
        inputs=[],
        outputs=[btn_delete, confirm_delete_row, status_output],
    )

    template_selector.change(
        fn=on_select_template,
        inputs=[template_selector],
        outputs=[input_name, input_category, input_content, input_is_default, status_output],
    )

    return {
        "template_selector": template_selector,
        "input_name": input_name,
        "input_category": input_category,
        "input_content": input_content,
        "input_is_default": input_is_default,
        "btn_save": btn_save,
        "btn_delete": btn_delete,
        "btn_confirm_delete": btn_confirm_delete,
        "btn_cancel_delete": btn_cancel_delete,
        "confirm_delete_row": confirm_delete_row,
        "status_output": status_output,
    }
