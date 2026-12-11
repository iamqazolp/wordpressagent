from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from core import image_enhancer
from core.image_enhancer import (
    AI_ENGINE_NAME,
    FALLBACK_ENGINE_NAME,
    RESIZE_PRESETS,
    STUDIO_DIR,
    EditParams,
    enhance_image,
    get_upscale_engine_name,
    make_detail_comparison,
    register_ai_upscaler,
)


def _make_sample_image(path: Path, size=(200, 100), color=(40, 120, 210), mode="RGB", fmt=None) -> Path:
    img = Image.new(mode, size, color)
    # Ve mot vung tuong phan o giua de test sharpness / clarity / flip / rotate / AI
    for x in range(size[0] // 4, size[0] // 2):
        for y in range(size[1] // 4, size[1] // 2):
            img.putpixel((x, y), (220, 60, 40, 255) if mode == "RGBA" else (220, 60, 40))
    save_fmt = fmt
    if save_fmt is None:
        ext = path.suffix.lower()
        save_fmt = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}.get(ext, "PNG")
    img.save(path, format=save_fmt)
    return path


def test_studio_dir_presets_and_defaults():
    assert STUDIO_DIR.exists()
    assert STUDIO_DIR.name == "studio_images"
    assert RESIZE_PRESETS == {
        "keep": None,
        "800x800": (800, 800),
        "1000x1000": (1000, 1000),
        "1200x1200": (1200, 1200),
        "1200x900": (1200, 900),
        "1920x1080": (1920, 1080),
        "custom": None,
    }
    p = EditParams()
    assert p.ai_mode == "off"
    assert p.sharpness == 0.0
    assert p.quality == 82
    assert get_upscale_engine_name() in (AI_ENGINE_NAME, FALLBACK_ENGINE_NAME)


def test_format_preserving_keep(tmp_path):
    for ext, expected_fmt in [(".jpg", "JPEG"), (".png", "PNG"), (".webp", "WEBP")]:
        src = _make_sample_image(tmp_path / f"item{ext}", size=(160, 120))
        res = enhance_image(src, EditParams(output_format="keep"), output_dir=tmp_path / "out")
        assert res.success is True
        assert res.output_path is not None
        out = Path(res.output_path)
        assert out.exists()
        assert out.suffix.lower() == ext
        assert res.orig_format == expected_fmt
        assert res.new_format == expected_fmt
        assert res.orig_width == 160 and res.orig_height == 120
        assert res.new_width == 160 and res.new_height == 120
        assert res.upscale_engine == FALLBACK_ENGINE_NAME
        with Image.open(out) as im:
            assert im.format == expected_fmt


def test_jpeg_default_quality_stays_compact(tmp_path):
    # Tao anh nhieu chi tiet ngau nhien de kiem tra kich thuoc JPEG giua quality 82 va 98
    img = Image.effect_noise((320, 240), 40.0).convert("RGB")
    src = tmp_path / "noisy.jpg"
    img.save(src, format="JPEG", quality=96, subsampling=0)

    r82 = enhance_image(src, EditParams(quality=82), output_dir=tmp_path / "out")
    r98 = enhance_image(src, EditParams(quality=98), output_dir=tmp_path / "out")
    assert r82.success and r98.success
    assert r82.new_bytes < r98.new_bytes


def test_explicit_format_conversion(tmp_path):
    src = _make_sample_image(tmp_path / "photo.png", size=(120, 90), mode="RGBA", color=(30, 80, 160, 200))
    res_jpg = enhance_image(src, EditParams(output_format="JPEG", quality=85), output_dir=tmp_path / "out")
    assert res_jpg.success and res_jpg.new_format == "JPEG"
    assert Path(res_jpg.output_path).suffix == ".jpg"

    res_webp = enhance_image(src, EditParams(output_format="WEBP", quality=88), output_dir=tmp_path / "out")
    assert res_webp.success and res_webp.new_format == "WEBP"
    assert Path(res_webp.output_path).suffix == ".webp"


def test_resize_presets_and_fit_modes(tmp_path):
    src = _make_sample_image(tmp_path / "wide.png", size=(400, 200))

    # contain_pad white
    r_pad = enhance_image(
        src,
        EditParams(resize_preset="800x800", fit_mode="contain_pad", pad_color="white"),
        output_dir=tmp_path / "out",
    )
    assert r_pad.success and (r_pad.new_width, r_pad.new_height) == (800, 800)
    with Image.open(r_pad.output_path) as im:
        assert im.getpixel((5, 5))[:3] == (255, 255, 255)

    # contain_pad transparent on PNG
    r_trans = enhance_image(
        src,
        EditParams(resize_preset="800x800", fit_mode="contain_pad", pad_color="transparent"),
        output_dir=tmp_path / "out",
    )
    assert r_trans.success and (r_trans.new_width, r_trans.new_height) == (800, 800)
    with Image.open(r_trans.output_path) as im:
        assert im.mode == "RGBA"
        assert im.getpixel((5, 5))[3] == 0

    # fit (thumbnail within bounds, keeps 2:1 ratio)
    r_fit = enhance_image(
        src,
        EditParams(resize_preset="custom", width=200, height=200, fit_mode="fit"),
        output_dir=tmp_path / "out",
    )
    assert r_fit.success and (r_fit.new_width, r_fit.new_height) == (200, 100)

    # cover (exact dimensions via center crop)
    r_cover = enhance_image(
        src,
        EditParams(resize_preset="custom", width=300, height=300, fit_mode="cover"),
        output_dir=tmp_path / "out",
    )
    assert r_cover.success and (r_cover.new_width, r_cover.new_height) == (300, 300)

    # stretch (exact dimensions)
    r_stretch = enhance_image(
        src,
        EditParams(resize_preset="custom", width=150, height=250, fit_mode="stretch"),
        output_dir=tmp_path / "out",
    )
    assert r_stretch.success and (r_stretch.new_width, r_stretch.new_height) == (150, 250)


def test_custom_resize_single_dimension(tmp_path):
    src = _make_sample_image(tmp_path / "rect.jpg", size=(300, 150))
    res = enhance_image(
        src,
        EditParams(resize_preset="custom", width=600, height=None, fit_mode="stretch"),
        output_dir=tmp_path / "out",
    )
    assert res.success and (res.new_width, res.new_height) == (600, 300)


@pytest.mark.parametrize(
    "ai_mode,expected",
    [
        ("enhance_1x", (100, 80)),
        ("upscale_2x", (200, 160)),
        ("upscale_4x", (400, 320)),
    ],
)
def test_ai_modes_with_keep_resize_preset(tmp_path, ai_mode, expected):
    src = _make_sample_image(tmp_path / "small.png", size=(100, 80))
    res = enhance_image(
        src,
        EditParams(ai_mode=ai_mode, resize_preset="keep"),
        output_dir=tmp_path / "out",
    )
    assert res.success
    assert (res.new_width, res.new_height) == expected
    assert res.upscale_engine == get_upscale_engine_name()


@pytest.mark.parametrize("factor,expected", [(1.5, (200, 160)), (2.0, (200, 160)), (4.0, (400, 320))])
def test_legacy_upscale_factor_backward_compat(tmp_path, factor, expected):
    src = _make_sample_image(tmp_path / "legacy.png", size=(100, 80))
    res = enhance_image(src, EditParams(upscale_factor=factor), output_dir=tmp_path / "out")
    assert res.success
    assert (res.new_width, res.new_height) == expected
    assert res.upscale_engine == get_upscale_engine_name()


def test_ai_upscale_then_target_resize(tmp_path):
    src = _make_sample_image(tmp_path / "prod.jpg", size=(120, 90))
    res = enhance_image(
        src,
        EditParams(ai_mode="upscale_2x", resize_preset="800x800", fit_mode="contain_pad"),
        output_dir=tmp_path / "out",
    )
    assert res.success
    assert res.upscale_engine == get_upscale_engine_name()
    assert (res.new_width, res.new_height) == (800, 800)


def test_pluggable_ai_upscaler_hook_and_fallback(tmp_path):
    src = _make_sample_image(tmp_path / "tiny.png", size=(50, 40))
    called = []

    def fake_ai(img: Image.Image, factor: float) -> Image.Image:
        called.append(factor)
        return img.resize((round(img.width * factor), round(img.height * factor)))

    try:
        register_ai_upscaler("fake-esrgan", fake_ai)
        assert get_upscale_engine_name() == "fake-esrgan"
        res = enhance_image(src, EditParams(upscale_factor=2.0), output_dir=tmp_path / "out")
        assert res.success
        assert res.upscale_engine == "fake-esrgan"
        assert (res.new_width, res.new_height) == (100, 80)
        assert called == [2.0]

        # Test fallback when AI upscaler errors -> human-readable "Tiêu chuẩn"
        register_ai_upscaler("broken-ai", lambda img, f: (_ for _ in ()).throw(RuntimeError("boom")))
        res_fb = enhance_image(src, EditParams(upscale_factor=2.0), output_dir=tmp_path / "out")
        assert res_fb.success
        assert res_fb.upscale_engine == FALLBACK_ENGINE_NAME
        assert (res_fb.new_width, res_fb.new_height) == (100, 80)
    finally:
        register_ai_upscaler("", None)


def test_make_detail_comparison(tmp_path):
    comp_dir = tmp_path / "comp"

    # 1. Landscape 1x (full-frame preserved, no 420x420 square chopping)
    orig_land = _make_sample_image(tmp_path / "land_orig.jpg", size=(600, 400))
    edit_land = _make_sample_image(tmp_path / "land_edit.jpg", size=(600, 400))
    l1, r1 = make_detail_comparison(orig_land, edit_land, crop_size=300, output_dir=comp_dir)
    assert Path(l1).is_file() and Path(r1).is_file()
    with Image.open(l1) as im1, Image.open(r1) as im2:
        assert im1.size == (600, 400)
        assert im2.size == (600, 400)
        # Pixel subject region at (1/4..1/2) stays aligned 1-to-1
        assert im1.getpixel((200, 150)) == im2.getpixel((200, 150))

    # 2. 2x upscale (same aspect ratio -> left scaled to exact edited dimensions)
    orig_2x = _make_sample_image(tmp_path / "u2_orig.png", size=(320, 200))
    edit_2x = _make_sample_image(tmp_path / "u2_edit.png", size=(640, 400))
    l2, r2 = make_detail_comparison(orig_2x, edit_2x, output_dir=comp_dir)
    with Image.open(l2) as im1, Image.open(r2) as im2:
        assert im1.size == (640, 400)
        assert im2.size == (640, 400)

    # 3. Oversized edited image (>1280px) -> capped to 1280px preserving exact aspect ratio
    orig_big = _make_sample_image(tmp_path / "big_orig.jpg", size=(800, 500))
    edit_big = _make_sample_image(tmp_path / "big_edit.jpg", size=(2400, 1500))
    l3, r3 = make_detail_comparison(orig_big, edit_big, output_dir=comp_dir)
    with Image.open(l3) as im1, Image.open(r3) as im2:
        assert im1.size == (1280, 800)
        assert im2.size == (1280, 800)

    # 4. Different aspect ratio (contain_pad landscape -> 1000x1000 white square)
    orig_wide = _make_sample_image(tmp_path / "wide_orig.png", size=(400, 200), color=(30, 90, 180))
    res_pad = enhance_image(
        orig_wide,
        EditParams(resize_preset="1000x1000", fit_mode="contain_pad", pad_color="white"),
        output_dir=tmp_path / "out",
    )
    assert res_pad.success and res_pad.output_path is not None
    l4, r4 = make_detail_comparison(orig_wide, res_pad.output_path, output_dir=comp_dir)
    with Image.open(l4) as im1, Image.open(r4) as im2:
        assert im1.size == (1000, 1000)
        assert im2.size == (1000, 1000)
        # Top padding band is neutral white on both; centered content aligns vertically
        assert im1.getpixel((10, 10))[:3] == (255, 255, 255)
        assert im2.getpixel((10, 10))[:3] == (255, 255, 255)
        # Interior of red subject box (x in 250..500, y in 375..500) and blue background align
        assert im1.getpixel((375, 437))[:3] == (220, 60, 40)
        assert im2.getpixel((375, 437))[:3] == (220, 60, 40)
        assert im1.getpixel((700, 500))[:3] == (30, 90, 180)
        assert im2.getpixel((700, 500))[:3] == (30, 90, 180)

    # 5. Transparent RGBA contain_pad -> centered on transparent canvas with matching size
    res_trans = enhance_image(
        orig_wide,
        EditParams(resize_preset="800x800", fit_mode="contain_pad", pad_color="transparent"),
        output_dir=tmp_path / "out",
    )
    assert res_trans.success and res_trans.output_path is not None
    l5, r5 = make_detail_comparison(orig_wide, res_trans.output_path, output_dir=comp_dir)
    with Image.open(l5) as im1, Image.open(r5) as im2:
        assert im1.size == (800, 800)
        assert im2.size == (800, 800)
        assert im1.mode == "RGBA" and im1.getpixel((10, 10))[3] == 0
        assert im2.mode == "RGBA" and im2.getpixel((10, 10))[3] == 0


def test_adjustments_and_transforms_preserve_alpha(tmp_path):
    src = _make_sample_image(tmp_path / "rgba.png", size=(200, 100), mode="RGBA", color=(60, 100, 180, 180))
    params = EditParams(
        sharpness=1.2,
        clarity=0.6,
        brightness=1.15,
        contrast=1.2,
        saturation=1.1,
        denoise=True,
        rotate_deg=90,
        flip_h=True,
        flip_v=True,
        crop_ratio="1:1",
        output_format="PNG",
    )
    res = enhance_image(src, params, output_dir=tmp_path / "out")
    assert res.success
    # Rotated 90 deg -> 100x200 -> cropped 1:1 -> 100x100
    assert (res.new_width, res.new_height) == (100, 100)
    with Image.open(res.output_path) as im:
        assert im.mode == "RGBA"
        assert im.getpixel((0, 0))[3] in (180, 255)


def test_exif_transpose_handled_safely(tmp_path):
    src = tmp_path / "exif_rot.jpg"
    img = Image.new("RGB", (120, 60), (20, 100, 200))
    exif = Image.Exif()
    exif[274] = 6  # Orientation: Rotate 90 CW
    img.save(src, format="JPEG", exif=exif)

    res = enhance_image(src, EditParams(), output_dir=tmp_path / "out")
    assert res.success
    assert (res.orig_width, res.orig_height) == (60, 120)
    assert (res.new_width, res.new_height) == (60, 120)


def test_watermark_and_remove_bg_delegation(tmp_path, monkeypatch):
    src = _make_sample_image(tmp_path / "prod.png", size=(300, 300))
    logo = _make_sample_image(tmp_path / "logo.png", size=(80, 40), mode="RGBA", color=(255, 0, 0, 200))

    rembg_called = []

    def fake_remove_bg(img, cache_key=None):
        rembg_called.append(cache_key)
        return img.convert("RGBA"), True

    monkeypatch.setattr(image_enhancer, "remove_background", fake_remove_bg)

    res = enhance_image(
        src,
        EditParams(remove_bg=True),
        output_dir=tmp_path / "out",
        watermark_path=logo,
        watermark_position="bottom-right",
        watermark_opacity=0.6,
    )
    assert res.success
    assert len(rembg_called) == 1
    assert Path(res.output_path).exists()


def test_missing_file_returns_clean_error(tmp_path):
    res = enhance_image(tmp_path / "does_not_exist.jpg", EditParams(), output_dir=tmp_path / "out")
    assert res.success is False
    assert res.output_path is None
    assert res.error and "Không tìm thấy" in res.error
