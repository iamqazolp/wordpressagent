"""Unit tests for ui/tab_image_studio.py, ui/mini_image_editor.py, ui/tab_remote.py, and embedded mini editors."""
from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import gradio as gr
import pandas as pd
from PIL import Image

from services.errors import ServiceError
from services.media_studio import EditParams, EditResult, RemoteMediaItem
from services.sync import RemoteImageRef, RemoteItem, RemoteItemDetail, RemotePage
from ui import main_ui
from ui import mini_image_editor as mini_ui
from ui import tab_create, tab_history, tab_remote
from ui import tab_image_studio as studio


EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "\u23E9-\u23FA"
    "\u231A-\u231B"
    "\u2B05-\u2B55"
    "]"
)


def _make_sample_image(
    path: Path,
    size: tuple[int, int] = (200, 150),
    color: tuple[int, int, int] = (40, 120, 220),
    fmt: str | None = None,
) -> str:
    img = Image.new("RGB", size, color)
    save_fmt = fmt or {
        ".png": "PNG",
        ".webp": "WEBP",
        ".jpg": "JPEG",
        ".jpeg": "JPEG",
    }.get(path.suffix.lower(), "JPEG")
    img.save(path, format=save_fmt)
    return str(path)


def test_zero_emojis_in_all_studio_and_manager_ui_files():
    for mod in (main_ui, mini_ui, studio, tab_create, tab_history, tab_remote):
        src = Path(mod.__file__).read_text(encoding="utf-8")
        matches = EMOJI_PATTERN.findall(src)
        assert not matches, f"Found forbidden emojis in {Path(mod.__file__).name}: {matches}"


def test_build_tab_image_studio_smoke():
    with patch.object(studio.site_service, "list_site_names", return_value=["Site A", "Site B"]):
        with patch.object(studio.media_studio, "build_wp_plugin_zip", return_value=""):
            with gr.Blocks():
                comps = studio.build_tab_image_studio()
    for key in (
        "wp_site",
        "watermark_site",
        "source_files",
        "local_list_col",
        "studio_vlist_html",
        "studio_vlist_click",
        "slider",
        "crop_editor",
        "apply_crop_btn",
        "ai_mode_radio",
        "sharpness_slider",
        "quality_slider",
        "apply_btn",
        "download_btn",
        "replace_btn",
        "restore_btn",
        "status_html",
        "meta_html",
        "batch_local_btn",
        "batch_wp_btn",
    ):
        assert key in comps, f"Missing component key: {key}"
    assert "view_mode_radio" not in comps
    assert "clarity_slider" not in comps
    assert comps["slider"].show_label is False
    assert comps["slider"].height == 400
    assert comps["crop_editor"].show_label is False
    assert comps["crop_editor"].height == 400
    assert comps["crop_editor"].interactive is True
    assert comps["crop_editor"].brush is not False
    assert comps["crop_editor"].eraser is not False
    assert comps["apply_btn"].value == "Áp dụng chỉnh sửa"
    assert comps["apply_crop_btn"].value == "Áp dụng cắt"
    assert comps["width_num"].minimum == 0
    assert comps["width_num"].value == 0
    assert comps["height_num"].minimum == 0
    assert comps["height_num"].value == 0
    assert comps["sharpness_slider"].value == 0.0
    assert comps["quality_slider"].value == 82
    assert comps["source_files"].height == 84
    assert comps["studio_vlist_click"].elem_id == studio.STUDIO_VLIST_ELEM_ID
    assert "wpa-vlist-bridge" in (comps["studio_vlist_click"].elem_classes or [])
    assert comps["studio_vlist_click"].visible is True
    assert [c[0] if isinstance(c, tuple) else c for c in comps["ai_mode_radio"].choices] == [
        "Tắt",
        "Làm nét (giữ cỡ)",
        "Phóng to 2x",
        "Phóng to 4x",
    ]
    assert [c[0] if isinstance(c, tuple) else c for c in comps["fit_mode_dd"].choices] == [
        "Thêm viền trắng",
        "Thêm viền trong suốt",
        "Giữ tỷ lệ vừa khung",
        "Cắt giữa đầy khung",
        "Kéo giãn",
    ]


def test_build_mini_editor_smoke():
    with gr.Blocks() as demo_h:
        mini = mini_ui.build_mini_editor(mode="create")
    assert "view_mode_radio" not in mini
    assert "crop_editor" in mini
    assert "apply_crop_btn" in mini
    assert mini["slider"].show_label is False
    assert mini["slider"].height == 340
    assert mini["crop_editor"].show_label is False
    assert mini["crop_editor"].interactive is True
    assert mini["crop_editor"].brush is not False
    assert mini["crop_editor"].eraser is not False
    assert mini["apply_btn"].value == "Áp dụng chỉnh sửa"
    assert mini["apply_crop_btn"].value == "Áp dụng cắt"
    assert "Trước" in mini_ui.COMPARE_HEADER_HTML
    assert "Sau" in mini_ui.COMPARE_HEADER_HTML
    assert "wpa-compare-hdr" in mini_ui.COMPARE_HEADER_HTML

    # Default horizontal layout puts canvas on left & controls on right in a side-by-side Row
    cfg_h = demo_h.get_config_file()
    horiz_cols = [
        c for c in cfg_h["components"]
        if c["type"] == "column" and "wpa-mini-editor-horizontal" in (c.get("props", {}).get("elem_classes") or [])
    ]
    assert len(horiz_cols) == 1

    # Vertical fallback layout still works cleanly
    with gr.Blocks() as demo_v:
        mini_v = mini_ui.build_mini_editor(mode="history", layout="vertical", slider_height=300)
    assert mini_v["slider"].height == 300
    cfg_v = demo_v.get_config_file()
    assert not any(
        "wpa-mini-editor-horizontal" in (c.get("props", {}).get("elem_classes") or [])
        for c in cfg_v["components"]
    )


