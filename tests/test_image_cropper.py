"""Tests for the 60fps interactive visual cropper & streamlined Studio auto-preview."""
from __future__ import annotations

import json
from pathlib import Path
from PIL import Image

from ui import image_cropper as cropper
from ui import tab_image_studio as studio


def _make_img(path: Path, size: tuple[int, int] = (400, 300), color=(40, 120, 220)) -> str:
    im = Image.new("RGB", size, color)
    im.save(path)
    return str(path)


def test_render_interactive_cropper_empty_and_loaded(tmp_path):
    empty_html = cropper.render_interactive_cropper(None)
    assert "Chưa có ảnh để cắt" in empty_html

    img_path = _make_img(tmp_path / "demo.jpg", (800, 600))
    loaded_html = cropper.render_interactive_cropper(img_path, bridge_elem_id="test-crop-bridge")
    assert 'data-bridge="test-crop-bridge"' in loaded_html
    assert 'data-orig-w="800"' in loaded_html
    assert 'data-orig-h="600"' in loaded_html
    assert "data-ratio=\"1:1\"" in loaded_html
    assert "Cắt &amp; Áp dụng" in loaded_html
    assert "data:image/jpeg;base64," in loaded_html


def test_parse_crop_box_payload_and_full_res_crop(tmp_path, monkeypatch):
    monkeypatch.setattr(cropper.media_studio, "STUDIO_DIR", tmp_path / "studio_out")
    src = _make_img(tmp_path / "product.png", (1000, 500))

    assert cropper.parse_crop_box_payload("") is None
    assert cropper.parse_crop_box_payload("not-json") is None
    box = cropper.parse_crop_box_payload(json.dumps({"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.6}))
    assert box == (0.1, 0.2, 0.5, 0.6)

    out_path = cropper.crop_image_by_normalized_box(src, box)
    assert Path(out_path).is_file()
    assert Path(out_path).suffix == ".png"
    with Image.open(out_path) as im:
        assert im.size == (500, 300)


def test_studio_on_apply_visual_crop_switches_back_to_compare(tmp_path, monkeypatch):
    monkeypatch.setattr(cropper.media_studio, "STUDIO_DIR", tmp_path / "studio_out")
    src = _make_img(tmp_path / "item.jpg", (600, 400))
    payload = json.dumps({"x": 0.25, "y": 0.25, "w": 0.5, "h": 0.5})

    res = studio.on_apply_visual_crop(payload, src, None)
    new_orig, new_ed, tf, sl, cropper_html, crop_ed, dl_upd, meta_html, status_html, tabs_upd = res
    assert Path(new_orig).is_file() and new_orig == new_ed
    assert tf == {"rotate_deg": 0, "flip_h": False, "flip_v": False}
    assert sl == (new_orig, new_orig)
    assert 'data-orig-w="300"' in cropper_html
    assert 'data-orig-h="200"' in cropper_html
    assert dl_upd["value"] == new_orig
    assert "300×200" in meta_html
    assert "Đã cắt ảnh" in status_html
    assert getattr(tabs_upd, "selected", None) == "studio-compare" or (
        isinstance(tabs_upd, dict) and tabs_upd.get("selected") == "studio-compare"
    )


def test_studio_on_auto_preview_fast_vs_ai_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(studio.media_studio, "STUDIO_DIR", tmp_path / "studio_out")
    src = _make_img(tmp_path / "fast.jpg", (400, 200))

    fast_inspector = (
        "800×800", 800, 800, "Thêm viền trắng", "Gốc", "Tắt",
        0.0, 1.0, 1.0, 1.0, False, False, studio.WATERMARK_NONE, "WEBP", 85,
    )
    ed, sl, dl, meta, st = studio.on_auto_preview(src, None, None, *fast_inspector)
    assert ed and Path(ed).is_file() and Path(ed).suffix == ".webp"
    assert dl["value"] == ed
    assert "800×800" in meta

    # Heavy AI mode does NOT auto-run on slider/radio tweak — prompts explicit click instead
    ai_inspector = (
        "Giữ nguyên", 0, 0, "Thêm viền trắng", "Gốc", "Phóng to 2x",
        0.0, 1.0, 1.0, 1.0, False, False, studio.WATERMARK_NONE, "Giữ định dạng gốc", 82,
    )
    ed_ai, _, _, _, st_ai = studio.on_auto_preview(src, None, None, *ai_inspector)
    assert isinstance(ed_ai, dict) and ed_ai.get("__type__") == "update"
    assert "Chạy làm nét AI" in st_ai
