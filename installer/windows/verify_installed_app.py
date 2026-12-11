"""
installer/windows/verify_installed_app.py

Real end-to-end verification executed directly with the INSTALLED Windows
`runtime\\python.exe` inside a Vietnamese-Unicode + space install directory
(e.g. `C:\\Temp\\Người Dùng\\WordPress Agent`):

1. Checks bundled VC++ runtime DLLs (`vcruntime140.dll`, `vcruntime140_1.dll`, `msvcp140.dll`).
2. Checks stdlib + tkinter + tzdata + gradio + onnxruntime + bundled launcher detection.
3. Runs a real offline Real-ESRGAN AI `enhance_1x` inference on a test image and verifies sharpness gain.
4. Boots the REAL `app.py` via `launcher.core.AppRunner` on a free port, fetches live HTTP `/`,
   verifies `200 OK` and zero tracebacks in `logs/app.log`, and shuts down cleanly.
5. Runs a real `launcher.core.run_backup(root)` and verifies the backup zip contains `.env` + DB.
"""
from __future__ import annotations

import io
import os
import shutil
import socket
import sys
import urllib.request
import zipfile
from pathlib import Path


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _laplacian_var(img) -> float:
    import numpy as np

    gray = np.asarray(img.convert("L"), dtype=np.float32)
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    return float(np.var(lap))


def main() -> int:
    root = Path.cwd().resolve()
    sys.path.insert(0, str(root))
    print(f"[E2E] Verifying installed app at: {root}", flush=True)

    # 1. Verify bundled VC++ runtime DLLs on Windows
    if os.name == "nt":
        for dll in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
            p = root / "runtime" / dll
            assert p.is_file(), f"Missing VC++ runtime DLL: {p}"
        print("[E2E] 1/5 VC++ runtime DLLs present OK", flush=True)

    # 2. Verify core imports & bundled runtime detection
    import tkinter  # noqa: F401
    import sqlite3  # noqa: F401
    import ssl  # noqa: F401
    import gradio
    from PIL import Image, ImageDraw, ImageFilter

    if sys.platform == "win32":
        import tzdata  # noqa: F401

    from launcher import core as lcore

    assert lcore.is_bundled(root), "Expected is_bundled(root) == True"
    assert not lcore.needs_install(root), "Expected needs_install(root) == False"
    print(
        f"[E2E] 2/5 Runtime OK (Python {sys.version.split()[0]}, Gradio {gradio.__version__})",
        flush=True,
    )

    # 3. Optional Real-ESRGAN AI check (only if ONNX model was bundled)
    from core import ai_upscaler

    if ai_upscaler.MODEL_PATH.is_file() and ai_upscaler.is_ai_upscaler_available():
        hi = Image.new("RGB", (320, 240), (235, 238, 242))
        draw = ImageDraw.Draw(hi)
        draw.rectangle([30, 30, 150, 190], fill=(32, 72, 148), outline=(15, 25, 45), width=4)
        draw.ellipse([170, 40, 290, 160], fill=(210, 62, 48), outline=(30, 30, 30), width=4)
        small = hi.resize((160, 120), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=0.8))
        buf = io.BytesIO()
        small.save(buf, format="JPEG", quality=40)
        buf.seek(0)
        src = Image.open(buf).convert("RGB")

        lap_before = _laplacian_var(src)
        out_img, engine = ai_upscaler.ai_upscale(src, "enhance_1x")
        lap_after = _laplacian_var(out_img)
        assert engine == ai_upscaler.AI_ENGINE_NAME, f"Unexpected engine: {engine}"
        assert out_img.size == (160, 120), f"Unexpected size: {out_img.size}"
        assert lap_after > lap_before * 1.5, f"Insufficient sharpening: {lap_before:.1f} -> {lap_after:.1f}"
        print(
            f"[E2E] 3/5 Real-ESRGAN AI OK on {ai_upscaler.get_active_provider()} (sharpness {lap_before:.1f} -> {lap_after:.1f})",
            flush=True,
        )
    else:
        print("[E2E] 3/5 Slim build without Image Studio AI (skipped ONNX check)", flush=True)

    # 4. Boot REAL app.py via AppRunner & check live HTTP response + zero tracebacks
    port = _free_port()
    lcore.ensure_env(root)
    lcore.update_env(root, {"PORT": str(port), "APP_OPEN_BROWSER": "false"})

    runner = lcore.AppRunner(root)
    logs: list[str] = []
    try:
        runner.start()
        ready = runner.wait_ready(timeout=120.0, poll=0.5, log=logs.append)
        if not ready:
            app_log = (root / "logs" / "app.log").read_text(encoding="utf-8", errors="replace") if (root / "logs" / "app.log").exists() else ""
            raise RuntimeError(f"App failed to become ready on port {port}.\nLauncher logs:\n{logs}\nApp log:\n{app_log}")

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=15) as resp:
            status = resp.status
            body = resp.read().decode("utf-8", errors="replace")
        assert status == 200, f"HTTP status {status}"
        assert "WordPress Agent" in body, "Missing 'WordPress Agent' title in rendered HTML"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/config", timeout=15) as resp:
            assert resp.status == 200, f"/config status {resp.status}"
    finally:
        runner.shutdown()

    app_log_text = (root / "logs" / "app.log").read_text(encoding="utf-8", errors="replace")
    assert "Traceback (most recent call last)" not in app_log_text, f"Traceback in app.log:\n{app_log_text}"
    print(f"[E2E] 4/5 Live HTTP boot & clean shutdown OK (http://127.0.0.1:{port})", flush=True)

    # 5. Run real backup.py via launcher.core.run_backup
    backup_msg = lcore.run_backup(root)
    zips = sorted((root / "backups").glob("*.zip"))
    assert zips, f"Expected backup zip in {root / 'backups'} (msg: {backup_msg})"
    with zipfile.ZipFile(zips[-1]) as zf:
        names = set(zf.namelist())
        assert ".env" in names or "env" in names, f".env/env missing from backup: {names}"
        assert any(n.endswith("wordpress_agent.db") for n in names), f"DB missing from backup: {names}"
    print(f"[E2E] 5/5 Backup verification OK ({zips[-1].name})", flush=True)

    # Clean up test runtime artifacts before silent uninstall test
    for d in (root / "backups", root / "logs"):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    env_file = root / ".env"
    if env_file.exists():
        env_file.unlink(missing_ok=True)
    for item in list((root / "data").iterdir()):
        if item.name != "models":
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)

    print("[E2E] ALL WINDOWS END-TO-END CHECKS PASSED!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
