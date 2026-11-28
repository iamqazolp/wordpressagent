"""
ui/icons.py
Uniform Lucide-style SVG icon helpers, status badges, and section headers.
Zero emojis — crisp vector icons only.
"""
from __future__ import annotations

from functools import lru_cache
from html import escape
from pathlib import Path

ICONS_DIR: Path = Path(__file__).resolve().parent / "assets" / "icons"

_BADGE_ICONS: dict[str, str | None] = {
    "ok": "check-circle",
    "warn": "alert-triangle",
    "err": "x-circle",
    "info": "info",
    "neutral": None,
}


def icon_path(name: str) -> str:
    """Return absolute filesystem path to `ui/assets/icons/{name}.svg` for Gradio Button(icon=...)."""
    path = ICONS_DIR / f"{name}.svg"
    if not path.is_file():
        raise FileNotFoundError(f"SVG icon not found: {path}")
    return str(path)


@lru_cache(maxsize=64)
def _load_svg(name: str) -> str:
    path = ICONS_DIR / f"{name}.svg"
    if not path.is_file():
        raise FileNotFoundError(f"SVG icon not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def svg_icon(name: str, size: int = 16, cls: str = "wpa-ico") -> str:
    """Return inline `<svg ...>` markup with explicit width, height, and CSS class."""
    raw = _load_svg(name)
    attrs = f'width="{int(size)}" height="{int(size)}" class="{escape(cls, quote=True)}" aria-hidden="true"'
    return raw.replace("<svg ", f"<svg {attrs} ", 1)


def status_badge(kind: str, label: str) -> str:
    """Render a compact status pill (`kind`: ok | warn | err | info | neutral)."""
    normalized = kind if kind in _BADGE_ICONS else "neutral"
    ico_name = _BADGE_ICONS[normalized]
    ico_html = svg_icon(ico_name, size=13, cls="wpa-badge-ico") if ico_name else ""
    return f'<span class="wpa-badge wpa-badge-{normalized}">{ico_html}<span>{escape(str(label))}</span></span>'


def section_header(title: str, icon: str | None = None, subtitle: str = "") -> str:
    """Render a clean section header with semantic h2 heading, optional inline SVG icon, and subtitle."""
    ico_html = svg_icon(icon, size=16, cls="wpa-sec-ico") if icon else ""
    sub_html = f'<span class="wpa-sec-sub">{escape(subtitle)}</span>' if subtitle else ""
    return (
        '<div class="wpa-sec-hdr">'
        f'<div class="wpa-sec-row">{ico_html}<h2 class="wpa-sec-title">{escape(title)}</h2></div>'
        f"{sub_html}"
        "</div>"
    )
