"""
core/ai_upscaler.py
Engine phong to va lam net anh AI cuc bo bang ONNX Runtime + Real-ESRGAN (realesr-general-x4v3).
- Tu dong chon CoreMLExecutionProvider (Apple Silicon / GPU) voi kiem tra an toan, fallback CPUExecutionProvider
- Xu ly chia o (tiled inference 128x128, chong lap 16px, buoc nhay 96px, dem reflect) khong de lai duong ghep
- Giu nguyen kenh trong suot RGBA va bao ve chieu dai toi da de tranh treo may voi anh cuc lon
"""
from __future__ import annotations

import importlib.util
import logging
import math
import os
import threading
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageEnhance, ImageFilter

from db.database import DATA_DIR

logger = logging.getLogger(__name__)

MODEL_PATH = DATA_DIR / "models" / "realesr-general-x4v3.onnx"
MODEL_URL = (
    "https://huggingface.co/qualcomm/Real-ESRGAN-General-x4v3/resolve/"
    "8afb649e7a9db2636188a040918af9811593b98e/Real-ESRGAN-General-x4v3.onnx"
)

MIN_MODEL_BYTES = 1_000_000  # 1 MB
TILE_IN = 128
TILE_PAD = 16
TILE_STRIDE = TILE_IN - 2 * TILE_PAD  # 96
SCALE = 4
TILE_OUT = TILE_IN * SCALE  # 512
MAX_AI_INPUT_SIDE = 1600
MAX_IMAGE_SIDE = 8192

AI_ENGINE_NAME = "Real-ESRGAN AI"
FALLBACK_ENGINE_NAME = "Tiêu chuẩn"
VALID_AI_MODES = ("off", "enhance_1x", "upscale_2x", "upscale_4x")

_session_lock = threading.Lock()
_infer_lock = threading.Lock()
_session: Any = None
_input_name: str = "image"
_output_name: str = "upscaled_image"
_active_provider: str = ""


def _reset_session() -> None:
    """Dat lai singleton session (chu yeu phuc vu unit test)."""
    global _session, _input_name, _output_name, _active_provider
    with _session_lock:
        _session = None
        _input_name = "image"
        _output_name = "upscaled_image"
        _active_provider = ""


def is_ai_upscaler_available() -> bool:
    """True neu moi truong co onnxruntime + numpy va da co (hoac tai duoc) model ONNX."""
    if importlib.util.find_spec("onnxruntime") is None:
        return False
    if importlib.util.find_spec("numpy") is None:
        return False
    try:
        if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > MIN_MODEL_BYTES:
            return True
    except OSError:
        pass
    return bool(MODEL_URL and MODEL_URL.strip())


def get_active_provider() -> str:
    """Tra ve ten ExecutionProvider dang duoc dung (rong neu chua nap session)."""
    return _active_provider


def ensure_model_downloaded(timeout: int = 60) -> Path:
    """
    Dam bao tep model ONNX ton tai (> 1 MB).
    Neu chua co, tai nguyen tu (atomic) qua tep .tmp roi doi ten.
    """
    if MODEL_PATH.is_file():
        try:
            if MODEL_PATH.stat().st_size > MIN_MODEL_BYTES:
                return MODEL_PATH
        except OSError:
            pass

    if not MODEL_URL or not MODEL_URL.strip():
        raise RuntimeError(f"Không tìm thấy model AI tại {MODEL_PATH} và chưa cấu hình URL tải về.")

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = MODEL_PATH.with_name(f"{MODEL_PATH.name}.{os.getpid()}.tmp")
    written = 0
    try:
        resp = requests.get(MODEL_URL, stream=True, timeout=timeout)
        resp.raise_for_status()
        with open(tmp_path, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=131072):
                if not chunk:
                    continue
                fh.write(chunk)
                written += len(chunk)
        if written <= MIN_MODEL_BYTES:
            raise RuntimeError(f"File model tải về không hợp lệ ({written} bytes).")
        os.replace(tmp_path, MODEL_PATH)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    logger.info("Đã tải model Real-ESRGAN ONNX (%d bytes) về %s", written, MODEL_PATH)
    return MODEL_PATH