def test_refresh_studio_sites_syncs_both_dropdowns():
    with patch.object(studio.site_service, "list_site_names", return_value=["Shop1", "Shop2"]):
        wp_upd, wm_upd = studio.refresh_studio_sites(current="Shop2", current_watermark="Shop1")
        assert wp_upd["choices"] == [("Shop1", "Shop1"), ("Shop2", "Shop2")] or wp_upd["choices"] == ["Shop1", "Shop2"]
        assert wp_upd["value"] == "Shop2"
        assert wm_upd["value"] == "Shop1"

        wp_upd2, wm_upd2 = studio.refresh_studio_sites(current="Deleted", current_watermark="Deleted")
        assert wp_upd2["value"] == "Shop1"
        assert wm_upd2["value"] == studio.WATERMARK_NONE

        wp_upd3, wm_upd3 = studio.refresh_studio_sites()
        assert wp_upd3["value"] == "Shop1"
        assert wm_upd3["value"] == studio.WATERMARK_NONE


def test_preset_change_updates_dimensions():
    w_upd, h_upd = studio.on_preset_change("1200×900", None, None)
    assert w_upd["value"] == 1200
    assert h_upd["value"] == 900

    w_keep, h_keep = studio.on_preset_change("Giữ nguyên", 1200, 900)
    assert w_keep["value"] == 0
    assert h_keep["value"] == 0

    w_custom, h_custom = studio.on_preset_change("Tùy chỉnh", 0, 0)
    assert w_custom["value"] == 1000
    assert h_custom["value"] == 1000

    w_custom2, h_custom2 = studio.on_preset_change("Tùy chỉnh", 640, 480)
    assert w_custom2["value"] == 640
    assert h_custom2["value"] == 480


def test_build_edit_params_mapping():
    params = studio.build_edit_params(
        preset_label="1000×1000",
        width=1000,
        height=1000,
        fit_mode_label="Thêm viền trong suốt",
        crop_ratio_label="4:3",
        ai_mode_label="Phóng to 2x",
        sharpness=0.8,
        brightness=1.1,
        contrast=1.2,
        saturation=0.95,
        denoise=True,
        remove_bg=True,
        watermark_site="Shop1",
        output_format_label="WEBP",
        quality=82,
        transform_state={"rotate_deg": 90, "flip_h": True, "flip_v": False},
    )
    assert isinstance(params, EditParams)
    assert params.resize_preset == "1000x1000"
    assert params.width == 1000 and params.height == 1000
    assert params.fit_mode == "contain_pad"
    assert params.pad_color == "transparent"
    assert params.crop_ratio == "4:3"
    assert params.ai_mode == "upscale_2x"
    assert params.upscale_factor == 2.0
    assert params.sharpness == 0.8
    assert params.clarity == 0.0
    assert params.brightness == 1.1
    assert params.contrast == 1.2
    assert params.saturation == 0.95
    assert params.denoise is True
    assert params.remove_bg is True
    assert params.watermark_site == "Shop1"
    assert params.output_format == "WEBP"
    assert params.quality == 82
    assert params.rotate_deg == 90
    assert params.flip_h is True
    assert params.flip_v is False

    p2 = studio.build_edit_params(
        "Giữ nguyên", None, None, "Giữ tỷ lệ vừa khung", "Gốc", "Làm nét (giữ cỡ)",
        0.0, 1.0, 1.0, 1.0, False, False,
        studio.WATERMARK_NONE, "Giữ định dạng gốc", 82,
    )
    assert p2.resize_preset == "keep"
    assert p2.width is None and p2.height is None
    assert p2.fit_mode == "fit"
    assert p2.ai_mode == "enhance_1x"
    assert p2.crop_ratio == "original"
    assert p2.watermark_site is None
    assert p2.output_format == "keep"


def test_format_meta_html_hides_jargon_and_shows_ai_only_when_used(tmp_path):
    orig = _make_sample_image(tmp_path / "orig.jpg", (400, 300))
    out = _make_sample_image(tmp_path / "out.jpg", (800, 600))

    std_res = EditResult(
        success=True,
        original_path=orig,
        output_path=out,
        orig_width=400,
        orig_height=300,
        orig_bytes=18534,
        orig_format="JPEG",
        new_width=800,
        new_height=600,
        new_bytes=63897,
        new_format="JPEG",
        upscale_engine="Tiêu chuẩn",
    )
    html_std = mini_ui.format_meta_html(orig, std_res)
    assert "400×300 (18.1 KB) -> 800×600 (62.4 KB)" in html_std
    assert "lanczos-unsharp" not in html_std.lower()
    assert "Real-ESRGAN AI" not in html_std

    ai_res = EditResult(
        success=True,
        original_path=orig,
        output_path=out,
        orig_width=400,
        orig_height=300,
        orig_bytes=18534,
        orig_format="JPEG",
        new_width=800,
        new_height=600,
        new_bytes=63897,
        new_format="JPEG",
        upscale_engine="Real-ESRGAN AI",
    )
    html_ai = mini_ui.format_meta_html(orig, ai_res)
    assert "Real-ESRGAN AI" in html_ai


