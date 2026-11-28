"""Unit tests for ui/image_list.py and ui/theme.py ImageSlider + Vertical Image List rules."""
from __future__ import annotations

import base64
import io
import os
import re

from PIL import Image

from ui.image_list import (
    make_square_thumb_data_uri,
    parse_vlist_click,
    render_vertical_image_list,
)
from ui.theme import CUSTOM_CSS, FORCE_LIGHT_JS

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E0-\U0001F1FF"
    "]"
)


def _save_image(path, size: tuple[int, int], mode: str = "RGB", color=(40, 120, 210), fmt: str = "PNG"):
    img = Image.new(mode, size, color)
    img.save(path, format=fmt)
    return str(path)


def _decode_data_uri(uri: str) -> Image.Image:
    assert uri.startswith("data:image/jpeg;base64,")
    raw = base64.b64decode(uri.split(",", 1)[1])
    return Image.open(io.BytesIO(raw))


# ── make_square_thumb_data_uri ────────────────────────────────────────────────

def test_make_square_thumb_wide_and_tall_produce_exact_112_square_jpeg(tmp_path):
    wide = _save_image(tmp_path / "wide.jpg", (480, 160), fmt="JPEG")
    tall = _save_image(tmp_path / "tall.png", (120, 420), mode="RGBA", color=(10, 80, 160, 128), fmt="PNG")

    uri_wide = make_square_thumb_data_uri(wide)
    uri_tall = make_square_thumb_data_uri(tall)

    img_w = _decode_data_uri(uri_wide)
    img_t = _decode_data_uri(uri_tall)
    assert img_w.format == "JPEG" and img_w.size == (112, 112)
    assert img_t.format == "JPEG" and img_t.size == (112, 112)


def test_make_square_thumb_custom_size_and_mtime_cache(tmp_path):
    p = tmp_path / "sample.png"
    _save_image(p, (200, 100), color=(255, 0, 0), fmt="PNG")

    u1 = make_square_thumb_data_uri(str(p), size=64)
    u2 = make_square_thumb_data_uri(str(p), size=64)
    assert u1 == u2
    assert _decode_data_uri(u1).size == (64, 64)

    # Modify image & bump mtime -> cache invalidates and produces a new thumbnail
    _save_image(p, (200, 100), color=(0, 255, 0), fmt="PNG")
    st = os.stat(p)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    u3 = make_square_thumb_data_uri(str(p), size=64)
    assert u3 != u1


def test_make_square_thumb_unreadable_returns_empty(tmp_path):
    assert make_square_thumb_data_uri("") == ""
    assert make_square_thumb_data_uri(str(tmp_path / "missing.jpg")) == ""
    bad = tmp_path / "corrupt.jpg"
    bad.write_bytes(b"not-a-valid-image")
    assert make_square_thumb_data_uri(str(bad)) == ""


# ── render_vertical_image_list ────────────────────────────────────────────────

def test_render_vertical_image_list_empty_state_and_escaping():
    out = render_vertical_image_list([], empty_text="<script>alert(1)</script>")
    assert 'class="wpa-vlist wpa-vlist-empty"' in out
    assert "<script>" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert not EMOJI_RE.search(out)


def test_render_vertical_image_list_multi_items_active_badge_and_meta(tmp_path):
    p1 = _save_image(tmp_path / "banner-hero.jpg", (800, 400), fmt="JPEG")
    p2 = _save_image(tmp_path / "product-shot.webp", (600, 600), fmt="WEBP")

    html_out = render_vertical_image_list(
        [p1, p2],
        selected_index=1,
        target_elem_id="studio_vlist_click",
    )

    assert html_out.startswith('<div class="wpa-vlist">')
    assert html_out.count('class="wpa-vlist-item') == 2
    assert 'class="wpa-vlist-item" data-wpa-target="studio_vlist_click" data-wpa-idx="0"' in html_out
    assert 'class="wpa-vlist-item active" data-wpa-target="studio_vlist_click" data-wpa-idx="1"' in html_out
    assert html_out.count('<span class="wpa-vlist-badge">Đang sửa</span>') == 1
    assert "banner-hero.jpg" in html_out
    assert "800×400 ·" in html_out and "· JPG" in html_out
    assert "product-shot.webp" in html_out
    assert "600×600 ·" in html_out and "· WEBP" in html_out
    assert html_out.count("data:image/jpeg;base64,") == 2
    assert not EMOJI_RE.search(html_out)


def test_render_vertical_image_list_escapes_malicious_filename_and_target(tmp_path):
    # Dùng đường dẫn ảo để không bị NTFS trên Windows từ chối ký tự ", <, >
    weird = str(tmp_path / 'img"<b>&x.png')

    html_out = render_vertical_image_list(
        [weird],
        selected_index=0,
        target_elem_id='bad"id<1>',
    )
    assert "<b>" not in html_out
    assert "&lt;b&gt;" in html_out
    assert 'data-wpa-target="bad&quot;id&lt;1&gt;"' in html_out
    assert not EMOJI_RE.search(html_out)


# ── parse_vlist_click ─────────────────────────────────────────────────────────

def test_parse_vlist_click_valid_and_invalid():
    assert parse_vlist_click("0:1730000000000", 3) == 0
    assert parse_vlist_click("2:999", 3) == 2
    assert parse_vlist_click("1", 3) == 1
    assert parse_vlist_click(" 1 : 123 ", 3) == 1

    assert parse_vlist_click(None, 3) is None
    assert parse_vlist_click("", 3) is None
    assert parse_vlist_click("abc:123", 3) is None
    assert parse_vlist_click("-1:123", 3) is None
    assert parse_vlist_click("3:123", 3) is None
    assert parse_vlist_click("0:123", 0) is None


# ── ui/theme.py CSS & JS regression guards ────────────────────────────────────

def test_theme_imageslider_protection_and_no_bare_wrap():
    # Ensure bare `.wrap,` is NEVER in CUSTOM_CSS (would break ImageSlider overflow:hidden)
    assert "\n.wrap," not in CUSTOM_CSS
    assert "\n.wrap {" not in CUSTOM_CSS

    # ImageSlider alignment rules must be present
    assert ".slider-wrap .wrap" in CUSTOM_CSS
    assert ".slider-wrap img.preview" in CUSTOM_CSS
    assert ".slider-wrap img.fixed" in CUSTOM_CSS
    assert "object-fit: contain !important;" in CUSTOM_CSS
    assert "overflow: hidden !important;" in CUSTOM_CSS

    # Vertical image list styles + delegated click handler
    for cls in (
        ".wpa-vlist",
        ".wpa-vlist-item",
        ".wpa-vlist-item.active",
        ".wpa-vlist-thumb",
        ".wpa-vlist-info",
        ".wpa-vlist-name",
        ".wpa-vlist-meta",
        ".wpa-vlist-badge",
    ):
        assert cls in CUSTOM_CSS

    assert ".wpa-vlist-item[data-wpa-target][data-wpa-idx]" in FORCE_LIGHT_JS
    assert "--wpa-header-h" in FORCE_LIGHT_JS
    assert "Kéo thả tệp vào đây hoặc bấm chọn" in FORCE_LIGHT_JS
