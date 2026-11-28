"""
core/image_enhancer.py
Engine xu ly va nang cap chat luong anh cho Image Studio:
- Phong to & lam net bang AI cuc bo Real-ESRGAN (ONNX Runtime) voi che do:
  off | enhance_1x | upscale_2x | upscale_4x (tu dong fallback noi suy Lanczos Tieu chuan khi can)
- Resize chinh xac theo preset / custom voi cac che do fit: contain_pad, fit, cover, stretch
- Tinh chinh anh sang, tuong phan, bao hoa, clarity, do sac net (chi chay khi thay doi khoi mac dinh)
- Tuy chon tach nen (rembg), khu nhieu, xoay/lat/cat va dong dau watermark
- Tao cap anh soi chi tiet 100% (make_detail_comparison) de so sanh truoc/sau
- Luu giu nguyen dinh dang goc (output_format="keep") de giu nguyen URL WordPress khi ghi de
"""
from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from core import ai_upscaler
from core.ai_upscaler import (
    AI_ENGINE_NAME,
    FALLBACK_ENGINE_NAME,
    is_ai_upscaler_available,
)
from core.image_processor import (
    apply_watermark,
    crop_image_ratio,
    is_rembg_available,
    remove_background,
)
from db.database import DATA_DIR

logger = logging.getLogger(__name__)

STUDIO_DIR = DATA_DIR / "studio_images"
STUDIO_DIR.mkdir(parents=True, exist_ok=True)

MAX_IMAGE_SIDE = 8192

RESIZE_PRESETS: dict[str, tuple[int, int] | None] = {
    "keep": None,
    "800x800": (800, 800),
    "1000x1000": (1000, 1000),
    "1200x1200": (1200, 1200),
    "1200x900": (1200, 900),
    "1920x1080": (1920, 1080),
    "custom": None,
}

_EXT_TO_FORMAT: dict[str, tuple[str, str]] = {
    ".jpg": ("JPEG", ".jpg"),
    ".jpeg": ("JPEG", ".jpeg"),
    ".png": ("PNG", ".png"),
    ".webp": ("WEBP", ".webp"),
}

_FORMAT_TO_EXT: dict[str, tuple[str, str]] = {
    "JPEG": ("JPEG", ".jpg"),
    "JPG": ("JPEG", ".jpg"),
    "PNG": ("PNG", ".png"),
    "WEBP": ("WEBP", ".webp"),
}


@dataclass
class EditParams:
    resize_preset: str = "keep"
    width: int | None = None
    height: int | None = None
    fit_mode: str = "contain_pad"
    pad_color: str = "white"
    ai_mode: str = "off"  # "off" | "enhance_1x" | "upscale_2x" | "upscale_4x"
    upscale_factor: float = 1.0  # Tuong thich nguoc khi ai_mode == "off"
    sharpness: float = 0.0
    clarity: float = 0.0
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    denoise: bool = False
    rotate_deg: int = 0
    flip_h: bool = False
    flip_v: bool = False
    crop_ratio: str = "original"
    remove_bg: bool = False
    watermark_site: str | None = None
    output_format: str = "keep"
    quality: int = 82


@dataclass
class EditResult:
    success: bool
    original_path: str
    output_path: str | None = None
    orig_width: int = 0
    orig_height: int = 0
    orig_bytes: int = 0
    orig_format: str = ""
    new_width: int = 0
    new_height: int = 0
    new_bytes: int = 0
    new_format: str = ""
    upscale_engine: str = FALLBACK_ENGINE_NAME
    error: str | None = None


# Hook mo rong cho backend AI upscaler tuy chon (uu tien neu duoc dang ky trong runtime/test)
_custom_ai_upscaler: tuple[str, Callable[[Image.Image, float], Image.Image]] | None = None


def register_ai_upscaler(
    name: str,
    fn: Callable[[Image.Image, float], Image.Image] | None,
) -> None:
    """Dang ky (hoac go bo khi fn=None) backend AI upscaler tuy chon."""
    global _custom_ai_upscaler
    if fn is None:
        _custom_ai_upscaler = None
    else:
        _custom_ai_upscaler = (name, fn)


