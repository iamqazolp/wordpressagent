from __future__ import annotations

import logging
import re
from html import escape
import pandas as pd
import gradio as gr

from services import schedules as sched_svc
from services.errors import ServiceError
from ui import taxonomy_records as tr
from ui.icons import icon_path, section_header, status_badge

logger = logging.getLogger(__name__)

_COLUMNS = [
    "ID", "Sản phẩm", "Website", "Danh mục & Tag", "Thời gian hẹn (GMT+7)", "Trạng thái", "Thời gian chạy (GMT+7)", "Kết quả"
]
# Bắt buộc có bề rộng cố định: để tự co, cột "Danh mục & Tag" chiếm hết chỗ và hàng tiêu đề bị bẻ thành ~10 dòng.
_COLUMN_WIDTHS = ["4%", "17%", "14%", "20%", "10%", "8%", "10%", "17%"]


def fetch_scheduler_data() -> pd.DataFrame:
    """Truy vấn danh sách lịch đăng từ CSDL thành DataFrame."""
    try:
        jobs = sched_svc.list_jobs(limit=100)
        if not jobs:
            return pd.DataFrame(columns=_COLUMNS)
        return pd.DataFrame([{
            "ID": j.id,
            "Sản phẩm": j.product_name,
            "Website": j.sites,
            "Danh mục & Tag": j.taxonomy_summary,
            "Thời gian hẹn (GMT+7)": j.scheduled_time,
            "Trạng thái": j.status,
            "Thời gian chạy (GMT+7)": j.executed_at,
            "Kết quả": j.result_message,
        } for j in jobs])
    except Exception:
        logger.exception("Lỗi khi tải danh sách lịch đăng")
        return pd.DataFrame(columns=["Lỗi"])


def handle_cancel_job(job_id_input: str) -> tuple[pd.DataFrame, str]:
    """Hủy lịch đăng của một job."""
    if not job_id_input or not job_id_input.strip():
        return fetch_scheduler_data(), "Lỗi: Bấm chọn một lịch trên bảng trước khi hủy."

    try:
        job_id = int(job_id_input.strip())
    except ValueError:
        return fetch_scheduler_data(), "Lỗi: ID phải là số nguyên."

    try:
        ok = sched_svc.cancel_job(job_id)
    except ServiceError as e:
        return fetch_scheduler_data(), f"Lỗi: {e.message}"
    if ok:
        return fetch_scheduler_data(), f"Đã hủy lịch #{job_id}."
    return fetch_scheduler_data(), f"Lỗi: Không hủy được lịch #{job_id}."


def handle_delete_job(job_id_input: str) -> tuple[pd.DataFrame, str]:
    """Xóa hoàn toàn một lịch đăng khỏi CSDL."""
    if not job_id_input or not job_id_input.strip():
        return fetch_scheduler_data(), "Lỗi: Bấm chọn một lịch trên bảng trước khi xóa."

    try:
        job_id = int(job_id_input.strip())
    except ValueError:
        return fetch_scheduler_data(), "Lỗi: ID phải là số nguyên."

    try:
        ok = sched_svc.delete_job(job_id)
    except ServiceError as e:
        return fetch_scheduler_data(), f"Lỗi: {e.message}"
    if ok:
        return fetch_scheduler_data(), f"Đã xóa lịch #{job_id}."
    return fetch_scheduler_data(), f"Lỗi: Không tìm thấy lịch #{job_id}."


def _job_choices() -> list[str]:
    try:
        return [f"#{j.id} · {j.product_name} · {j.sites} · {j.status}" for j in sched_svc.list_jobs(limit=100)]
    except Exception:
        logger.exception("Lỗi khi tải danh sách lịch đăng")
        return []


def handle_batch_jobs(picked, action: str, confirm: bool = False) -> tuple:
    """Hủy hoặc xóa nhiều lịch đăng đã chọn."""
    ids = [int(m.group(1)) for c in (picked or []) if (m := re.match(r"#(\d+)", c))]
    if not ids:
        return fetch_scheduler_data(), "Lỗi: Chưa chọn lịch nào.", gr.update()
    is_delete = action in ("Xóa", "Xoá")
    if is_delete and not confirm:
        return fetch_scheduler_data(), "Lỗi: Tick ô xác nhận để xóa.", gr.update()
    fn = sched_svc.delete_job if is_delete else sched_svc.cancel_job
    done, errors = 0, []
    for i in ids:
        try:
            done += bool(fn(i))
        except ServiceError as e:
            errors.append(f"- #{i}: {e.message}")
    verb = "xóa" if is_delete else "hủy"
    msg = "\n".join([f"Đã {verb} {done}/{len(ids)} lịch.", *errors])
    return fetch_scheduler_data(), msg, gr.update(choices=_job_choices(), value=[])


