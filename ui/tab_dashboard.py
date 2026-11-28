"""
ui/tab_dashboard.py — tab Tổng quan: bộ lọc khoảng ngày, thẻ KPI hiện đại, biểu đồ bài viết, bài gần đây, tình trạng website.
"""
from __future__ import annotations

from html import escape
import logging
import time

import gradio as gr
import pandas as pd

from services import dashboard as dash_service
from ui.common import friendly_error
from ui.icons import icon_path, section_header, status_badge, svg_icon

logger = logging.getLogger(__name__)

DAYS = 30
DEFAULT_DATE_PRESET = "Tất cả"
_DATE_PRESET_MAP: dict[str, str] = {
    "Tất cả": "all",
    "Hôm nay": "today",
    "7 ngày qua": "7d",
    "30 ngày qua": "30d",
    "90 ngày qua": "90d",
    "Tháng này": "this_month",
    "Tháng trước": "last_month",
    "Tùy chọn": "custom",
}
_DATE_PRESET_CHOICES: list[str] = list(_DATE_PRESET_MAP.keys())

_BUCKET_LABELS = {"published": "Đã đăng", "saved": "Đã lưu", "failed": "Lỗi"}
_PLOT_COLOR_MAP = {
    _BUCKET_LABELS["published"]: "#059669",
    _BUCKET_LABELS["saved"]: "#0284c7",
    _BUCKET_LABELS["failed"]: "#e11d48",
}
_STATUS_LABELS = {
    "saved": "Đã lưu",
    "published": "Đã đăng",
    "draft": "Nháp WP",
    "scheduled": "Hẹn giờ",
    "failed": "Lỗi",
    "trashed": "Thùng rác WP",
    "missing": "Mất trên WP",
}
_DAILY_COLS = ["Ngày", "Loại", "Số bài"]
_SITE_COLS = ["Website", "Tổng", "Đã đăng", "Đã lưu", "Lỗi"]
_RECENT_COLS = ["ID", "Tiêu đề", "Website", "Trạng thái", "Ngày tạo (GMT+7)", "Xem bài", "Sửa trong WP"]
_HEALTH_COLS = ["Website", "WordPress", "WooCommerce", "Ghi chú", "Kiểm tra lúc (GMT+7)"]

_cached_stats: tuple[float, tuple[str, str, bool], dash_service.DashboardStats | None] | None = None


def resolve_preset_dates(preset_label: str | None) -> tuple[str, str]:
    """Đổi nhãn preset tiếng Việt sang cặp chuỗi ngày ISO ('YYYY-MM-DD', 'YYYY-MM-DD')."""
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


def _fetch_stats(
    date_from: str = "",
    date_to: str = "",
    *,
    all_time: bool = True,
    force: bool = False,
) -> dash_service.DashboardStats | None:
    global _cached_stats
    d_from = (date_from or "").strip()
    d_to = (date_to or "").strip()
    has_range = bool(d_from or d_to)
    eff_all_time = bool(all_time) and not has_range
    cache_key = (d_from, d_to, eff_all_time)
    now = time.time()

    if not force and _cached_stats is not None:
        ts, prev_key, prev_val = _cached_stats
        if prev_key == cache_key and (now - ts) < 10.0:
            return prev_val

    recent_limit = 50 if has_range else 10
    try:
        try:
            res = dash_service.get_stats(
                days=DAYS,
                recent_limit=recent_limit,
                date_from=d_from or None,
                date_to=d_to or None,
                all_time=eff_all_time,
            )
        except TypeError:
            res = dash_service.get_stats(days=DAYS, recent_limit=recent_limit)
        _cached_stats = (now, cache_key, res)
        return res
    except Exception:
        logger.exception("Lỗi tải thống kê dashboard")
        return None


def _stats() -> dash_service.DashboardStats | None:
    return _fetch_stats(all_time=True)


def _chart_title(
    preset_label: str = DEFAULT_DATE_PRESET,
    date_from: str = "",
    date_to: str = "",
    st: dash_service.DashboardStats | None = None,
) -> str:
    df_s = (date_from or "").strip()
    dt_s = (date_to or "").strip()
    preset = (preset_label or "").strip()

    if not df_s and not dt_s:
        st_from = str(getattr(st, "date_from", "") or "").strip() if st else ""
        st_to = str(getattr(st, "date_to", "") or "").strip() if st else ""
        if st_from and st_to:
            return f"Toàn bộ thời gian ({st_from} – {st_to})"
        return "Toàn bộ thời gian"

    if df_s and dt_s:
        if df_s == dt_s:
            return f"{preset} ({df_s})" if preset and preset not in (DEFAULT_DATE_PRESET, "Tùy chọn") else f"Ngày {df_s}"
        if preset and preset not in (DEFAULT_DATE_PRESET, "Tùy chọn"):
            return f"{preset} ({df_s} – {dt_s})"
        return f"Từ {df_s} đến {dt_s}"

    if df_s:
        return f"Từ {df_s}"
    return f"Đến {dt_s}"