def test_always_on_detail_comparison_with_safe_fallback(tmp_path):
    orig = _make_sample_image(tmp_path / "a.jpg", (300, 300))
    edited = _make_sample_image(tmp_path / "b.jpg", (600, 600))
    c1 = _make_sample_image(tmp_path / "c1.jpg", (420, 420))
    c2 = _make_sample_image(tmp_path / "c2.jpg", (420, 420))

    # No edited image -> returns (orig, orig)
    assert mini_ui.resolve_slider_pair(orig, "") == (orig, orig)
    assert mini_ui.resolve_slider_pair(None, "") is None

    # Edited image present -> always calls make_detail_comparison
    with patch.object(mini_ui.media_studio, "make_detail_comparison", return_value=(c1, c2)) as mock_cmp:
        assert mini_ui.resolve_slider_pair(orig, edited) == (c1, c2)
        mock_cmp.assert_called_once_with(orig, edited)

    # Failure in make_detail_comparison -> falls back safely to (orig, edited)
    with patch.object(mini_ui.media_studio, "make_detail_comparison", side_effect=RuntimeError("boom")):
        assert mini_ui.resolve_slider_pair(orig, edited) == (orig, edited)


def test_interactive_crop_preserves_extension_and_updates_states(tmp_path, monkeypatch):
    monkeypatch.setattr(mini_ui.media_studio, "STUDIO_DIR", tmp_path / "studio_crops")
    orig_png = _make_sample_image(tmp_path / "banner.png", (400, 300))
    cropped_src = _make_sample_image(tmp_path / "tmp_composite.webp", (180, 120))

    # Studio on_apply_crop with Gradio 6 ImageEditor dict payload -> preserves .png extension
    new_orig, new_ed, tf, sl, crop_ed, dl_upd, meta_html, st_html = studio.on_apply_crop(
        {"composite": cropped_src, "background": orig_png},
        orig_png,
        None,
    )
    assert new_orig and Path(new_orig).is_file()
    assert new_orig == new_ed
    assert Path(new_orig).suffix == ".png"
    assert tf == {"rotate_deg": 0, "flip_h": False, "flip_v": False}
    assert sl == (new_orig, new_orig)
    assert crop_ed == new_orig
    assert dl_upd["value"] == new_orig
    assert "180×120" in meta_html
    assert "Đã cắt ảnh" in st_html
    with Image.open(new_orig) as im:
        assert im.size == (180, 120)

    # Mini editor on_mini_apply_crop with PIL Image payload -> preserves .jpg extension
    orig_jpg = _make_sample_image(tmp_path / "photo.jpg", (500, 400))
    pil_crop = Image.new("RGBA", (220, 160), (20, 180, 90, 255))
    m_orig, m_ed, m_tf, m_sl, m_crop, m_meta, m_st = mini_ui.on_mini_apply_crop(
        {"composite": pil_crop, "background": orig_jpg},
        orig_jpg,
        None,
    )
    assert m_orig and Path(m_orig).is_file()
    assert m_orig == m_ed
    assert Path(m_orig).suffix == ".jpg"
    assert m_sl == (m_orig, m_orig)
    assert m_crop == m_orig
    assert "220×160" in m_meta
    assert "Đã cắt ảnh" in m_st
    with Image.open(m_orig) as im2:
        assert im2.size == (220, 160)


def test_local_upload_and_select(tmp_path):
    p1 = _make_sample_image(tmp_path / "one.jpg", (300, 200))
    p2 = _make_sample_image(tmp_path / "two.jpg", (400, 400))

    (
        files_state,
        picker_upd,
        active_orig,
        active_ed,
        wp_it,
        tf,
        slider_val,
        crop_val,
        dl_upd,
        meta_html,
        status_html,
    ) = studio.on_local_files_upload([p1, p2])
    assert files_state == [p1, p2]
    assert picker_upd["visible"] is True
    assert active_orig == p1
    assert active_ed == ""
    assert wp_it is None
    assert tf == {"rotate_deg": 0, "flip_h": False, "flip_v": False}
    assert slider_val == (p1, p1)
    assert crop_val == p1
    assert "300×200" in meta_html
    assert "Đã nạp 2 ảnh" in status_html

    sel_orig, sel_ed, sel_wp, sel_tf, sel_slider, sel_crop, _, sel_meta, sel_status = studio.on_select_local_file(
        "2. two.jpg", files_state
    )
    assert sel_orig == p2
    assert sel_slider == (p2, p2)
    assert sel_crop == p2
    assert "400×400" in sel_meta
    assert "two.jpg" in sel_status

    # Vertical Image List sync & click selection in Studio
    col_empty, vlist_empty = studio.sync_studio_vlist([], None)
    assert col_empty["visible"] is False
    assert "Chưa có ảnh" in vlist_empty

    col_filled, vlist_filled = studio.sync_studio_vlist(files_state, "1. one.jpg")
    assert col_filled["visible"] is True
    assert "one.jpg" in vlist_filled and "two.jpg" in vlist_filled
    assert 'data-wpa-target="wpa-studio-vlist"' in vlist_filled
    assert "Đang sửa" in vlist_filled

    clicked = studio.on_click_studio_vlist("1:1700000000", files_state)
    (
        c_picker_upd,
        c_orig,
        c_ed,
        c_wp,
        c_tf,
        c_slider,
        c_crop,
        _,
        c_meta,
        c_status,
        c_vlist,
    ) = clicked
    assert c_picker_upd["value"] == "2. two.jpg"
    assert c_orig == p2
    assert c_ed == ""
    assert c_wp is None
    assert c_tf == {"rotate_deg": 0, "flip_h": False, "flip_v": False}
    assert c_slider == (p2, p2)
    assert c_crop == p2
    assert "400×400" in c_meta
    assert "two.jpg" in c_status
    assert 'class="wpa-vlist-item active" data-wpa-target="wpa-studio-vlist" data-wpa-idx="1"' in c_vlist