_STATUS_KINDS = {"pending": "info", "completed": "ok", "failed": "err"}


def _find_job(job_id_raw) -> sched_svc.JobRow | None:
    job_id = sched_svc.parse_job_id(job_id_raw)
    if job_id is None:
        return None
    try:
        return next((j for j in sched_svc.list_jobs(limit=100) if j.id == job_id), None)
    except Exception:
        logger.exception("Lỗi khi tải lịch đăng #%s", job_id)
        return None


def render_selected_job(job: sched_svc.JobRow | None) -> str:
    """Thẻ tóm tắt lịch đang chọn, để biết chắc đang hủy/xóa lịch nào mà không phải nhớ ID."""
    if job is None:
        return (
            '<div class="wpa-job-card wpa-job-card-empty">'
            "<strong>Chưa chọn lịch nào</strong><span>Bấm vào một dòng trên bảng để xem, sửa, hủy hoặc xóa.</span></div>"
        )
    kind = next((k for key, k in _STATUS_KINDS.items() if sched_svc.STATUS_LABELS.get(key) == job.status), "neutral")
    return (
        '<div class="wpa-job-card">'
        f'<div class="wpa-job-card-head"><strong>{escape(job.product_name)}</strong>{status_badge(kind, job.status)}</div>'
        f"<span>Lịch #{job.id} · {escape(job.scheduled_time)} (GMT+7)</span>"
        f"<span>{escape(job.sites)}</span></div>"
    )


def selection_updates(job_id_raw) -> tuple:
    """
    (id, thẻ lịch, nút Hủy, nút Xóa, hàng xác nhận). Luôn đóng hàng xác nhận: đổi dòng khi đang hỏi "Xóa lịch #1?"
    mà không đóng thì bấm xác nhận sẽ xóa nhầm lịch vừa chọn.
    """
    job = _find_job(job_id_raw)
    pending = job is not None and job.status == sched_svc.STATUS_LABELS.get("pending")
    return (
        str(job.id) if job else "",
        render_selected_job(job),
        gr.update(interactive=pending),
        gr.update(visible=True, interactive=job is not None),
        gr.update(visible=False),
    )