def _kpi_card(
    label: str,
    value: int | str,
    icon: str,
    tone: str = "",
    sub: str = "",
    icon_tone: str = "indigo",
) -> str:
    cls = f"wpa-kpi-card {tone}".strip()
    ico_cls = f"wpa-kpi-icon wpa-kpi-icon-{icon_tone}"
    sub_html = f'<div class="wpa-kpi-sub">{escape(sub)}</div>' if sub else ""
    return (
        f'<div class="{cls}">'
        f'<div class="wpa-kpi-top">'
        f'<div class="wpa-kpi-label"><span>{escape(label)}</span></div>'
        f'<span class="{ico_cls}">{svg_icon(icon, size=17, cls="wpa-ico")}</span>'
        f"</div>"
        f'<div class="wpa-kpi-value">{escape(str(value))}</div>'
        f"{sub_html}"
        "</div>"
    )


def cards_html(st: dash_service.DashboardStats | None = None) -> str:
    if st is None:
        st = _stats()
    if st is None:
        return f'<div class="wpa-empty">{status_badge("warn", "Không tải được thống kê")}</div>'
    t = st.totals
    next_sub = f"Kế tiếp: {st.next_job_time}" if st.next_job_time else "Không có lịch"
    err_tone = "wpa-kpi-err wpa-kpi-err-active" if (t.get("failed") or 0) > 0 else "wpa-kpi-err"
    cards = [
        _kpi_card("Tổng bài", t["total"], "layers", "wpa-kpi-accent", icon_tone="indigo"),
        _kpi_card("Đã đăng", t["published"], "check-circle", "wpa-kpi-ok", icon_tone="emerald"),
        _kpi_card("Đã lưu", t["saved"], "archive", "wpa-kpi-jev", icon_tone="sky"),
        _kpi_card("Lỗi", t["failed"], "x-circle", err_tone, icon_tone="rose"),
        _kpi_card("Thùng rác / Mất", t["trashed"], "trash", icon_tone="slate"),
        _kpi_card("Lịch chờ", st.pending_jobs, "clock", "wpa-kpi-warn", sub=next_sub, icon_tone="amber"),
    ]
    return f'<div class="wpa-kpi-grid">{"".join(cards)}</div>'


cards_markdown = cards_html


def daily_dataframe(st: dash_service.DashboardStats | None = None) -> pd.DataFrame:
    if st is None:
        st = _stats()
    if st is None:
        return pd.DataFrame(columns=_DAILY_COLS)
    years = {d.day[:4] for d in st.daily if len(d.day) >= 10}
    single_year = len(years) <= 1
    rows = []
    for d in st.daily:
        day_lbl = d.day[5:] if (single_year and len(d.day) == 10) else (d.day[2:] if len(d.day) == 10 else d.day)
        rows += [
            {"Ngày": day_lbl, "Loại": _BUCKET_LABELS["published"], "Số bài": d.published},
            {"Ngày": day_lbl, "Loại": _BUCKET_LABELS["saved"], "Số bài": d.saved},
            {"Ngày": day_lbl, "Loại": _BUCKET_LABELS["failed"], "Số bài": d.failed},
        ]
    return pd.DataFrame(rows, columns=_DAILY_COLS)


def chart_header_html(
    preset_label: str = DEFAULT_DATE_PRESET,
    date_from: str = "",
    date_to: str = "",
    st: dash_service.DashboardStats | None = None,
) -> str:
    if st is None and not (date_from or "").strip() and not (date_to or "").strip():
        st = _stats()
    return section_header(
        "Biểu đồ theo ngày",
        icon="dashboard",
        subtitle=_chart_title(preset_label, date_from, date_to, st),
    )


def site_dataframe(st: dash_service.DashboardStats | None = None) -> pd.DataFrame:
    if st is None:
        st = _stats()
    if st is None:
        return pd.DataFrame(columns=_SITE_COLS)
    return pd.DataFrame(
        [
            {"Website": s.site_name, "Tổng": s.total, "Đã đăng": s.published, "Đã lưu": s.saved, "Lỗi": s.failed}
            for s in st.by_site
        ],
        columns=_SITE_COLS,
    )


def _short_link(url: str, label: str) -> str:
    u = (url or "").strip()
    if not u:
        return "-"
    if u.startswith(("http://", "https://")):
        return f"[{label}]({u})"
    return u if len(u) <= 32 else f"{u[:29]}..."