def test_apply_edit_and_quick_transform_and_reset(tmp_path):
    orig = _make_sample_image(tmp_path / "src.jpg", (320, 240))
    out = _make_sample_image(tmp_path / "out.jpg", (640, 480))
    cmp_l = _make_sample_image(tmp_path / "cmp_l.jpg", (420, 420))
    cmp_r = _make_sample_image(tmp_path / "cmp_r.jpg", (420, 420))

    fake_res = EditResult(
        success=True,
        original_path=orig,
        output_path=out,
        orig_width=320,
        orig_height=240,
        orig_bytes=4096,
        orig_format="JPEG",
        new_width=640,
        new_height=480,
        new_bytes=8192,
        new_format="JPEG",
        upscale_engine="Real-ESRGAN AI",
    )

    inspector = (
        "Giữ nguyên", None, None, "Thêm viền trắng", "Gốc", "Phóng to 2x",
        0.0, 1.0, 1.0, 1.0, False, False, studio.WATERMARK_NONE, "Giữ định dạng gốc", 82,
    )

    with (
        patch.object(studio.media_studio, "edit_image", return_value=fake_res) as mock_edit,
        patch.object(mini_ui.media_studio, "make_detail_comparison", return_value=(cmp_l, cmp_r)),
    ):
        edited_path, slider_val, dl_upd, meta_html, status_html = studio.on_apply_edit(
            orig, None, None, *inspector
        )
        assert mock_edit.called
        assert edited_path == out
        assert slider_val == (cmp_l, cmp_r)
        assert dl_upd["value"] == out
        assert "640×480" in meta_html
        assert "Real-ESRGAN AI" in meta_html
        assert "Đã áp dụng chỉnh sửa" in status_html

        tf, ed2, sl2, _, _, _ = studio.on_quick_transform("rotate_cw", None, orig, None, *inspector)
        assert tf["rotate_deg"] == 90
        assert ed2 == out
        assert sl2 == (cmp_l, cmp_r)

        tf2, _, _, _, _, _ = studio.on_quick_transform("flip_h", tf, orig, None, *inspector)
        assert tf2["rotate_deg"] == 90
        assert tf2["flip_h"] is True

    reset_vals = studio.on_reset_all(orig, None)
    assert reset_vals[0] == {"rotate_deg": 0, "flip_h": False, "flip_v": False}
    assert reset_vals[1] == ""
    assert reset_vals[2] == (orig, orig)
    assert reset_vals[3] == orig
    assert reset_vals[7] == "Giữ nguyên"
    assert reset_vals[8] == 0
    assert reset_vals[9] == 0
    assert reset_vals[10] == "Thêm viền trắng"
    assert reset_vals[12] == "Tắt"
    assert reset_vals[13] == 0.0
    assert reset_vals[-1] == 82


def test_wp_plugin_url_library_replace_and_restore(tmp_path):
    local_wp = _make_sample_image(tmp_path / "hero.jpg", (800, 600))
    edited_wp = _make_sample_image(tmp_path / "hero_out.jpg", (1200, 900))
    item = RemoteMediaItem(
        id=42,
        title="Hero",
        url="https://example.com/wp-content/uploads/2026/05/hero.jpg",
        filename="hero.jpg",
        mime_type="image/jpeg",
        width=800,
        height=600,
        file_size=50000,
        date="2026-05-01",
    )

    with patch.object(
        studio.media_studio,
        "check_wp_replace_plugin",
        return_value={"installed": True, "version": "1.0.0", "message": "Sẵn sàng"},
    ):
        badge = studio.on_check_wp_plugin("Site A")
        assert "1.0.0" in badge

    with (
        patch.object(studio.media_studio, "lookup_wp_media_by_url", return_value=item),
        patch.object(studio.media_studio, "download_wp_media", return_value=local_wp),
    ):
        lp, ed, active_it, tf, sl, crop_ed, _, meta, st = studio.on_load_wp_by_url("Site A", item.url)
        assert lp == local_wp
        assert active_it == item
        assert sl == (local_wp, local_wp)
        assert crop_ed == local_wp
        assert "Giữ nguyên URL" in meta
        assert item.url in meta
        assert "Đã nạp từ WordPress" in st

    with patch.object(studio.media_studio, "list_wp_media", return_value=([item], 1)):
        df, items, picker, st = studio.on_load_wp_library("Site A", "hero", 1)
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 1
        assert df.iloc[0]["ID"] == 42
        assert items == [item]
        assert picker["value"].startswith("#42 - ")
        assert "1 ảnh" in st

    with patch.object(studio.media_studio, "download_wp_media", return_value=local_wp):
        lp2, _, it2, _, sl2, crop_ed2, _, meta2, _ = studio.on_select_wp_media(picker["value"], "Site A", items)
        assert lp2 == local_wp
        assert it2 == item
        assert sl2 == (local_wp, local_wp)
        assert crop_ed2 == local_wp
        assert item.url in meta2

    warn_st = studio.on_replace_wp_media("Site A", item, "")
    assert "Áp dụng chỉnh sửa" in warn_st

    with patch.object(
        studio.media_studio,
        "replace_wp_media_in_place",
        return_value={"success": True, "url": item.url, "url_preserved": True, "message": "OK"},
    ):
        ok_st = studio.on_replace_wp_media("Site A", item, edited_wp)
        assert "URL giữ nguyên 100%" in ok_st
        assert item.url in ok_st

    with patch.object(
        studio.media_studio,
        "restore_wp_media_backup",
        return_value={"success": True, "message": "Đã khôi phục"},
    ):
        rest_st = studio.on_restore_wp_media("Site A", item)
        assert "Đã khôi phục gốc" in rest_st

    with patch.object(studio.media_studio, "replace_wp_media_in_place", side_effect=ServiceError("Plugin chưa cài")):
        err_st = studio.on_replace_wp_media("Site A", item, edited_wp)
        assert "Plugin chưa cài" in err_st