def _validate_session(sess: Any, np_mod: Any) -> bool:
    """Kiem tra nhanh 1 tile xem provider co tra ve tensor huu han va dung kich thuoc khong."""
    in_name = sess.get_inputs()[0].name
    out_name = sess.get_outputs()[0].name
    probe = np_mod.full((1, 3, TILE_IN, TILE_IN), 0.5, dtype=np_mod.float32)
    out = sess.run([out_name], {in_name: probe})[0]
    if out.shape != (1, 3, TILE_OUT, TILE_OUT):
        return False
    if not bool(np_mod.isfinite(out).all()):
        return False
    mean_val = float(out.mean())
    if not (0.05 < mean_val < 0.95):
        return False
    return True


def _get_session() -> tuple[Any, str, str]:
    """Nap singleton thread-safe ort.InferenceSession (CoreML -> fallback CPU)."""
    global _session, _input_name, _output_name, _active_provider
    if _session is not None:
        return _session, _input_name, _output_name

    with _session_lock:
        if _session is not None:
            return _session, _input_name, _output_name

        import numpy as np
        import onnxruntime as ort

        model_path = ensure_model_downloaded()
        # Nap model qua bytes (4.6 MB) de tranh loi duong dan co dau tieng Viet / Unicode tren Windows
        model_bytes = model_path.read_bytes()
        sess_opts = ort.SessionOptions()
        sess_opts.log_severity_level = 3

        available = ort.get_available_providers()
        chosen = None

        if "CoreMLExecutionProvider" in available:
            try:
                cand = ort.InferenceSession(
                    model_bytes,
                    sess_options=sess_opts,
                    providers=["CoreMLExecutionProvider", "CPUExecutionProvider"],
                )
                if _validate_session(cand, np):
                    chosen = cand
                else:
                    logger.warning("CoreMLExecutionProvider không đạt kiểm tra hợp lệ, chuyển sang CPU.")
            except Exception as e:
                logger.warning("Không khởi tạo được CoreMLExecutionProvider, chuyển sang CPU: %s", e)

        if chosen is None:
            chosen = ort.InferenceSession(
                model_bytes,
                sess_options=sess_opts,
                providers=["CPUExecutionProvider"],
            )

        _session = chosen
        _input_name = chosen.get_inputs()[0].name
        _output_name = chosen.get_outputs()[0].name
        providers_used = chosen.get_providers()
        _active_provider = providers_used[0] if providers_used else "CPUExecutionProvider"
        logger.info("Đã khởi tạo Real-ESRGAN ONNX session với provider: %s", _active_provider)
        return _session, _input_name, _output_name


def _has_alpha(img: Image.Image) -> bool:
    if img.mode in ("RGBA", "LA", "PA"):
        return True
    if img.mode == "P" and "transparency" in img.info:
        return True
    return False


def _capped_size(w: int, h: int, max_side: int) -> tuple[int, int]:
    if max(w, h) <= max_side:
        return (max(1, w), max(1, h))
    ratio = max_side / max(w, h)
    return (max(1, round(w * ratio)), max(1, round(h * ratio)))


