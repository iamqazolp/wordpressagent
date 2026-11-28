"""
ui/sync_panel.py — giao diện đồng bộ WordPress: kiểm tra bài trùng, liên kết, làm mới trạng thái, thùng rác.
"""
from __future__ import annotations

import logging
from collections.abc import Callable

import gradio as gr

from services import sync as sync_service
from services.errors import ServiceError
from ui.common import extract_id_from_choice
from ui.icons import icon_path

logger = logging.getLogger(__name__)

NO_POST_MSG = "Chưa chọn bài viết trong kho."
_STATUS_VN = {"publish": "Đã đăng", "draft": "Nháp", "pending": "Chờ duyệt", "private": "Riêng tư", "future": "Hẹn giờ"}


def format_duplicates(results: list[sync_service.DuplicateResult]) -> str:
    """Markdown báo cáo trùng cho từng website (chỉ cảnh báo, không chặn đăng)."""
    if not results:
        return "Chưa có bài viết để kiểm tra."
    blocks: list[str] = []
    for r in results:
        if r.error:
            blocks.append(f"#### {r.site_name}\nLỗi kiểm tra: {r.error}")
        elif not r.matches:
            blocks.append(f"#### {r.site_name}\nKhông có bài trùng tên.")
        else:
            lines = [f"#### {r.site_name}\nTìm thấy **{len(r.matches)}** bài tương tự:"]
            for m in r.matches:
                link = f"[{m.title}]({m.url})" if m.url else m.title
                local = f" · kho #{m.local_post_id}" if m.local_post_id else ""
                lines.append(
                    f"- {link} — WP ID `{m.wp_id}` · {_STATUS_VN.get(m.status, m.status)} · {int(m.similarity * 100)}%{local}"
                )
            blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def check_duplicates_for_articles(articles_state, post_type) -> str:
    """Kiểm tra trùng cho bài đang soạn trên từng website đã chọn."""
    if not articles_state:
        gr.Warning("Chưa có bài viết. Hãy tạo bài viết trước khi kiểm tra trùng.")
        return "Chưa có bài viết. Tạo bài trước."
    try:
        return format_duplicates(sync_service.check_articles(articles_state, post_type))
    except Exception as e:  # noqa: BLE001
        logger.exception("Lỗi kiểm tra bài trùng")
        return f"Lỗi: {e}"


def check_duplicates_for_history(choice: str) -> str:
    post_id = extract_id_from_choice(choice)
    if not post_id:
        return NO_POST_MSG
    try:
        return format_duplicates([sync_service.check_saved_post(post_id)])
    except ServiceError as e:
        return f"Lỗi: {e.message}"
    except Exception as e:  # noqa: BLE001
        logger.exception("Lỗi kiểm tra bài trùng")
        return f"Lỗi: {e}"


def link_history_post(choice: str, wp_id_text: str) -> str:
    post_id = extract_id_from_choice(choice)
    if not post_id:
        return NO_POST_MSG
    try:
        wp_id = int(str(wp_id_text or "").strip().lstrip("#"))
    except ValueError:
        return "WP ID phải là số nguyên."
    try:
        status = sync_service.link_remote(post_id, wp_id)
    except ServiceError as e:
        return f"Lỗi: {e.message}"
    except Exception as e:  # noqa: BLE001
        logger.exception("Lỗi liên kết bài WP")
        return f"Lỗi: {e}"
    return f"Đã liên kết bài #{post_id} với WP ID `{wp_id}` ({status})."


def refresh_statuses_ui(site_filter: str) -> str:
    site = None if (not site_filter or site_filter == "Tất cả") else site_filter
    try:
        rep = sync_service.refresh_statuses(site)
    except ServiceError as e:
        return f"Lỗi: {e.message}"
    except Exception as e:  # noqa: BLE001
        logger.exception("Lỗi làm mới trạng thái")
        return f"Lỗi: {e}"
    if rep.checked == 0 and not rep.errors:
        return "Chưa có bài đã đăng để kiểm tra."
    lines = [f"Đã kiểm tra **{rep.checked}** bài trên WordPress."]
    if rep.changes:
        lines.append(f"**{len(rep.changes)} bài đổi trạng thái:**")
        lines += [f"- #{c.post_id}: `{c.old}` -> `{c.new}`" for c in rep.changes]
    else:
        lines.append("Không có thay đổi.")
    if rep.errors:
        lines.append("Lỗi:\n" + "\n".join(f"- {e}" for e in rep.errors))
    return "\n".join(lines)


def trash_history_post(choice: str, confirmed: bool):
    """Trả (markdown, ô xác nhận về False)."""
    post_id = extract_id_from_choice(choice)
    if not post_id:
        return NO_POST_MSG, False
    try:
        return str(sync_service.trash_post(post_id, bool(confirmed))), False
    except ServiceError as e:
        return f"Lỗi: {e.message}", False
    except Exception as e:  # noqa: BLE001
        logger.exception("Lỗi chuyển bài vào thùng rác")
        return f"Lỗi: {e}", False


def build_history_sync(
    post_selector, site_filter, status_filter, history_table, refresh_table: Callable
) -> dict:
    """Dựng khu đồng bộ WordPress trong tab Kho bài viết."""
    with gr.Accordion("Đồng bộ WordPress", open=False):
        with gr.Row():
            check_btn = gr.Button("Kiểm tra trùng", size="sm", icon=icon_path("search"))
            refresh_btn = gr.Button("Làm mới trạng thái", size="sm", icon=icon_path("refresh"))
        with gr.Row():
            link_id = gr.Textbox(label="WP ID", placeholder="VD: 20925", scale=2)
            link_btn = gr.Button("Liên kết WP", size="sm", scale=1, icon=icon_path("link"))
        with gr.Row():
            trash_confirm = gr.Checkbox(label="Xác nhận đưa vào thùng rác WP", value=False, scale=2)
            trash_btn = gr.Button("Chuyển thùng rác WP", variant="stop", size="sm", scale=1, icon=icon_path("trash"))
        result = gr.Markdown("")

    _refresh = dict(fn=refresh_table, inputs=[site_filter, status_filter], outputs=[history_table])
    check_btn.click(fn=check_duplicates_for_history, inputs=[post_selector], outputs=[result])
    refresh_btn.click(fn=refresh_statuses_ui, inputs=[site_filter], outputs=[result]).then(**_refresh)
    link_btn.click(fn=link_history_post, inputs=[post_selector, link_id], outputs=[result]).then(**_refresh)
    trash_btn.click(fn=trash_history_post, inputs=[post_selector, trash_confirm], outputs=[result, trash_confirm]).then(**_refresh)
    return {"result": result, "check_btn": check_btn, "link_btn": link_btn, "trash_btn": trash_btn, "trash_confirm": trash_confirm}
