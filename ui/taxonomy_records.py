"""
ui/taxonomy_records.py
Danh mục & tag cho bài đã lưu (Kho bài viết) và lịch hẹn (Lịch đăng).
"""
from __future__ import annotations

import re

import gradio as gr

from services import schedules as sched_svc
from services import taxonomy as svc
from services.schedules import LOCKED_MSG, NO_JOB_MSG, summarize_job
from services.taxonomy import NO_POST_MSG, TaxControls, summarize_history
from ui.icons import icon_path
from ui.taxonomy_panel import controls_outputs, dropdown_update

__all__ = ["LOCKED_MSG", "NO_JOB_MSG", "NO_POST_MSG", "summarize_job", "summarize_history"]


def build_taxonomy_widgets(title_md: str, with_site_picker: bool = False, initial_status: str = "") -> dict:
    """Tạo cụm ô chọn danh mục/tag."""
    widgets: dict = {}
    with gr.Group(elem_classes=["wpa-tax-card"]):
        if "<" in (title_md or "") and ">" in (title_md or ""):
            gr.HTML(title_md)
        else:
            gr.Markdown(title_md)
        if with_site_picker:
            widgets["site"] = gr.Dropdown(label="Website", choices=[], value=None, interactive=True)
        widgets["categories"] = gr.Dropdown(
            label="Danh mục",
            choices=[],
            value=[],
            multiselect=True,
            interactive=True,
        )
        widgets["tags"] = gr.Textbox(
            label="Tag",
            placeholder="quạt công nghiệp, quạt hút xưởng",
            lines=1,
        )
        with gr.Row():
            widgets["btn_ai"] = gr.Button("AI gợi ý", size="sm", icon=icon_path("sparkles"))
            widgets["btn_sync"] = gr.Button("Làm mới danh mục", size="sm", icon=icon_path("refresh"))
        widgets["status"] = gr.Markdown(value=initial_status)
    return widgets


def _history_id(choice: str | None) -> int | None:
    m = re.match(r"\s*#(\d+)\b", choice or "")
    return int(m.group(1)) if m else None


def history_load(choice: str, post_type_label: str):
    return controls_outputs(svc.history_controls(_history_id(choice), post_type_label))


def history_save_categories(selected, choice: str, post_type_label: str) -> str:
    return svc.save_history_categories(_history_id(choice), selected, post_type_label)


def history_save_tags(text: str, choice: str) -> str:
    return svc.save_history_tags(_history_id(choice), text)


def history_ai_suggest(choice: str, post_type_label: str):
    return controls_outputs(svc.suggest_for_history(_history_id(choice), post_type_label))


def history_sync(choice: str, post_type_label: str):
    return controls_outputs(svc.sync_for_history(_history_id(choice), post_type_label))


def _sched_outputs(c: TaxControls):
    if c.choices is None:
        return gr.update(), gr.update(), c.status
    return dropdown_update(c), gr.update(value=c.tags, interactive=c.interactive), c.status


def sched_load(job_id_raw: str):
    c = sched_svc.job_controls(job_id_raw)
    if c.choices is None:
        return gr.update(), gr.update(), gr.update(), c.status
    if c.sites is None:
        return gr.update(choices=[], value=None), gr.update(choices=[], value=[]), "", c.status
    drop, tags, status = _sched_outputs(c)
    return gr.update(choices=c.sites, value=c.site), drop, tags, status


def sched_site_change(job_id_raw: str, site: str):
    return _sched_outputs(sched_svc.job_site_controls(job_id_raw, site))


def sched_save_categories(selected, job_id_raw: str, site: str) -> str:
    return sched_svc.save_job_categories(selected, job_id_raw, site)


def sched_save_tags(text: str, job_id_raw: str, site: str) -> str:
    return sched_svc.save_job_tags(text, job_id_raw, site)


def sched_ai_suggest(job_id_raw: str, site: str):
    return _sched_outputs(sched_svc.suggest_for_job(job_id_raw, site))


def sched_sync(job_id_raw: str, site: str):
    return _sched_outputs(sched_svc.sync_for_job(job_id_raw, site))