def test_batch_local_and_batch_wp_replace(tmp_path):
    p1 = _make_sample_image(tmp_path / "a.jpg")
    p2 = _make_sample_image(tmp_path / "b.jpg")
    o1 = _make_sample_image(tmp_path / "a_out.jpg", (800, 800))

    inspector = (
        "800×800", 800, 800, "Thêm viền trắng", "Gốc", "Tắt",
        0.0, 1.0, 1.0, 1.0, False, False, studio.WATERMARK_NONE, "Giữ định dạng gốc", 82,
    )

    batch_results = [
        EditResult(True, p1, o1, 200, 150, 2048, "JPEG", 800, 800, 10240, "JPEG"),
        EditResult(False, p2, None, error="File lỗi"),
    ]
    with patch.object(studio.media_studio, "edit_image_batch", return_value=batch_results):
        gal, df, st = studio.on_batch_local([p1, p2], None, *inspector)
        assert len(gal) == 1
        assert len(df) == 2
        assert "1/2" in st

    item = RemoteMediaItem(
        id=9, title="Img", url="https://example.com/uploads/img.jpg",
        filename="img.jpg", mime_type="image/jpeg", width=500, height=500, file_size=12000, date="2026-05-01",
    )
    wp_batch_res = [
        {"id": 9, "url": item.url, "success": True, "message": "Đã thay thế"},
    ]
    with patch.object(studio.media_studio, "batch_replace_wp_media", return_value=wp_batch_res):
        df_wp, st_wp = studio.on_batch_wp_replace("Site A", [item], None, *inspector)
        assert len(df_wp) == 1
        assert df_wp.iloc[0]["ID"] == 9
        assert df_wp.iloc[0]["URL giữ nguyên"] == item.url
        assert "1/1" in st_wp


def test_real_end_to_end_edit_and_transform(tmp_path, monkeypatch):
    """Tích hợp thật qua services.media_studio -> core.image_enhancer không mock."""
    monkeypatch.setattr(studio.media_studio, "STUDIO_DIR", tmp_path / "studio_out")
    src = _make_sample_image(tmp_path / "product.jpg", (200, 100))

    inspector = (
        "800×800", 800, 800, "Thêm viền trắng", "Gốc", "Tắt",
        0.0, 1.0, 1.0, 1.0, False, False, studio.WATERMARK_NONE, "Giữ định dạng gốc", 82,
    )
    edited_path, slider_val, dl_upd, meta_html, status_html = studio.on_apply_edit(
        src, None, None, *inspector
    )
    assert edited_path and Path(edited_path).is_file()
    assert isinstance(slider_val, tuple) and len(slider_val) == 2
    assert Path(slider_val[0]).is_file() and Path(slider_val[1]).is_file()
    assert dl_upd["value"] == edited_path
    with Image.open(edited_path) as out_im:
        assert out_im.size == (800, 800)
    assert "800×800" in meta_html
    assert "Đã áp dụng chỉnh sửa" in status_html

    tf, ed_rot, _, _, _, _ = studio.on_quick_transform(
        "rotate_cw", None, src, None,
        "Giữ nguyên", None, None, "Thêm viền trắng", "Gốc", "Tắt",
        0.0, 1.0, 1.0, 1.0, False, False, studio.WATERMARK_NONE, "Giữ định dạng gốc", 82,
    )
    assert tf["rotate_deg"] == 90
    with Image.open(ed_rot) as rot_im:
        assert rot_im.size == (100, 200)


# ── Mini Image Editor (Create & History modes) ───────────────────────────────

