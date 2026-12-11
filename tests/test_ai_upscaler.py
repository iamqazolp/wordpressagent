from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from core import ai_upscaler

_HAS_ORT = ai_upscaler.is_ai_upscaler_available()
_SKIP_NO_ORT = pytest.mark.skipif(not _HAS_ORT, reason="onnxruntime is optional in slim builds")
from core.ai_upscaler import (
    AI_ENGINE_NAME,
    FALLBACK_ENGINE_NAME,
    MODEL_PATH,
    ai_upscale,
    ensure_model_downloaded,
    is_ai_upscaler_available,
    run_realesrgan_4x,
)


def _make_blurry_jpeg_image(size=(160, 120)) -> Image.Image:
    """Tao anh co chi tiet sac net roi lam mo + nen JPEG manh de kiem thu Real-ESRGAN."""
    hi = Image.new("RGB", (size[0] * 2, size[1] * 2), (235, 238, 242))
    draw = ImageDraw.Draw(hi)
    # Cac hinh khoi va duong soc tuong phan cao mo phong san pham/tem nhan
    draw.rectangle([30, 30, 150, 190], fill=(32, 72, 148), outline=(15, 25, 45), width=4)
    draw.ellipse([170, 40, 290, 160], fill=(210, 62, 48), outline=(30, 30, 30), width=4)
    for y in range(55, 175, 14):
        draw.line([(45, y), (135, y)], fill=(245, 245, 245), width=3)
    draw.line([(180, 195), (295, 195)], fill=(25, 130, 75), width=5)

    # Ha do phan giai, lam mo nhe va nen JPEG chat luong thap
    small = hi.resize(size, Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=0.8))
    buf = io.BytesIO()
    small.save(buf, format="JPEG", quality=38)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def _edge_sharpness(img: Image.Image) -> float:
    """Do do sac net canh trung binh (gradient magnitude tren kenh xam)."""
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    gx = np.abs(np.diff(gray, axis=1))
    gy = np.abs(np.diff(gray, axis=0))
    return float(gx.mean() + gy.mean())


def _laplacian_variance(img: Image.Image) -> float:
    """Do do sac net theo phuong sai toan tu Laplacian 4-lan can tren kenh xam."""
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    return float(np.var(lap))


@_SKIP_NO_ORT
def test_ai_upscaler_model_and_availability():
    assert is_ai_upscaler_available() is True
    model_file = ensure_model_downloaded()
    assert model_file == MODEL_PATH
    assert model_file.is_file()
    assert model_file.stat().st_size > 1_000_000


@_SKIP_NO_ORT
def test_realesrgan_real_inference_modes_and_sharpness():
    src = _make_blurry_jpeg_image((160, 120))
    src_lap = _laplacian_variance(src)

    # enhance_1x: giu dung kich thuoc 160x120 va tang ro ret do sac net (>= 1.6x Laplacian)
    img_1x, eng_1x = ai_upscale(src, "enhance_1x")
    assert eng_1x == AI_ENGINE_NAME
    assert img_1x.size == (160, 120)
    arr_1x = np.asarray(img_1x, dtype=np.float32)
    assert np.isfinite(arr_1x).all()
    lap_1x = _laplacian_variance(img_1x)
    assert lap_1x >= src_lap * 1.6, f"enhance_1x sharpness boost too weak: {src_lap:.1f} -> {lap_1x:.1f}"

    # upscale_2x: dung 320x240 va sac net hon noi suy bilinear
    img_2x, eng_2x = ai_upscale(src, "upscale_2x")
    assert eng_2x == AI_ENGINE_NAME
    assert img_2x.size == (320, 240)
    bilinear_2x = src.resize((320, 240), Image.Resampling.BILINEAR)
    assert _edge_sharpness(img_2x) > _edge_sharpness(bilinear_2x)

    # upscale_4x: dung 640x480 va sac net hon noi suy bilinear
    img_4x, eng_4x = ai_upscale(src, "upscale_4x")
    assert eng_4x == AI_ENGINE_NAME
    assert img_4x.size == (640, 480)
    arr_4x = np.asarray(img_4x, dtype=np.float32)
    assert np.isfinite(arr_4x).all()
    assert float(arr_4x.std()) > 5.0
    bilinear_4x = src.resize((640, 480), Image.Resampling.BILINEAR)
    assert _edge_sharpness(img_4x) > _edge_sharpness(bilinear_4x)