def get_upscale_engine_name() -> str:
    """Tra ve ten engine upscale than thien voi nguoi dung dang san sang."""
    if _custom_ai_upscaler is not None:
        return _custom_ai_upscaler[0]
    if is_ai_upscaler_available():
        return AI_ENGINE_NAME
    return FALLBACK_ENGINE_NAME


def _normalize_mode(img: Image.Image) -> Image.Image:
    """Chuan hoa che do mau sang RGB hoac RGBA (giu trong suot neu co)."""
    if img.mode in ("RGBA", "LA", "PA"):
        return img.convert("RGBA")
    if img.mode == "P" and "transparency" in img.info:
        return img.convert("RGBA")
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def _apply_rgb_preserving_alpha(
    img: Image.Image,
    fn: Callable[[Image.Image], Image.Image],
) -> Image.Image:
    """Ap dung bo loc len kenh RGB va giu nguyen kenh Alpha neu co."""
    if img.mode == "RGBA":
        r, g, b, a = img.split()
        rgb = Image.merge("RGB", (r, g, b))
        processed = fn(rgb).convert("RGB")
        pr, pg, pb = processed.split()
        return Image.merge("RGBA", (pr, pg, pb, a))
    return fn(img.convert("RGB"))


def _apply_denoise(img: Image.Image) -> Image.Image:
    """Khu nhieu nhe bang loc trung vi 3x3 hoa tron giu bien canh."""
    def _filter(rgb: Image.Image) -> Image.Image:
        smoothed = rgb.filter(ImageFilter.MedianFilter(size=3))
        return Image.blend(rgb, smoothed, 0.55)

    return _apply_rgb_preserving_alpha(img, _filter)


def _upscale_multipass_lanczos(img: Image.Image, factor: float) -> Image.Image:
    """Phong to noi suy Lanczos nhieu buoc khi fallback khong dung AI."""
    factor = max(1.0, min(4.0, float(factor)))
    if factor <= 1.001:
        return img

    orig_w, orig_h = img.size
    target_w = min(MAX_IMAGE_SIDE, max(1, round(orig_w * factor)))
    target_h = min(MAX_IMAGE_SIDE, max(1, round(orig_h * factor)))
    if target_w <= orig_w and target_h <= orig_h:
        return img

    effective_factor = max(target_w / orig_w, target_h / orig_h)
    steps = max(1, math.ceil(math.log(effective_factor) / math.log(1.5)))

    current = img
    for step in range(1, steps + 1):
        if step == steps:
            next_w, next_h = target_w, target_h
        else:
            frac = step / steps
            step_scale = effective_factor ** frac
            next_w = min(target_w, max(1, round(orig_w * step_scale)))
            next_h = min(target_h, max(1, round(orig_h * step_scale)))
        current = current.resize((next_w, next_h), Image.Resampling.LANCZOS)
    return current


def _resolve_effective_ai_mode(params: EditParams) -> str:
    """
    Xac dinh ai_mode thuc te tu EditParams:
    - Neu ai_mode != "off": dung dung ai_mode
    - Neu ai_mode == "off" va upscale_factor > 1.001 (tuong thich nguoc):
      >= 3.0 -> "upscale_4x", con lai -> "upscale_2x"
    """
    mode = (params.ai_mode or "off").strip().lower()
    if mode in ("enhance_1x", "upscale_2x", "upscale_4x"):
        return mode
    factor = float(params.upscale_factor or 1.0)
    if factor > 1.001:
        return "upscale_4x" if factor >= 3.0 else "upscale_2x"
    return "off"