def test_mini_editor_create_and_history_save_flows(tmp_path):
    p1 = _make_sample_image(tmp_path / "quat-1.jpg", (300, 200))
    p2 = _make_sample_image(tmp_path / "quat-2.jpg", (300, 200))
    ed1 = _make_sample_image(tmp_path / "quat-1-ed.jpg", (600, 400))
    ed2 = _make_sample_image(tmp_path / "quat-2-ed.jpg", (600, 400))

    # Sync paths (first load -> populates slider + crop_editor; identical list -> no-op)
    synced = mini_ui.sync_paths_to_mini([p1, p2], [], None)
    assert synced[0] == [p1, p2]
    assert synced[2] == p1
    assert synced[6] == p1  # crop_editor populated
    noop = mini_ui.sync_paths_to_mini([p1, p2], [p1, p2], "#1 - quat-1.jpg")
    assert all(isinstance(u, dict) and u.get("__type__") == "update" for u in noop)

    # Create mode: save one replaces exact index
    files_out, paths_out, picker_upd, active_orig, _, _, _, crop_ed, _, st = mini_ui.on_save_one_create(
        [p1, p2], "#2 - quat-2.jpg", ed2
    )
    assert files_out == [p1, ed2]
    assert paths_out == [p1, ed2]
    assert active_orig == ed2
    assert crop_ed == ed2
    assert "Đã lưu ảnh #2 vào bài" in st

    # Create mode: save all batch replaces all
    batch_res = [
        EditResult(True, p1, ed1, 300, 200, 1000, "JPEG", 600, 400, 2000, "JPEG"),
        EditResult(True, p2, ed2, 300, 200, 1000, "JPEG", 600, 400, 2000, "JPEG"),
    ]
    with patch.object(mini_ui.media_studio, "edit_image_batch", return_value=batch_res):
        files_all, paths_all, _, _, _, _, _, crop_all, _, st_all = mini_ui.on_save_all_create(
            [p1, p2], None, "Giữ nguyên", 0, 0, "Thêm viền trắng", "Phóng to 2x", 82
        )
        assert files_all == [ed1, ed2]
        assert paths_all == [ed1, ed2]
        assert crop_all == ed1
        assert "2/2" in st_all

    # History mode: save one & save all
    with patch.object(mini_ui.media_studio, "replace_post_image", return_value=[ed1, p2]) as mock_rep_one:
        gal_out, h_paths, _, _, _, _, _, h_crop, _, h_st = mini_ui.on_save_one_history(
            "#7 - Quạt (shop) [Đã lưu]", [p1, p2], "#1 - quat-1.jpg", ed1
        )
        mock_rep_one.assert_called_once_with(7, 0, ed1)
        assert gal_out == [ed1, p2]
        assert h_paths == [ed1, p2]
        assert h_crop == ed1
        assert "Đã lưu đè ảnh #1 vào kho" in h_st

    with (
        patch.object(mini_ui.media_studio, "edit_image_batch", return_value=batch_res),
        patch.object(mini_ui.media_studio, "replace_all_post_images", return_value=[ed1, ed2]) as mock_rep_all,
    ):
        gal_all, h_all_paths, _, _, _, _, _, h_all_crop, _, h_all_st = mini_ui.on_save_all_history(
            "#7 - Quạt (shop) [Đã lưu]", [p1, p2], None, "Giữ nguyên", 0, 0, "Thêm viền trắng", "Tắt", 82
        )
        mock_rep_all.assert_called_once_with(7, [ed1, ed2])
        assert gal_all == [ed1, ed2]
        assert h_all_paths == [ed1, ed2]
        assert h_all_crop == ed1
        assert "2/2" in h_all_st


def test_embedded_tabs_smoke():
    with (
        patch.object(tab_create.site_service, "list_site_names", return_value=["Shop A"]),
        patch.object(tab_create.template_service, "list_template_names", return_value=[]),
        patch.object(tab_history.site_service, "list_site_names", return_value=["Shop A"]),
        patch.object(tab_history.post_service, "list_posts", return_value=[]),
        patch.object(tab_remote.site_service, "list_site_names", return_value=["Shop A"]),
        patch.object(tab_remote.media_studio, "build_wp_plugin_zip", return_value=""),
    ):
        with gr.Blocks():
            c_comps = tab_create.build_tab_create()
            h_comps = tab_history.build_tab_history()
            r_comps = tab_remote.build_tab_remote()

    assert "image_input" in c_comps and "mini_editor" not in c_comps
    assert "images_gallery" in h_comps and "mini_editor" not in h_comps
    for key in ("site", "post_type", "status", "search", "page", "load_btn", "table", "info", "save_remote_btn", "trash_remote_btn"):
        assert key in r_comps
    assert "mini_editor" not in r_comps


# ── Tab Trên WordPress (Remote Manager + URL-Preserving Image Editor) ────────