def run_realesrgan_4x(img: Image.Image) -> Image.Image:
    """
    Chay suy luan Real-ESRGAN 4x dang chia o (tile 128x128, chong lap 16px, buoc nhay 96px).
    - Khong de lai duong ghep tai bien o
    - Ho tro moi kich thuoc (ke ca nho hon 128x128)
    - Giu nguyen kenh Alpha RGBA (phong to RGB bang AI, resize Alpha bang Lanczos)
    - Tu dong gioi han canh dau vao > MAX_AI_INPUT_SIDE (1600px) de tranh qua tai CPU
    """
    import numpy as np

    preserve_alpha = _has_alpha(img)
    alpha_band: Image.Image | None = None
    if preserve_alpha:
        rgba = img.convert("RGBA")
        alpha_band = rgba.split()[-1]
        rgb = rgba.convert("RGB")
    else:
        rgb = img.convert("RGB")

    orig_w, orig_h = rgb.size
    if max(orig_w, orig_h) > MAX_AI_INPUT_SIDE:
        work_size = _capped_size(orig_w, orig_h, MAX_AI_INPUT_SIDE)
        work_rgb = rgb.resize(work_size, Image.Resampling.LANCZOS)
    else:
        work_rgb = rgb

    w, h = work_rgb.size
    arr = np.asarray(work_rgb, dtype=np.float32) / 255.0  # (H, W, 3)

    nx = max(1, math.ceil(w / TILE_STRIDE))
    ny = max(1, math.ceil(h / TILE_STRIDE))
    canvas_w = nx * TILE_STRIDE
    canvas_h = ny * TILE_STRIDE

    pad_top = TILE_PAD
    pad_left = TILE_PAD
    pad_bottom = (canvas_h - h) + TILE_PAD
    pad_right = (canvas_w - w) + TILE_PAD

    pad_mode = "reflect" if (h >= 2 and w >= 2) else "edge"
    padded = np.pad(
        arr,
        ((pad_top, pad_bottom), (pad_left, pad_right), (0, 0)),
        mode=pad_mode,
    )

    sess, in_name, out_name = _get_session()

    out_canvas = np.empty((3, canvas_h * SCALE, canvas_w * SCALE), dtype=np.float32)
    pad_out = TILE_PAD * SCALE  # 64
    inner_end = TILE_OUT - pad_out  # 448
    stride_out = TILE_STRIDE * SCALE  # 384

    for iy in range(ny):
        y0 = iy * TILE_STRIDE
        oy = iy * stride_out
        for ix in range(nx):
            x0 = ix * TILE_STRIDE
            ox = ix * stride_out
            tile = padded[y0 : y0 + TILE_IN, x0 : x0 + TILE_IN, :]
            inp = np.ascontiguousarray(np.transpose(tile, (2, 0, 1))[np.newaxis, ...], dtype=np.float32)
            with _infer_lock:
                pred = sess.run([out_name], {in_name: inp})[0]
            out_canvas[:, oy : oy + stride_out, ox : ox + stride_out] = pred[
                0, :, pad_out:inner_end, pad_out:inner_end
            ]

    cropped = out_canvas[:, : h * SCALE, : w * SCALE]
    cropped = np.transpose(cropped, (1, 2, 0))
    out_u8 = np.rint(np.clip(cropped, 0.0, 1.0) * 255.0).astype(np.uint8)
    out_img = Image.fromarray(out_u8, mode="RGB")

    # Gioi han an toan MAX_IMAGE_SIDE
    if max(out_img.width, out_img.height) > MAX_IMAGE_SIDE:
        out_img = out_img.resize(
            _capped_size(out_img.width, out_img.height, MAX_IMAGE_SIDE),
            Image.Resampling.LANCZOS,
        )

    if preserve_alpha and alpha_band is not None:
        out_alpha = alpha_band.resize(out_img.size, Image.Resampling.LANCZOS)
        out_img = out_img.convert("RGBA")
        out_img.putalpha(out_alpha)

    return out_img


def _apply_rgb_preserving_alpha(img: Image.Image, fn: Any) -> Image.Image:
    """Ap dung bo loc len kenh RGB va giu nguyen kenh Alpha neu co."""
    if _has_alpha(img):
        rgba = img.convert("RGBA")
        r, g, b, a = rgba.split()
        rgb = Image.merge("RGB", (r, g, b))
        processed = fn(rgb).convert("RGB")
        pr, pg, pb = processed.split()
        return Image.merge("RGBA", (pr, pg, pb, a))
    return fn(img.convert("RGB"))


def _sharpen_and_contrast(
    img: Image.Image,
    *,
    radius: float,
    percent: int,
    threshold: int = 2,
    contrast: float = 1.0,
) -> Image.Image:
    """Tang do sac net va tuong phan cuc bo nhe tren kenh RGB, bao toan Alpha."""
    def _fn(rgb: Image.Image) -> Image.Image:
        out = rgb.filter(
            ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=threshold)
        )
        if abs(contrast - 1.0) > 1e-4:
            out = ImageEnhance.Contrast(out).enhance(contrast)
        return out

    return _apply_rgb_preserving_alpha(img, _fn)


