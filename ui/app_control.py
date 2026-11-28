"""ui/app_control.py — nut Tat ung dung o dau trang (xac nhan 2 buoc, chi hoat dong cuc bo)."""
from __future__ import annotations

import gradio as gr

from services import system as system_service
from ui.icons import icon_path

_OFF_MSG = "Ứng dụng đang tắt. Bạn có thể đóng tab trình duyệt này."
_REMOTE_MSG = "Chỉ tắt được ứng dụng từ máy cục bộ."


def on_request_shutdown():
    """Hiện khung xác nhận tắt."""
    return gr.update(visible=False), gr.update(visible=True)


def on_cancel_shutdown():
    return gr.update(visible=True), gr.update(visible=False), ""


def on_confirm_shutdown(request: gr.Request | None = None):
    """Kiểm tra yêu cầu cục bộ rồi hẹn tắt tiến trình."""
    host = getattr(getattr(request, "client", None), "host", None)
    headers = getattr(request, "headers", None)
    if not system_service.is_local_request(host, headers):
        return gr.update(visible=True), gr.update(visible=False), _REMOTE_MSG
    system_service.schedule_shutdown()
    return gr.update(visible=False), gr.update(visible=False), _OFF_MSG


def _on_cancel_ui():
    off_u, confirm_u, _ = on_cancel_shutdown()
    return off_u, confirm_u, gr.update(value="", visible=False)


def _on_confirm_ui(request: gr.Request | None = None):
    off_u, confirm_u, msg = on_confirm_shutdown(request)
    return off_u, confirm_u, gr.update(value=msg, visible=bool(msg))


def build_app_control() -> dict:
    """Dựng cụm nút tắt ứng dụng một dòng gọn sắc nét trên thanh tiêu đề tối."""
    with gr.Row(equal_height=True, elem_classes=["wpa-shutdown-row"]):
        off_btn = gr.Button(
            "Tắt ứng dụng",
            variant="stop",
            size="sm",
            scale=0,
            min_width=136,
            icon=icon_path("power"),
        )
        with gr.Row(visible=False, elem_classes=["wpa-shutdown-row"]) as confirm_row:
            yes_btn = gr.Button(
                "Xác nhận tắt",
                variant="stop",
                size="sm",
                scale=0,
                min_width=124,
                icon=icon_path("check"),
            )
            no_btn = gr.Button(
                "Hủy",
                variant="secondary",
                size="sm",
                scale=0,
                min_width=76,
                icon=icon_path("x"),
                elem_classes=["wpa-confirm-cancel"],
            )
    off_msg = gr.Markdown("", visible=False)

    off_btn.click(on_request_shutdown, inputs=[], outputs=[off_btn, confirm_row])
    no_btn.click(_on_cancel_ui, inputs=[], outputs=[off_btn, confirm_row, off_msg])
    yes_btn.click(_on_confirm_ui, inputs=[], outputs=[off_btn, confirm_row, off_msg])
    return {"off_btn": off_btn, "confirm_row": confirm_row, "yes_btn": yes_btn, "no_btn": no_btn, "off_msg": off_msg}