def upscale_image(img: Image.Image, factor: float) -> tuple[Image.Image, str]:
    """
    Phong to anh theo he so (1.0 - 4.0) (giu tuong thich nguoc).
    Uu tien custom hook neu da dang ky, tiep theo la Real-ESRGAN AI, cuoi cung fallback Tieu chuan.
    """
    factor = max(1.0, min(4.0, float(factor)))
    if factor <= 1.001:
        return img, FALLBACK_ENGINE_NAME

    if _custom_ai_upscaler is not None:
        engine_name, fn = _custom_ai_upscaler
        try:
            out = fn(img, factor)
            if isinstance(out, Image.Image):
                return _normalize_mode(out), engine_name
        except Exception as e:
            logger.warning("Lỗi AI upscaler (%s), chuyển về %s: %s", engine_name, FALLBACK_ENGINE_NAME, e)
        return _upscale_multipass_lanczos(img, factor), FALLBACK_ENGINE_NAME

    ai_mode = "upscale_4x" if factor >= 3.0 else "upscale_2x"
    return ai_upscaler.ai_upscale(img, ai_mode)


def _apply_ai_enhancement(img: Image.Image, params: EditParams) -> tuple[Image.Image, str]:
    """Chay buoc AI Lam net / Phong to theo EditParams."""
    effective_mode = _resolve_effective_ai_mode(params)
    if effective_mode == "off":
        return img, FALLBACK_ENGINE_NAME

    # Neu nguoi goi dang ky custom hook (vd trong test hoac plugin ngoai)
    if _custom_ai_upscaler is not None:
        engine_name, fn = _custom_ai_upscaler
        raw_mode = (params.ai_mode or "off").strip().lower()
        if raw_mode == "enhance_1x":
            hook_factor = 1.0
        elif raw_mode == "upscale_2x":
            hook_factor = 2.0
        elif raw_mode == "upscale_4x":
            hook_factor = 4.0
        else:
            hook_factor = max(1.0, min(4.0, float(params.upscale_factor or 1.0)))
        try:
            out = fn(img, hook_factor)
            if isinstance(out, Image.Image):
                return _normalize_mode(out), engine_name
        except Exception as e:
            logger.warning("Lỗi custom AI upscaler (%s), chuyển về %s: %s", engine_name, FALLBACK_ENGINE_NAME, e)
        if hook_factor > 1.001:
            return _upscale_multipass_lanczos(img, hook_factor), FALLBACK_ENGINE_NAME
        return img, FALLBACK_ENGINE_NAME

    out, engine = ai_upscaler.ai_upscale(img, effective_mode)
    return _normalize_mode(out), engine


def _parse_pad_rgb(pad_color: str) -> tuple[int, int, int]:
    """Chuyen mau nen pad sang RGB; mac dinh trang (255, 255, 255)."""
    c = (pad_color or "white").strip().lower()
    if c == "white":
        return (255, 255, 255)
    if c == "black":
        return (0, 0, 0)
    if c.startswith("#") and len(c) == 7:
        try:
            return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))
        except ValueError:
            pass
    return (255, 255, 255)


def _resolve_target_size(
    current_w: int,
    current_h: int,
    preset: str,
    width: int | None,
    height: int | None,
) -> tuple[int, int] | None:
    """Xac dinh kich thuoc dich (w, h) tu preset hoac custom. Tra None neu giu nguyen."""
    preset_key = (preset or "keep").strip().lower()
    if preset_key == "keep":
        return None

    if preset_key in RESIZE_PRESETS and RESIZE_PRESETS[preset_key] is not None:
        return RESIZE_PRESETS[preset_key]

    w = int(width) if width is not None and int(width) > 0 else None
    h = int(height) if height is not None and int(height) > 0 else None
    if w is None and h is None:
        return None
    if w is not None and h is None:
        h = max(1, round(current_h * (w / max(1, current_w))))
    elif h is not None and w is None:
        w = max(1, round(current_w * (h / max(1, current_h))))

    assert w is not None and h is not None
    return (
        max(1, min(MAX_IMAGE_SIDE, w)),
        max(1, min(MAX_IMAGE_SIDE, h)),
    )