def recent_dataframe(st: dash_service.DashboardStats | None = None) -> pd.DataFrame:
    if st is None:
        st = _stats()
    if st is None:
        return pd.DataFrame(columns=_RECENT_COLS)
    return pd.DataFrame(
        [
            {
                "ID": r.id,
                "Tiêu đề": r.title,
                "Website": r.site_name,
                "Trạng thái": _STATUS_LABELS.get(r.status, r.status),
                "Ngày tạo (GMT+7)": r.created_at,
                "Xem bài": _short_link(r.url, "Mở"),
                "Sửa trong WP": _short_link(r.admin_url, "Sửa"),
            }
            for r in st.recent
        ],
        columns=_RECENT_COLS,
    )


def _health_frame(items: list[dash_service.SiteHealth]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Website": h.site_name,
                "WordPress": "OK" if h.wp_ok else "Lỗi",
                "WooCommerce": "OK" if h.wc_ok else "Lỗi",
                "Ghi chú": h.message or "-",
                "Kiểm tra lúc (GMT+7)": h.checked_at,
            }
            for h in items
        ],
        columns=_HEALTH_COLS,
    )


def cached_health_dataframe() -> pd.DataFrame:
    """Hiện kết quả kiểm tra gần nhất (còn hạn cache); không gọi mạng."""
    cached = dash_service.cached_site_health()
    return _health_frame(cached) if cached else pd.DataFrame(columns=_HEALTH_COLS)


def check_health(force: bool = True) -> tuple[pd.DataFrame, str]:
    """Kiểm tra kết nối song song tới các website."""
    try:
        items = dash_service.check_sites(force=force)
    except Exception as e:  # noqa: BLE001
        logger.exception("Lỗi kiểm tra kết nối website")
        return pd.DataFrame(columns=_HEALTH_COLS), status_badge("err", friendly_error(e, "Không thể kiểm tra kết nối"))
    if not items:
        return pd.DataFrame(columns=_HEALTH_COLS), status_badge("info", "Chưa có website")
    bad = [h.site_name for h in items if not h.ok]
    if bad:
        return _health_frame(items), status_badge("warn", f"{len(bad)}/{len(items)} lỗi: {', '.join(bad)}")
    return _health_frame(items), status_badge("ok", f"{len(items)}/{len(items)} kết nối tốt")