def build_tab_scheduler() -> dict:
    """Dựng giao diện tab Lịch đăng (thanh tiêu đề gọn + bảng + 2 cột thao tác & danh mục)."""
    with gr.Row(equal_height=False, elem_classes=["wpa-filter-bar"]):
        gr.HTML(section_header("Lịch đăng bài", icon="calendar"), scale=1)
        refresh_btn = gr.Button("Làm mới", variant="secondary", size="sm", scale=0, icon=icon_path("refresh"))

    jobs_table = gr.Dataframe(
        value=fetch_scheduler_data,
        label="Danh sách lịch hẹn",
        interactive=False,
        column_widths=_COLUMN_WIDTHS,
        wrap=True,
        max_height=400,
        elem_classes=["wpa-jobs-table"],
    )

    with gr.Row(equal_height=False):
        with gr.Column(scale=5, min_width=340):
            gr.HTML(section_header("Lịch đang chọn", icon="calendar"))
            selected_job = gr.HTML(render_selected_job(None))
            job_id_input = gr.Textbox(label="ID lịch đăng", visible=False)
            action_status = gr.Markdown("", elem_classes=["wpa-live-status"])

        with gr.Column(scale=7, min_width=420):
            tax = tr.build_taxonomy_widgets(
                section_header("Danh mục & tag của lịch", icon="sliders", subtitle="Chỉ sửa được khi lịch đang chờ"),
                with_site_picker=True,
                initial_status=tr.NO_JOB_MSG,
            )

    with gr.Row(equal_height=False, elem_classes=["wpa-sticky-bar"]):
        cancel_btn = gr.Button("Hủy lịch", variant="secondary", scale=0, icon=icon_path("x"), interactive=False)
        delete_btn = gr.Button("Xóa lịch", variant="stop", scale=0, icon=icon_path("trash"), interactive=False)
        with gr.Row(visible=False, elem_classes=["wpa-confirm-inline"]) as confirm_delete_row:
            confirm_delete_label = gr.HTML('<span class="wpa-confirm-label">Xác nhận xóa lịch?</span>')
            confirm_delete_btn = gr.Button("Xác nhận xóa", variant="stop", size="sm", scale=0, icon=icon_path("check"))
            cancel_delete_btn = gr.Button(
                "Hủy",
                variant="secondary",
                size="sm",
                scale=0,
                icon=icon_path("x"),
                elem_classes=["wpa-confirm-cancel"],
            )

    tax_outputs = [tax["categories"], tax["tags"], tax["status"]]

    def _on_request_delete_job(job_id_raw: str):
        jid = (job_id_raw or "").strip()
        if not jid:
            return (
                gr.update(visible=True),
                gr.update(visible=False),
                gr.update(),
                "Lỗi: Bấm chọn một lịch trên bảng trước khi xóa.",
            )
        return (
            gr.update(visible=False),
            gr.update(visible=True),
            f'<span class="wpa-confirm-label">Xóa vĩnh viễn lịch #{escape(jid)}?</span>',
            f"Bấm 'Xác nhận xóa' để xóa lịch #{jid}.",
        )

    def _on_cancel_delete_job():
        return gr.update(visible=True), gr.update(visible=False), "Đã hủy xóa lịch."

    def _on_confirm_delete_job(job_id_raw: str):
        df, msg = handle_delete_job(job_id_raw)
        return df, msg, gr.update(visible=True), gr.update(visible=False)

    sel_outputs = [job_id_input, selected_job, cancel_btn, delete_btn, confirm_delete_row]
    tax_load_outputs = [tax["site"], *tax_outputs]

    refresh_btn.click(fn=fetch_scheduler_data, inputs=[], outputs=[jobs_table]).then(
        fn=selection_updates, inputs=[job_id_input], outputs=sel_outputs
    )
    cancel_btn.click(fn=handle_cancel_job, inputs=[job_id_input], outputs=[jobs_table, action_status]).then(
        fn=selection_updates, inputs=[job_id_input], outputs=sel_outputs
    ).then(fn=tr.sched_load, inputs=[job_id_input], outputs=tax_load_outputs)
    delete_btn.click(
        fn=_on_request_delete_job,
        inputs=[job_id_input],
        outputs=[delete_btn, confirm_delete_row, confirm_delete_label, action_status],
    )
    cancel_delete_btn.click(
        fn=_on_cancel_delete_job,
        inputs=[],
        outputs=[delete_btn, confirm_delete_row, action_status],
    )
    confirm_delete_btn.click(
        fn=_on_confirm_delete_job,
        inputs=[job_id_input],
        outputs=[jobs_table, action_status, delete_btn, confirm_delete_row],
    ).then(fn=selection_updates, inputs=[job_id_input], outputs=sel_outputs).then(
        fn=tr.sched_load, inputs=[job_id_input], outputs=tax_load_outputs
    )

    def _on_row_select(evt: gr.SelectData):
        try:
            row = evt.row_value
        except Exception:
            row = None
        return (*selection_updates(row[0] if row else None), "")

    jobs_table.select(fn=_on_row_select, inputs=[], outputs=[*sel_outputs, action_status]).then(
        fn=tr.sched_load, inputs=[job_id_input], outputs=tax_load_outputs
    )
    tax["site"].input(fn=tr.sched_site_change, inputs=[job_id_input, tax["site"]], outputs=tax_outputs)
    tax["categories"].input(
        fn=tr.sched_save_categories, inputs=[tax["categories"], job_id_input, tax["site"]], outputs=[tax["status"]]
    ).then(fn=fetch_scheduler_data, inputs=[], outputs=[jobs_table])
    tax["tags"].blur(
        fn=tr.sched_save_tags, inputs=[tax["tags"], job_id_input, tax["site"]], outputs=[tax["status"]]
    ).then(fn=fetch_scheduler_data, inputs=[], outputs=[jobs_table])
    tax["tags"].submit(
        fn=tr.sched_save_tags, inputs=[tax["tags"], job_id_input, tax["site"]], outputs=[tax["status"]]
    ).then(fn=fetch_scheduler_data, inputs=[], outputs=[jobs_table])
    tax["btn_ai"].click(fn=tr.sched_ai_suggest, inputs=[job_id_input, tax["site"]], outputs=tax_outputs).then(
        fn=fetch_scheduler_data, inputs=[], outputs=[jobs_table]
    )
    tax["btn_sync"].click(fn=tr.sched_sync, inputs=[job_id_input, tax["site"]], outputs=tax_outputs)

    return {
        "taxonomy": tax,
        "refresh_btn": refresh_btn,
        "jobs_table": jobs_table,
        "job_id_input": job_id_input,
        "selected_job": selected_job,
        "cancel_btn": cancel_btn,
        "delete_btn": delete_btn,
        "action_status": action_status,
    }