def resize_with_mode(
    img: Image.Image,
    target_w: int,
    target_h: int,
    fit_mode: str = "contain_pad",
    pad_color: str = "white",
) -> Image.Image:
    """Resize anh theo che do fit_mode: contain_pad | fit | cover | stretch."""
    target_w = max(1, min(MAX_IMAGE_SIDE, int(target_w)))
    target_h = max(1, min(MAX_IMAGE_SIDE, int(target_h)))
    mode = (fit_mode or "contain_pad").strip().lower()

    if mode == "stretch":
        return img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    if mode == "cover":
        return ImageOps.fit(
            img,
            (target_w, target_h),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )

    if mode == "fit":
        copy = img.copy()
        copy.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)
        return copy

    # Mac dinh: contain_pad (giu ty le, can giua tren nen trang hoac trong suot)
    orig_w, orig_h = img.size
    scale = min(target_w / max(1, orig_w), target_h / max(1, orig_h))
    scaled_w = max(1, min(target_w, round(orig_w * scale)))
    scaled_h = max(1, min(target_h, round(orig_h * scale)))
    resized = img.resize((scaled_w, scaled_h), Image.Resampling.LANCZOS)

    offset_x = (target_w - scaled_w) // 2
    offset_y = (target_h - scaled_h) // 2

    if (pad_color or "").strip().lower() == "transparent":
        canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        rgba_src = resized.convert("RGBA")
        canvas.paste(rgba_src, (offset_x, offset_y), rgba_src)
        return canvas

    bg_rgb = _parse_pad_rgb(pad_color)
    canvas = Image.new("RGB", (target_w, target_h), bg_rgb)
    if resized.mode == "RGBA":
        canvas.paste(resized, (offset_x, offset_y), resized.split()[-1])
    else:
        canvas.paste(resized.convert("RGB"), (offset_x, offset_y))
    return canvas