@_SKIP_NO_ORT
def test_realesrgan_small_image_and_rgba_transparency():
    # Anh nho hon kich thuoc 1 tile (128x128) + co kenh alpha RGBA
    rgba = Image.new("RGBA", (64, 48), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rgba)
    draw.rectangle([12, 10, 52, 38], fill=(200, 60, 40, 255))

    up4 = run_realesrgan_4x(rgba)
    assert up4.mode == "RGBA"
    assert up4.size == (256, 192)
    # Goc ngoai giu trong suot (alpha ~ 0), vung giua giu duc (alpha ~ 255)
    assert up4.getpixel((2, 2))[3] == 0
    assert up4.getpixel((128, 96))[3] == 255

    # ai_upscale enhance_1x va upscale_2x cung bao toan nguyen ven kenh alpha
    enh1, eng1 = ai_upscale(rgba, "enhance_1x")
    assert eng1 == AI_ENGINE_NAME
    assert enh1.mode == "RGBA" and enh1.size == (64, 48)
    assert enh1.getpixel((2, 2))[3] == 0
    assert enh1.getpixel((32, 24))[3] == 255

    enh2, eng2 = ai_upscale(rgba, "upscale_2x")
    assert eng2 == AI_ENGINE_NAME
    assert enh2.mode == "RGBA" and enh2.size == (128, 96)
    assert enh2.getpixel((2, 2))[3] == 0
    assert enh2.getpixel((64, 48))[3] == 255


def test_ai_upscale_fallback_when_unavailable(monkeypatch):
    src = _make_blurry_jpeg_image((120, 90))
    src_lap = _laplacian_variance(src)
    monkeypatch.setattr(ai_upscaler, "is_ai_upscaler_available", lambda: False)

    out_2x, eng_2x = ai_upscale(src, "upscale_2x")
    assert eng_2x == FALLBACK_ENGINE_NAME
    assert out_2x.size == (240, 180)
    assert _edge_sharpness(out_2x) > _edge_sharpness(src.resize((240, 180), Image.Resampling.BILINEAR))

    out_1x, eng_1x = ai_upscale(src, "enhance_1x")
    assert eng_1x == FALLBACK_ENGINE_NAME
    assert out_1x.size == (120, 90)
    assert _laplacian_variance(out_1x) > src_lap * 1.4

    out_off, eng_off = ai_upscale(src, "off")
    assert eng_off == FALLBACK_ENGINE_NAME
    assert out_off.size == (120, 90)


def test_ensure_model_downloaded_atomic(tmp_path, monkeypatch):
    target = tmp_path / "models" / "test_realesrgan.onnx"
    payload = b"ONNX" + b"\x01" * 1_050_000

    class _FakeResp:
        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size=131072):
            for i in range(0, len(payload), chunk_size):
                yield payload[i : i + chunk_size]

    monkeypatch.setattr(ai_upscaler, "MODEL_PATH", target)
    monkeypatch.setattr(ai_upscaler, "MODEL_URL", "https://example.test/model.onnx")
    monkeypatch.setattr(ai_upscaler.requests, "get", lambda *a, **k: _FakeResp())

    saved = ensure_model_downloaded(timeout=10)
    assert saved == target
    assert target.is_file()
    assert target.stat().st_size == len(payload)
    # Khong de sot file .tmp
    assert not list(target.parent.glob("*.tmp"))


@_SKIP_NO_ORT
def test_realesrgan_loads_from_vietnamese_unicode_path(tmp_path, monkeypatch):
    import shutil

    real_model = ensure_model_downloaded()
    unicode_model = tmp_path / "Người Dùng Test" / "WordPress Agent" / "models" / "realesr-general-x4v3.onnx"
    unicode_model.parent.mkdir(parents=True)
    shutil.copy2(real_model, unicode_model)

    ai_upscaler._reset_session()
    monkeypatch.setattr(ai_upscaler, "MODEL_PATH", unicode_model)
    try:
        src = _make_blurry_jpeg_image((120, 90))
        out, engine = ai_upscale(src, "enhance_1x")
        assert engine == AI_ENGINE_NAME
        assert out.size == (120, 90)
    finally:
        ai_upscaler._reset_session()