def test_tab_remote_detail_update_trash_and_image_replace(tmp_path):
    local_feat = _make_sample_image(tmp_path / "feat.jpg", (600, 600))
    local_inline = _make_sample_image(tmp_path / "inline.jpg", (500, 400))
    edited_inline = _make_sample_image(tmp_path / "inline_ed.jpg", (1000, 800))

    page = RemotePage(
        items=[RemoteItem(id=101, title="Quạt đứng A", status="publish", url="https://s/p/101", modified="2026-05-01 10:00", type="product", local_post_id=3)],
        total=1,
        page=1,
        per_page=20,
    )
    with patch.object(tab_remote.sync_service, "list_remote", return_value=page):
        df, info_md, dd_upd, meta_list = tab_remote.load_remote_with_choices("Shop A", "Sản phẩm WooCommerce", "any", "", 1)
        assert len(df) == 1
        assert df.iloc[0]["WP ID"] == 101
        assert "#101 - Quạt đứng A" in dd_upd["value"]
        assert meta_list[0]["id"] == 101

    detail = RemoteItemDetail(
        id=101,
        title="Quạt đứng A",
        status="publish",
        url="https://s/p/101",
        edit_url="https://s/wp-admin/post.php?post=101&action=edit",
        modified="2026-05-01 10:00",
        type="product",
        content="<p>Mô tả</p><img src='https://s/uploads/inline.jpg'>",
        short_description="<p>Ngắn</p>",
        regular_price="2500000",
        sale_price="2200000",
        categories=["Quạt công nghiệp"],
        tags=["quạt đứng", "lõi đồng"],
        images=[
            RemoteImageRef(id=501, url="https://s/uploads/feat.jpg", alt="Feat", role="featured"),
            RemoteImageRef(id=None, url="https://s/uploads/inline.jpg", alt="Inline", role="inline"),
        ],
        local_post_id=3,
    )

    with (
        patch.object(tab_remote.sync_service, "get_remote_detail", return_value=detail),
        patch.object(tab_remote.media_studio, "download_wp_media", return_value=local_feat),
    ):
        opened = tab_remote.on_open_remote_detail("Shop A", "Sản phẩm WooCommerce", 101)
        assert opened[0]["visible"] is True
        assert opened[1] == detail
        assert opened[4] == "Quạt đứng A"
        assert opened[6]["visible"] is True  # price_row visible for product
        assert opened[7] == "2.500.000"
        assert opened[9] == "Quạt công nghiệp"
        assert opened[10] == "quạt đứng, lõi đồng"
        assert opened[20] == local_feat  # auto-downloaded first image
        assert "URL gốc được giữ nguyên" in opened[19]

    # Selecting inline image (id=None) resolves attachment via lookup_wp_media_by_url
    resolved_inline = RemoteMediaItem(
        id=777, title="inline", url="https://s/uploads/inline.jpg", filename="inline.jpg",
        mime_type="image/jpeg", width=500, height=400, file_size=20000, date="",
    )
    with (
        patch.object(tab_remote.media_studio, "lookup_wp_media_by_url", return_value=resolved_inline) as mock_lookup,
        patch.object(tab_remote.media_studio, "download_wp_media", return_value=local_inline),
    ):
        res = tab_remote.on_select_post_image("#2 [Trong bài] inline.jpg", "Shop A", detail.images)
        mock_lookup.assert_called_once_with("Shop A", "https://s/uploads/inline.jpg")
        url_html, lp, _, wp_it, _, sl = res[:6]
        assert lp == local_inline
        assert wp_it.id == 777
        assert "#777" in url_html
        assert sl == (local_inline, local_inline)

    # Replace inline image in-place preserving URL
    with patch.object(
        tab_remote.media_studio,
        "replace_wp_media_in_place",
        return_value={"success": True, "url": resolved_inline.url, "url_preserved": True},
    ):
        rep_st = tab_remote.on_replace_post_wp_image("Shop A", resolved_inline, edited_inline)
        assert "Đã ghi đè · URL giữ nguyên 100%" in rep_st
        assert resolved_inline.url in rep_st

    # Save remote edits
    with patch.object(tab_remote.sync_service, "update_remote_item", return_value=detail) as mock_upd:
        upd_detail, hdr, prev, save_st = tab_remote.on_save_remote_item(
            "Shop A", "Sản phẩm WooCommerce", detail,
            "Quạt mới", "draft", "3000000", "", "Quạt, Làm mát", "tag1, tag2", "<p>Ngắn</p>", "<p>Mới</p>",
        )
        mock_upd.assert_called_once()
        assert mock_upd.call_args.kwargs["category_names"] == ["Quạt", "Làm mát"]
        assert mock_upd.call_args.kwargs["tag_names"] == ["tag1", "tag2"]
        assert "Đã lưu lên WordPress" in save_st

    # Trash remote item
    with patch.object(tab_remote.sync_service, "trash_remote_item", return_value="Đã chuyển vào thùng rác") as mock_trash:
        chk, tr_st = tab_remote.on_trash_remote_item("Shop A", "Sản phẩm WooCommerce", detail, True)
        mock_trash.assert_called_once_with("Shop A", "Sản phẩm WooCommerce", 101, confirm=True)
        assert chk is False
        assert "Đã chuyển vào thùng rác" in tr_st


# ── App Shell (5 Top-Level Tabs) + Sticky Bars + Click-Image-to-Edit ─────────

def test_main_ui_five_top_level_tabs_and_subtabs(mem_db):
    demo = main_ui.create_app()
    cfg = demo.get_config_file()
    comps_by_id = {c["id"]: c for c in cfg["components"]}

    def _find_node(node, target_id):
        if node.get("id") == target_id:
            return node
        for ch in node.get("children", []):
            found = _find_node(ch, target_id)
            if found is not None:
                return found
        return None

    main_tabs_comp = next(
        c for c in cfg["components"]
        if c["type"] == "tabs" and "wpa-main-tabs" in (c.get("props", {}).get("elem_classes") or [])
    )
    main_tabs_node = _find_node(cfg["layout"], main_tabs_comp["id"])
    assert main_tabs_node is not None
    top_tab_labels = [
        comps_by_id[ch["id"]]["props"]["label"]
        for ch in main_tabs_node["children"]
        if comps_by_id[ch["id"]]["type"] == "tabitem"
    ]
    assert top_tab_labels == ["Tạo bài", "Crawl & Xào bài", "Kho bài", "Quản lý bài WP", "Hẹn đăng", "Cài đặt"]

    # Streamlined flat tabs: Tạo bài / Crawl & Xào bài / Kho bài / Quản lý bài WP / Hẹn đăng have ZERO nested sub-tabs; only Cài đặt has 2 sub-tabs
    subtab_map = {}
    for ch in main_tabs_node["children"]:
        parent_label = comps_by_id[ch["id"]]["props"]["label"]
        nested_tabs = [
            g for g in ch.get("children", [])
            if comps_by_id[g["id"]]["type"] == "tabs"
        ]
        if nested_tabs:
            subtab_map[parent_label] = [
                comps_by_id[st["id"]]["props"]["label"]
                for st in nested_tabs[0].get("children", [])
                if comps_by_id[st["id"]]["type"] == "tabitem"
            ]
    assert "Tạo bài" not in subtab_map
    assert "Crawl & Xào bài" not in subtab_map
    assert "Kho bài" not in subtab_map
    assert "Quản lý bài WP" not in subtab_map
    assert "Hẹn đăng" not in subtab_map
    assert subtab_map["Cài đặt"] == ["Website", "Mẫu prompt"]