def _apply_adjustments(img: Image.Image, params: EditParams) -> Image.Image:
    """Ap dung do sang, tuong phan, bao hoa, clarity va do sac net (chi khi khac mac dinh)."""
    brightness = max(0.5, min(1.8, float(params.brightness)))
    contrast = max(0.5, min(1.8, float(params.contrast)))
    saturation = max(0.5, min(1.8, float(params.saturation)))
    clarity = max(0.0, min(1.0, float(params.clarity)))
    sharpness = max(0.0, min(2.0, float(params.sharpness)))

    needs_color = (
        abs(brightness - 1.0) > 1e-3
        or abs(contrast - 1.0) > 1e-3
        or abs(saturation - 1.0) > 1e-3
        or clarity > 1e-3
        or sharpness > 1e-3
    )
    if not needs_color:
        return img

    def _enhance_rgb(rgb: Image.Image) -> Image.Image:
        out = rgb
        if abs(brightness - 1.0) > 1e-3:
            out = ImageEnhance.Brightness(out).enhance(brightness)
        if abs(contrast - 1.0) > 1e-3:
            out = ImageEnhance.Contrast(out).enhance(contrast)
        if abs(saturation - 1.0) > 1e-3:
            out = ImageEnhance.Color(out).enhance(saturation)
        if clarity > 1e-3:
            radius = max(5, min(20, min(out.width, out.height) // 40))
            percent = max(1, int(round(clarity * 90)))
            out = out.filter(
                ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=2)
            )
        if sharpness > 1e-3:
            percent = max(1, int(round(sharpness * 150)))
            out = out.filter(
                ImageFilter.UnsharpMask(radius=1.5, percent=percent, threshold=2)
            )
        return out

    return _apply_rgb_preserving_alpha(img, _enhance_rgb)


def resolve_output_format(
    input_path: Path,
    orig_pil_format: str | None,
    requested_format: str,
) -> tuple[str, str]:
    """
    Xac dinh (PIL_FORMAT, file_extension).
    Khi requested_format == 'keep', giu dung dinh dang va duoi file goc (.jpg -> .jpg, .png -> .png, .webp -> .webp).
    """
    req = (requested_format or "keep").strip().upper()
    if req == "KEEP":
        ext = input_path.suffix.lower()
        if ext in _EXT_TO_FORMAT:
            return _EXT_TO_FORMAT[ext]
        pil_fmt = (orig_pil_format or "").upper()
        if pil_fmt in _FORMAT_TO_EXT:
            return _FORMAT_TO_EXT[pil_fmt]
        return ("JPEG", ".jpg")

    if req in _FORMAT_TO_EXT:
        return _FORMAT_TO_EXT[req]
    return ("JPEG", ".jpg")


def save_image_with_format(
    img: Image.Image,
    out_path: Path,
    pil_format: str,
    quality: int = 82,
) -> None:
    """Luu anh dung dinh dang va kenh mau an toan; JPEG chi dung subsampling=0 khi quality >= 95."""
    q = max(60, min(100, int(quality)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = pil_format.upper()

    if fmt == "JPEG":
        if img.mode in ("RGBA", "LA", "PA", "P"):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[-1])
            final = bg
        else:
            final = img.convert("RGB")
        subsampling = 0 if q >= 95 else 2
        final.save(out_path, format="JPEG", quality=q, optimize=True, subsampling=subsampling)
    elif fmt == "PNG":
        final = img if img.mode in ("RGB", "RGBA") else _normalize_mode(img)
        final.save(out_path, format="PNG", optimize=True)
    elif fmt == "WEBP":
        final = img if img.mode in ("RGB", "RGBA") else _normalize_mode(img)
        final.save(out_path, format="WEBP", quality=q, method=4)
    else:
        final = img.convert("RGB")
        final.save(out_path, format="JPEG", quality=q, optimize=True, subsampling=2)


def enhance_image(
    input_path: str | Path,
    params: EditParams | None = None,
    output_dir: str | Path | None = None,
    watermark_path: str | Path | None = None,
    watermark_position: str = "bottom-right",
    watermark_opacity: float = 0.7,
    preserve_filename: bool = False,
) -> EditResult:
    """
    Chay tron bo pipeline xu ly anh cho Image Studio va tra ve EditResult:
    1. Xoay / Lat / Cat ty le
    2. Tach nen (tuy chon)
    3. Khu nhieu (tuy chon)
    4. AI Upscale / Lam net (ai_mode -> Real-ESRGAN AI)
    5. Resize khung dich (chi chay khi resize_preset != "keep")
    6. Mau sac / Tuong phan / Do sang / Clarity / Do sac net (chi khi khac mac dinh)
    7. Watermark (tuy chon)
    8. Luu file giu nguyen dinh dang goc
    """
    inp = Path(input_path)
    cfg = params or EditParams()

    if not inp.is_file():
        return EditResult(
            success=False,
            original_path=str(input_path),
            error=f"Không tìm thấy file ảnh: {inp.name}",
            upscale_engine=FALLBACK_ENGINE_NAME,
        )

    out_dir = Path(output_dir) if output_dir else STUDIO_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    orig_bytes = inp.stat().st_size

    try:
        with Image.open(inp) as raw_img:
            raw_format = (raw_img.format or "").upper()
            try:
                working = ImageOps.exif_transpose(raw_img)
            except Exception as e:
                logger.debug("Bỏ qua lỗi EXIF transpose: %s", e)
                working = raw_img.copy()

            working = _normalize_mode(working)
            orig_w, orig_h = working.size

        orig_fmt_resolved, _ = resolve_output_format(inp, raw_format, "keep")

        # 1. Xoay, lat & cat ty le
        rot = int(cfg.rotate_deg or 0) % 360
        if rot:
            working = working.rotate(-rot, expand=True)
        if cfg.flip_h:
            working = ImageOps.mirror(working)
        if cfg.flip_v:
            working = ImageOps.flip(working)
        if cfg.crop_ratio and cfg.crop_ratio not in ("original", "keep"):
            working = crop_image_ratio(working, ratio=cfg.crop_ratio)

        # 2. Tach nen (tuy chon)
        if cfg.remove_bg:
            st = inp.stat()
            cache_key = (
                str(inp.resolve()),
                st.st_mtime_ns,
                st.st_size,
                rot,
                cfg.flip_h,
                cfg.flip_v,
                cfg.crop_ratio,
            )
            working, _ = remove_background(working, cache_key=cache_key)

        # 3. Khu nhieu (tuy chon)
        if cfg.denoise:
            working = _apply_denoise(working)

        # 4. AI Upscale / Lam net
        working, used_engine = _apply_ai_enhancement(working, cfg)

        # 5. Resize khung dich (chi khi resize_preset != "keep")
        target_size = _resolve_target_size(
            working.width,
            working.height,
            cfg.resize_preset,
            cfg.width,
            cfg.height,
        )
        if target_size is not None:
            working = resize_with_mode(
                working,
                target_size[0],
                target_size[1],
                fit_mode=cfg.fit_mode,
                pad_color=cfg.pad_color,
            )

        # 6. Mau sac / Tuong phan / Do sang / Do sac net (chi khi nguoi dung thay doi)
        working = _apply_adjustments(working, cfg)

        # 7. Watermark (tuy chon)
        if watermark_path:
            working, _ = apply_watermark(
                working,
                watermark_path=watermark_path,
                position=watermark_position,
                opacity=watermark_opacity,
            )

        # 8. Luu file giu nguyen hoac chuyen dinh dang
        out_fmt, out_ext = resolve_output_format(inp, raw_format, cfg.output_format)
        if preserve_filename:
            out_name = f"{inp.stem}{out_ext}"
        else:
            token = uuid.uuid4().hex[:8]
            out_name = f"{inp.stem}_{token}{out_ext}"
        out_path = out_dir / out_name

        save_image_with_format(working, out_path, out_fmt, quality=cfg.quality)

        new_bytes = out_path.stat().st_size
        return EditResult(
            success=True,
            original_path=str(inp),
            output_path=str(out_path),
            orig_width=orig_w,
            orig_height=orig_h,
            orig_bytes=orig_bytes,
            orig_format=orig_fmt_resolved,
            new_width=working.width,
            new_height=working.height,
            new_bytes=new_bytes,
            new_format=out_fmt,
            upscale_engine=used_engine,
            error=None,
        )
    except Exception as e:
        logger.exception("Lỗi xử lý ảnh %s: %s", inp.name, e)
        return EditResult(
            success=False,
            original_path=str(inp),
            output_path=None,
            orig_bytes=orig_bytes,
            upscale_engine=FALLBACK_ENGINE_NAME,
            error=f"Không thể xử lý ảnh: {e}",
        )


def _open_normalized(path: Path) -> Image.Image:
    with Image.open(path) as raw:
        try:
            img = ImageOps.exif_transpose(raw)
        except Exception:
            img = raw.copy()
        return _normalize_mode(img)


def _center_crop(img: Image.Image, cw: int, ch: int) -> Image.Image:
    w, h = img.size
    cw = max(1, min(w, int(cw)))
    ch = max(1, min(h, int(ch)))
    left = (w - cw) // 2
    top = (h - ch) // 2
    return img.crop((left, top, left + cw, top + ch))


COMPARISON_MAX_SIDE = 1280


def make_detail_comparison(
    original_path: str | Path,
    edited_path: str | Path,
    crop_size: int = 420,
    output_dir: str | Path | None = None,
) -> tuple[str, str]:
    """
    Tao cap anh so sanh toan khung hinh (full-frame) khop 100% kich thuoc pixel giua anh goc
    va anh sau chinh sua de hien thi tren ImageSlider khong bi lech hay cat mat chu the:
    - Gioi han canh dai toi da 1280px theo ty le khung hinh cua anh sau chinh sua
    - Neu ty le khung hinh khop nhau (sai lech <= 3%): can khop 1-1 toan khung hinh (anh goc
      resize Bilinear ve dung (target_w, target_h) de so sanh do sac net bien canh truc tiep)
    - Neu ty le khung hinh khac nhau (vd: contain_pad sang 1:1, xoay, cat ty le): dat anh goc
      can giua trong khung nen trung tinh cung dung kich thuoc (target_w, target_h)
    - Tham so crop_size duoc giu lai de tuong thich nguoc signature.
    """
    _ = crop_size  # Giu tuong thich nguoc signature
    orig_p = Path(original_path)
    edit_p = Path(edited_path)
    if not orig_p.is_file():
        raise FileNotFoundError(f"Không tìm thấy ảnh gốc: {original_path}")
    if not edit_p.is_file():
        raise FileNotFoundError(f"Không tìm thấy ảnh đã chỉnh sửa: {edited_path}")

    orig_img = _open_normalized(orig_p)
    edit_img = _open_normalized(edit_p)

    ed_w, ed_h = edit_img.size
    if max(ed_w, ed_h) > COMPARISON_MAX_SIDE:
        scale = COMPARISON_MAX_SIDE / max(ed_w, ed_h)
        target_w = max(1, round(ed_w * scale))
        target_h = max(1, round(ed_h * scale))
        edit_aligned = edit_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    else:
        target_w, target_h = ed_w, ed_h
        edit_aligned = edit_img

    orig_w, orig_h = orig_img.size
    orig_ratio = orig_w / max(1, orig_h)
    edit_ratio = target_w / max(1, target_h)
    ratio_diff = abs(orig_ratio - edit_ratio) / max(orig_ratio, edit_ratio, 1e-6)

    if ratio_diff <= 0.03:
        if orig_img.size != (target_w, target_h):
            orig_aligned = orig_img.resize((target_w, target_h), Image.Resampling.BILINEAR)
        else:
            orig_aligned = orig_img
    else:
        fit_scale = min(target_w / max(1, orig_w), target_h / max(1, orig_h))
        scaled_w = max(1, min(target_w, round(orig_w * fit_scale)))
        scaled_h = max(1, min(target_h, round(orig_h * fit_scale)))
        orig_fitted = (
            orig_img.resize((scaled_w, scaled_h), Image.Resampling.BILINEAR)
            if (scaled_w, scaled_h) != (orig_w, orig_h)
            else orig_img
        )
        offset_x = (target_w - scaled_w) // 2
        offset_y = (target_h - scaled_h) // 2

        if edit_aligned.mode == "RGBA" or orig_fitted.mode == "RGBA":
            canvas = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
            rgba_src = orig_fitted.convert("RGBA")
            canvas.paste(rgba_src, (offset_x, offset_y), rgba_src)
            orig_aligned = canvas
        else:
            canvas = Image.new("RGB", (target_w, target_h), (255, 255, 255))
            canvas.paste(orig_fitted.convert("RGB"), (offset_x, offset_y))
            orig_aligned = canvas

    comp_dir = Path(output_dir) if output_dir else (STUDIO_DIR / "comparisons")
    comp_dir.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:8]
    orig_out = comp_dir / f"detail_orig_{token}.png"
    edit_out = comp_dir / f"detail_edit_{token}.png"

    save_image_with_format(orig_aligned, orig_out, "PNG")
    save_image_with_format(edit_aligned, edit_out, "PNG")
    return str(orig_out), str(edit_out)


def convert_image_extension(
    source_path: str | Path,
    target_ext: str,
    output_dir: str | Path | None = None,
    quality: int = 85,
) -> Path:
    """
    Chuyen doi file anh sang dung duoi file dich (.jpg/.jpeg/.png/.webp) de giu nguyen URL WordPress.
    """
    src = Path(source_path)
    norm_ext = target_ext.lower()
    if not norm_ext.startswith("."):
        norm_ext = f".{norm_ext}"
    pil_fmt, canonical_ext = _EXT_TO_FORMAT.get(norm_ext, ("JPEG", ".jpg"))

    out_dir = Path(output_dir) if output_dir else STUDIO_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{src.stem}_{uuid.uuid4().hex[:6]}{canonical_ext}"

    with Image.open(src) as img:
        normalized = _normalize_mode(img)
        save_image_with_format(normalized, out_path, pil_fmt, quality=quality)

    return out_path


__all__ = [
    "STUDIO_DIR",
    "RESIZE_PRESETS",
    "AI_ENGINE_NAME",
    "FALLBACK_ENGINE_NAME",
    "EditParams",
    "EditResult",
    "is_ai_upscaler_available",
    "get_upscale_engine_name",
    "register_ai_upscaler",
    "is_rembg_available",
    "upscale_image",
    "resize_with_mode",
    "resolve_output_format",
    "save_image_with_format",
    "enhance_image",
    "make_detail_comparison",
    "convert_image_extension",
]