def _apply_mode_postprocess(
    base_img: Image.Image,
    orig_size: tuple[int, int],
    target_size: tuple[int, int],
    mode: str,
    orig_alpha: Image.Image | None = None,
) -> Image.Image:
    """
    Hoan thien hau ky da ty le (multi-scale UnsharpMask + tuong phan nhe) de
    ket qua Lam net AI / Phong to sac net ro ret nhung khong vo vien hay lem alpha.
    """
    orig_w, orig_h = orig_size
    if mode == "enhance_1x":
        mid_size = _capped_size(orig_w * 2, orig_h * 2, MAX_IMAGE_SIDE)
        mid = (
            base_img.resize(mid_size, Image.Resampling.LANCZOS)
            if base_img.size != mid_size
            else base_img
        )
        mid = _sharpen_and_contrast(mid, radius=1.8, percent=95, threshold=2, contrast=1.0)
        result = (
            mid.resize(target_size, Image.Resampling.LANCZOS)
            if mid.size != target_size
            else mid
        )
        result = _sharpen_and_contrast(result, radius=1.0, percent=65, threshold=2, contrast=1.04)
        if orig_alpha is not None:
            result = result.convert("RGBA")
            result.putalpha(orig_alpha)
        return result

    if mode == "upscale_2x":
        result = (
            base_img.resize(target_size, Image.Resampling.LANCZOS)
            if base_img.size != target_size
            else base_img
        )
        return _sharpen_and_contrast(result, radius=1.4, percent=85, threshold=2, contrast=1.03)

    # upscale_4x
    result = (
        base_img.resize(target_size, Image.Resampling.LANCZOS)
        if base_img.size != target_size
        else base_img
    )
    return _sharpen_and_contrast(result, radius=1.6, percent=75, threshold=2, contrast=1.03)


def ai_upscale(img: Image.Image, ai_mode: str) -> tuple[Image.Image, str]:
    """
    Ap dung che do AI lam net / phong to:
    - "off": tra nguyen anh, engine "Tiêu chuẩn"
    - "enhance_1x": Real-ESRGAN 4x -> 2x Lanczos + UnsharpMask -> 1x Lanczos + fine UnsharpMask + Contrast(1.04)
    - "upscale_2x": Real-ESRGAN 4x -> 2x Lanczos + UnsharpMask + Contrast(1.03)
    - "upscale_4x": Real-ESRGAN 4x + UnsharpMask + Contrast(1.03) (gioi han MAX_IMAGE_SIDE)
    Tra ve (anh_ket_qua, "Real-ESRGAN AI"). Neu loi/khong kha dung -> fallback da ty le + "Tiêu chuẩn".
    """
    mode = (ai_mode or "off").strip().lower()
    if mode not in ("enhance_1x", "upscale_2x", "upscale_4x"):
        return img, FALLBACK_ENGINE_NAME

    orig_w, orig_h = img.size
    orig_alpha = img.convert("RGBA").split()[-1] if _has_alpha(img) else None

    if mode == "enhance_1x":
        target_size = (orig_w, orig_h)
    elif mode == "upscale_2x":
        target_size = _capped_size(orig_w * 2, orig_h * 2, MAX_IMAGE_SIDE)
    else:
        if max(orig_w, orig_h) > MAX_AI_INPUT_SIDE:
            work_w, work_h = _capped_size(orig_w, orig_h, MAX_AI_INPUT_SIDE)
            target_size = _capped_size(work_w * SCALE, work_h * SCALE, MAX_IMAGE_SIDE)
        else:
            target_size = _capped_size(orig_w * SCALE, orig_h * SCALE, MAX_IMAGE_SIDE)

    try:
        if not is_ai_upscaler_available():
            raise RuntimeError("ONNX Runtime / Real-ESRGAN chưa sẵn sàng.")
        up4 = run_realesrgan_4x(img)
        result = _apply_mode_postprocess(
            up4,
            orig_size=(orig_w, orig_h),
            target_size=target_size,
            mode=mode,
            orig_alpha=orig_alpha,
        )
        return result, AI_ENGINE_NAME
    except Exception as e:
        logger.warning("Real-ESRGAN AI thất bại (%s), chuyển về nội suy Tiêu chuẩn: %s", mode, e)
        fallback = _apply_mode_postprocess(
            img,
            orig_size=(orig_w, orig_h),
            target_size=target_size,
            mode=mode,
            orig_alpha=orig_alpha,
        )
        return fallback, FALLBACK_ENGINE_NAME


__all__ = [
    "MODEL_PATH",
    "MODEL_URL",
    "MAX_AI_INPUT_SIDE",
    "MAX_IMAGE_SIDE",
    "AI_ENGINE_NAME",
    "FALLBACK_ENGINE_NAME",
    "VALID_AI_MODES",
    "is_ai_upscaler_available",
    "get_active_provider",
    "ensure_model_downloaded",
    "run_realesrgan_4x",
    "ai_upscale",
]
