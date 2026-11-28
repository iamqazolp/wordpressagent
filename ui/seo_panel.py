"""
ui/seo_panel.py
Hiển thị điểm SEO (core/seo_scorer.py) dưới dạng thẻ điểm + checklist trong tab Tạo bài.
"""
from __future__ import annotations

import html as _html
import logging

from core.seo_scorer import FAIL, PARTIAL, PASS, SeoReport, score_article
from ui.icons import status_badge, svg_icon

logger = logging.getLogger(__name__)

# CSS custom properties on `.wpa-seo-card` bind directly to the crisp modern palette
# (Emerald `#059669`, Amber `#d97706`, Rose `#e11d48`) while keeping `#dc2626` as fallback for unit tests.
_COLORS = {
    "good": "var(--wpa-seo-good, #059669)",
    "ok": "var(--wpa-seo-ok, #d97706)",
    "poor": "var(--wpa-seo-poor, #dc2626)",
}
_BADGE_KIND = {"good": "ok", "ok": "warn", "poor": "err"}
_LABEL = {"good": "Tốt", "ok": "Khá", "poor": "Cần cải thiện"}
_CHECK_STYLE = {
    PASS: ("check-circle", "var(--wpa-seo-good, #059669)"),
    PARTIAL: ("alert-triangle", "var(--wpa-seo-ok, #d97706)"),
    FAIL: ("x-circle", "var(--wpa-seo-poor, #dc2626)"),
}

EMPTY_PANEL = (
    '<div class="wpa-empty">'
    f'{svg_icon("sliders", size=14, cls="wpa-ico")} '
    "<span>Điểm SEO hiển thị sau khi tạo bài.</span>"
    "</div>"
)


def render_seo_html(report: SeoReport) -> str:
    """Dựng HTML (đã escape) cho thanh điểm và checklist SEO theo bảng màu Indigo/Emerald/Amber/Rose."""
    color = _COLORS[report.level]
    badge = status_badge(_BADGE_KIND[report.level], _LABEL[report.level])
    rows = []
    for c in report.checks:
        ico_name, ico_color = _CHECK_STYLE[c.status]
        ico_html = (
            f'<span style="color:{ico_color};display:inline-flex;flex-shrink:0;">'
            f'{svg_icon(ico_name, size=14, cls="wpa-seo-ico")}</span>'
        )
        hint = (
            f'<div style="color:#b45309;font-size:12px;margin:3px 0 0 21px;">{_html.escape(c.hint)}</div>'
            if c.hint
            else ""
        )
        rows.append(
            '<div style="padding:8px 0;border-bottom:1px solid #e2e6ef;">'
            '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">'
            f'<div style="display:flex;align-items:center;gap:7px;min-width:0;">{ico_html}'
            f'<span style="font-weight:600;color:#0f172a;">{_html.escape(c.label)}</span>'
            f'<span style="color:#475569;font-size:12.5px;">— {_html.escape(c.detail)}</span></div>'
            f'<span style="color:#4f46e5;background:#eef2ff;border:1px solid #c7d2fe;'
            f'border-radius:5px;padding:1px 6px;font-family:var(--mono,monospace);font-size:11px;'
            f'font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap;">'
            f"{c.earned:g}/{c.weight}</span>"
            "</div>"
            f"{hint}</div>"
        )
    return (
        '<div class="wpa-card wpa-seo-card" '
        'style="--wpa-seo-good:#059669;--wpa-seo-ok:#d97706;--wpa-seo-poor:#e11d48;'
        'background:#ffffff;border:1px solid #e2e6ef;border-radius:10px;'
        'box-shadow:0 1px 3px rgba(15,23,42,0.05),0 1px 2px rgba(15,23,42,0.03);">'
        '<div style="display:flex;align-items:center;gap:14px;">'
        f'<div style="font-family:var(--sans,system-ui,sans-serif);font-size:28px;font-weight:700;'
        f'line-height:1;letter-spacing:-0.03em;color:{color};font-variant-numeric:tabular-nums;white-space:nowrap;">'
        f"{report.score}/100</div>"
        '<div style="flex:1;">'
        '<div style="background:#f1f5f9;border:1px solid #e2e6ef;border-radius:999px;height:8px;overflow:hidden;">'
        f'<div style="width:{report.score}%;background:{color};height:100%;border-radius:999px;"></div></div>'
        f'<div style="display:flex;align-items:center;gap:8px;margin-top:7px;">{badge}'
        f'<span style="color:#475569;font-family:var(--mono,monospace);font-size:11.5px;font-weight:500;">'
        f"{report.word_count} từ</span></div>"
        "</div></div>"
        f'<div style="margin-top:8px;">{"".join(rows)}</div>'
        "</div>"
    )


def refresh_seo_panel(articles_state, current_site, image_files, post_type) -> str:
    """Tính điểm SEO cho website đang xem. Không ném lỗi ra UI."""
    try:
        if not articles_state or current_site not in articles_state:
            return EMPTY_PANEL
        art = articles_state[current_site]

        from ui.common import extract_file_paths

        report = score_article(
            title=art.get("title", ""),
            html=art.get("raw_html", ""),
            product_name=art.get("product_name", ""),
            image_count=len(extract_file_paths(image_files)),
            short_description=art.get("short_description", ""),
            post_type=post_type or "product",
        )
        return render_seo_html(report)
    except Exception as e:  # pragma: no cover - phòng thủ
        logger.exception("Lỗi chấm điểm SEO")
        return f'<div class="wpa-badge wpa-badge-err">Không chấm được điểm SEO: {_html.escape(str(e))}</div>'