def test_tab_create_sticky_bar_status_box_and_vertical_image_list(tmp_path):
    p1 = _make_sample_image(tmp_path / "img1.jpg", (300, 200))
    p2 = _make_sample_image(tmp_path / "img2.jpg", (400, 300))

    # Vertical Image List sync from picker & empty state
    vlist_empty = tab_create.sync_create_vlist_from_picker(None, [])
    assert "Chưa có ảnh" in vlist_empty

    vlist_one = tab_create.sync_create_vlist_from_picker("#1 - img1.jpg", [p1, p2])
    assert "img1.jpg" in vlist_one and "img2.jpg" in vlist_one
    assert "300×200" in vlist_one and "400×300" in vlist_one
    assert 'data-wpa-target="wpa-create-vlist"' in vlist_one
    assert 'class="wpa-vlist-item active" data-wpa-target="wpa-create-vlist" data-wpa-idx="0"' in vlist_one

    # Clicking row #2 in Vertical Image List selects image #2 in mini editor & highlights row #2
    v_res = tab_create.on_click_create_vlist("1:1700000001", [p1, p2], [p1, p2])
    paths_out, picker_upd, active_orig, active_ed, tf, sl, crop_ed, meta_html, st_html, vlist_two = v_res
    assert paths_out == [p1, p2]
    assert picker_upd["value"] == "#2 - img2.jpg"
    assert active_orig == p2
    assert active_ed == ""
    assert tf == {"rotate_deg": 0, "flip_h": False, "flip_v": False}
    assert sl == (p2, p2)
    assert crop_ed == p2
    assert "400×300" in meta_html
    assert "img2.jpg" in st_html
    assert 'class="wpa-vlist-item active" data-wpa-target="wpa-create-vlist" data-wpa-idx="1"' in vlist_two

    # Invalid click payload returns no-op updates
    noop = tab_create.on_click_create_vlist("99:1700000002", [p1, p2], [p1, p2])
    assert all(isinstance(u, dict) and u.get("__type__") == "update" for u in noop)

    # Backward-compatible gallery helpers remain intact
    empty_upd = tab_create.sync_create_images_gallery(None)
    assert empty_upd["visible"] is False and empty_upd["value"] == []
    filled_upd = tab_create.sync_create_images_gallery([p1, p2])
    assert filled_upd["visible"] is True and filled_upd["value"] == [p1, p2]

    # Layout verification: single clean screen (zero nested sub-tabs, zero image editor), vertical image preview list, sticky bar
    with (
        patch.object(tab_create.site_service, "list_site_names", return_value=["Shop A"]),
        patch.object(tab_create.template_service, "list_template_names", return_value=[]),
    ):
        with gr.Blocks() as demo:
            comps = tab_create.build_tab_create()
    assert comps["status_box"].placeholder == "Sẵn sàng"
    assert comps["status_box"].lines == 1
    assert comps["image_input"].height == 84
    assert "mini_editor" not in comps
    assert "create_vlist_html" in comps

    cfg = demo.get_config_file()

    # Zero nested sub-tabs inside streamlined Tạo bài
    tab_containers = [c for c in cfg["components"] if c["type"] == "tabs"]
    assert tab_containers == []

    def _find_node(node, target_id):
        if node.get("id") == target_id:
            return node
        for ch in node.get("children", []):
            found = _find_node(ch, target_id)
            if found is not None:
                return found
        return None

    # Verify sticky bottom bar
    sticky_rows = [
        c for c in cfg["components"]
        if c["type"] == "row" and "wpa-sticky-bar" in (c.get("props", {}).get("elem_classes") or [])
    ]
    assert len(sticky_rows) == 1

    sticky_node = _find_node(cfg["layout"], sticky_rows[0]["id"])
    sticky_child_ids = {ch["id"] for ch in sticky_node["children"]}
    for key in ("save_draft_btn", "publish_btn", "check_dup_btn"):
        assert comps[key]._id in sticky_child_ids


def test_tab_image_studio_sticky_action_bar():
    with (
        patch.object(studio.site_service, "list_site_names", return_value=["Shop A"]),
        patch.object(studio.media_studio, "build_wp_plugin_zip", return_value=""),
    ):
        with gr.Blocks() as demo:
            comps = studio.build_tab_image_studio()

    cfg = demo.get_config_file()
    sticky_rows = [
        c for c in cfg["components"]
        if c["type"] == "row" and "wpa-sticky-bar" in (c.get("props", {}).get("elem_classes") or [])
    ]
    assert len(sticky_rows) == 1

    def _find_node(node, target_id):
        if node.get("id") == target_id:
            return node
        for ch in node.get("children", []):
            found = _find_node(ch, target_id)
            if found is not None:
                return found
        return None

    sticky_node = _find_node(cfg["layout"], sticky_rows[0]["id"])
    sticky_child_ids = {ch["id"] for ch in sticky_node["children"]}
    for key in ("apply_btn", "download_btn", "replace_btn", "restore_btn", "status_html"):
        assert comps[key]._id in sticky_child_ids


def test_remote_edit_status_keeps_real_wordpress_status():
    """Mở bài đang bán rồi bấm Lưu không được âm thầm chuyển nó về Nháp."""
    for st in ("publish", "draft", "pending", "private"):
        upd = tab_remote._edit_status_update(st)
        assert upd["value"] == st and upd["choices"] == tab_remote._EDIT_STATUS_CHOICES
    fut = tab_remote._edit_status_update("future")
    assert fut["value"] == "future" and ("Hẹn giờ", "future") in fut["choices"]