def _render_dashboard_views(
    preset_label: str,
    date_from: str,
    date_to: str,
    *,
    force: bool = True,
) -> tuple[str, str, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df_s = (date_from or "").strip()
    dt_s = (date_to or "").strip()
    st = _fetch_stats(df_s, dt_s, all_time=not (df_s or dt_s), force=force)
    return (
        cards_html(st),
        chart_header_html(preset_label, df_s, dt_s, st),
        daily_dataframe(st),
        site_dataframe(st),
        recent_dataframe(st),
    )


def on_dashboard_date_change(
    preset: str = DEFAULT_DATE_PRESET,
    date_from: str = "",
    date_to: str = "",
) -> tuple[str, str, str, str, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Đổi preset ngày: tự điền Từ ngày / Đến ngày và làm mới cả 4 khung thống kê."""
    label = (preset or DEFAULT_DATE_PRESET).strip() or DEFAULT_DATE_PRESET
    key = _DATE_PRESET_MAP.get(label, "all")
    if key == "custom":
        new_from = (date_from or "").strip()
        new_to = (date_to or "").strip()
    elif key == "all":
        new_from, new_to = "", ""
    else:
        new_from, new_to = resolve_preset_dates(label)

    cards_v, chart_hdr_v, daily_df, sites_df, recent_df = _render_dashboard_views(
        label, new_from, new_to, force=True
    )
    return new_from, new_to, cards_v, chart_hdr_v, daily_df, sites_df, recent_df


def on_dashboard_date_apply(
    date_from: str = "",
    date_to: str = "",
) -> tuple[str, str, str, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Áp dụng khoảng ngày tùy chọn (bấm Lọc ngày hoặc Enter trong ô ngày)."""
    df_s = (date_from or "").strip()
    dt_s = (date_to or "").strip()
    new_preset = "Tùy chọn" if (df_s or dt_s) else DEFAULT_DATE_PRESET
    cards_v, chart_hdr_v, daily_df, sites_df, recent_df = _render_dashboard_views(
        new_preset, df_s, dt_s, force=True
    )
    return new_preset, cards_v, chart_hdr_v, daily_df, sites_df, recent_df


def refresh_all(
    preset: str = DEFAULT_DATE_PRESET,
    date_from: str = "",
    date_to: str = "",
):
    """Làm mới toàn bộ thống kê theo khoảng ngày đang chọn."""
    global _cached_stats
    _cached_stats = None
    label = (preset or DEFAULT_DATE_PRESET).strip() or DEFAULT_DATE_PRESET
    df_s = (date_from or "").strip()
    dt_s = (date_to or "").strip()
    if not df_s and not dt_s and _DATE_PRESET_MAP.get(label, "all") not in ("all", "custom"):
        df_s, dt_s = resolve_preset_dates(label)
    return _render_dashboard_views(label, df_s, dt_s, force=True)


def build_tab_dashboard() -> dict:
    with gr.Row(equal_height=False, elem_classes=["wpa-date-bar"]):
        date_preset = gr.Dropdown(
            label="Khoảng thời gian",
            choices=_DATE_PRESET_CHOICES,
            value=DEFAULT_DATE_PRESET,
            scale=1,
            min_width=155,
        )
        date_from = gr.Textbox(
            label="Từ ngày",
            placeholder="DD/MM/YYYY",
            value="",
            lines=1,
            scale=1,
            min_width=130,
        )
        date_to = gr.Textbox(
            label="Đến ngày",
            placeholder="DD/MM/YYYY",
            value="",
            lines=1,
            scale=1,
            min_width=130,
        )
        apply_date_btn = gr.Button(
            "Lọc ngày",
            variant="secondary",
            size="sm",
            scale=0,
            icon=icon_path("calendar"),
        )
        refresh_btn = gr.Button(
            "Làm mới",
            variant="secondary",
            size="sm",
            scale=0,
            icon=icon_path("refresh"),
        )
        go_create_btn = gr.Button(
            "Tạo bài mới",
            variant="primary",
            size="sm",
            scale=0,
            icon=icon_path("sparkles"),
        )
        init_st = _stats()
        init_failed = int((init_st.totals.get("failed") or 0) if init_st else 0)
        go_failed_btn = gr.Button(
            f"Xem {init_failed} bài lỗi" if init_failed > 0 else "Xem bài lỗi",
            variant="stop",
            size="sm",
            scale=0,
            visible=init_failed > 0,
            icon=icon_path("alert-triangle"),
        )

    cards = gr.HTML(value=cards_html)

    with gr.Row(equal_height=False):
        with gr.Column(scale=7, min_width=460):
            chart_hdr = gr.HTML(value=chart_header_html)
            daily_plot = gr.BarPlot(
                value=daily_dataframe,
                x="Ngày",
                y="Số bài",
                color="Loại",
                height=255,
                x_label_angle=-45,
                color_map=_PLOT_COLOR_MAP,
            )
        with gr.Column(scale=5, min_width=340):
            gr.HTML(section_header("Theo website", icon="globe"))
            sites_table = gr.Dataframe(
                value=site_dataframe,
                interactive=False,
                wrap=True,
                max_height=255,
            )

    gr.HTML(section_header("Bài viết gần đây", icon="clock"))
    recent_table = gr.Dataframe(
        value=recent_dataframe,
        datatype=["number", "str", "str", "str", "str", "markdown", "markdown"],
        interactive=False,
        wrap=True,
        max_height=255,
    )

    with gr.Row(equal_height=False):
        gr.HTML(section_header("Kết nối website", icon="plug"))
        health_btn = gr.Button("Kiểm tra kết nối", size="sm", scale=0, icon=icon_path("plug"))
        health_msg = gr.HTML("")
    health_table = gr.Dataframe(value=cached_health_dataframe, interactive=False, wrap=True, max_height=210)

    view_outputs = [cards, chart_hdr, daily_plot, sites_table, recent_table]

    date_preset.input(
        fn=on_dashboard_date_change,
        inputs=[date_preset, date_from, date_to],
        outputs=[date_from, date_to, *view_outputs],
    )
    apply_date_btn.click(
        fn=on_dashboard_date_apply,
        inputs=[date_from, date_to],
        outputs=[date_preset, *view_outputs],
    )
    date_from.submit(
        fn=on_dashboard_date_apply,
        inputs=[date_from, date_to],
        outputs=[date_preset, *view_outputs],
    )
    date_to.submit(
        fn=on_dashboard_date_apply,
        inputs=[date_from, date_to],
        outputs=[date_preset, *view_outputs],
    )
    refresh_btn.click(
        fn=refresh_all,
        inputs=[date_preset, date_from, date_to],
        outputs=view_outputs,
    )
    health_btn.click(fn=check_health, inputs=[], outputs=[health_table, health_msg])

    return {
        "date_preset": date_preset,
        "date_from": date_from,
        "date_to": date_to,
        "apply_date_btn": apply_date_btn,
        "refresh_btn": refresh_btn,
        "go_create_btn": go_create_btn,
        "go_failed_btn": go_failed_btn,
        "cards": cards,
        "chart_hdr": chart_hdr,
        "daily_plot": daily_plot,
        "sites_table": sites_table,
        "recent_table": recent_table,
        "health_btn": health_btn,
        "health_table": health_table,
        "health_msg": health_msg,
    }
