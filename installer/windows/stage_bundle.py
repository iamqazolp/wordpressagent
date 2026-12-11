"""
installer/windows/stage_bundle.py

Stages a completely self-contained, offline-ready Windows application tree in
`installer/windows/staging/` for compilation into `WordPressAgent-Setup.exe` via Inno Setup.

What gets bundled:
1. Clean application source files (zero secrets, zero user DB, zero tests/dev artifacts).
2. Standalone relocatable Python 3.12 runtime (Astral python-build-standalone via `uv`),
   which includes full stdlib + `tkinter` + `tcl/tk` + `pythonw.exe` + `sqlite3` + `ssl`.
3. All Python dependencies from `requirements.txt` (including `onnxruntime` and `tzdata`)
   pre-installed and bytecode-compiled inside `staging/runtime/`.
4. Pre-downloaded Real-ESRGAN ONNX model (`realesr-general-x4v3.onnx`, 4.6 MB) in
   `staging/data/models/` so local AI image sharpening works 100% offline.
5. Automated offline smoke test verifying imports, Tkinter, AI upscaler readiness, and
   `launcher.core.needs_install(staging) == False`.

Usage:
  python installer/windows/stage_bundle.py                  # Full Windows build
  python installer/windows/stage_bundle.py --source-only    # Dry-run source staging + leak check
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PACKAGING_WIN_DIR = Path(__file__).resolve().parent
DEFAULT_STAGING_DIR = PACKAGING_WIN_DIR / "staging"

# Pinned Real-ESRGAN ONNX model (same commit URL as core/ai_upscaler.py)
MODEL_FILENAME = "realesr-general-x4v3.onnx"
MODEL_URL = (
    "https://huggingface.co/qualcomm/Real-ESRGAN-General-x4v3/resolve/"
    "8afb649e7a9db2636188a040918af9811593b98e/Real-ESRGAN-General-x4v3.onnx"
)
MIN_MODEL_BYTES = 1_000_000

# Top-level files & directories included in the Windows installer payload.
INCLUDE_FILES = (
    "app.py",
    "WordPressAgent.pyw",
    "Mo-ung-dung.bat",
    "run.bat",
    "backup.bat",
    "install.bat",
    "requirements.txt",
    "requirements.lock",
    ".env.example",
    "VERSION",
    "README.md",
)

INCLUDE_DIRS = (
    "config",
    "core",
    "db",
    "launcher",
    "modules",
    "prompts",
    "samples",
    "services",
    "tools",
    "ui",
    "wp-plugin",
)

# Relative paths or directory names that MUST NEVER enter the installer payload.
EXCLUDE_REL_PATHS = {
    "config/sites.json",
    "config/sites.json.bak",
    "tools/wiring_snapshot.py",
    "tools/make_release.py",
}
EXCLUDE_DIR_NAMES = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".git",
    ".jj",
    ".venv",
}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".log", ".db", ".sqlite", ".sqlite3")

REQUIRED_STAGED = (
    "app.py",
    "WordPressAgent.pyw",
    "Mo-ung-dung.bat",
    "requirements.txt",
    ".env.example",
    "VERSION",
    "core/wp_client.py",
    "core/ai_upscaler.py",
    "ui/main_ui.py",
    "launcher/core.py",
    "launcher/gui.py",
    "tools/init_env.py",
    "tools/backup.py",
    "wp-plugin/wpa-media-replace/wpa-media-replace.php",
    "app.ico",
)

FORBIDDEN_STAGED_EXACT = {".env", "config/sites.json", "config/sites.json.bak"}
FORBIDDEN_STAGED_PREFIXES = ("tests/", "backups/", "dist/", ".venv/", "logs/")


def _to_crlf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def stage_source_files(root: Path, staging: Path) -> list[str]:
    """Copy clean application files from `root` into `staging` and validate zero secret leakage."""
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)

    staged_files: list[str] = []

    for rel in INCLUDE_FILES:
        src = root / rel
        if not src.is_file():
            raise FileNotFoundError(f"Missing required root file: {src}")
        dst = staging / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() == ".bat":
            dst.write_bytes(_to_crlf(src.read_bytes()))
        else:
            shutil.copy2(src, dst)
        staged_files.append(rel)

    # Copy app icon to root of installed folder for shortcuts
    ico_src = root / "installer" / "windows" / "app.ico"
    if ico_src.is_file():
        shutil.copy2(ico_src, staging / "app.ico")
        staged_files.append("app.ico")

    # Copy docs guide (markdown only; avoid bloating installer with raw MBs of screenshots)
    guide_src = root / "docs" / "HUONG_DAN_CAI_DAT_WINDOWS.md"
    if guide_src.is_file():
        dst = staging / "docs" / "HUONG_DAN_CAI_DAT_WINDOWS.md"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(guide_src, dst)
        staged_files.append("docs/HUONG_DAN_CAI_DAT_WINDOWS.md")

    for dir_name in INCLUDE_DIRS:
        src_dir = root / dir_name
        if not src_dir.is_dir():
            continue
        for src in sorted(src_dir.rglob("*")):
            if src.is_dir():
                continue
            rel_posix = src.relative_to(root).as_posix()
            parts = set(src.relative_to(root).parts)
            if parts & EXCLUDE_DIR_NAMES:
                continue
            if rel_posix in EXCLUDE_REL_PATHS:
                continue
            if src.suffix.lower() in EXCLUDE_SUFFIXES:
                continue
            dst = staging / rel_posix
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            staged_files.append(rel_posix)

    verify_staged_tree(staging)
    return staged_files


def verify_staged_tree(staging: Path) -> None:
    """Abort if any required file is missing or any secret/dev file leaked into `staging`."""
    present = {
        p.relative_to(staging).as_posix()
        for p in staging.rglob("*")
        if p.is_file()
    }
    missing = [req for req in REQUIRED_STAGED if req not in present]
    leaked = sorted(
        rel
        for rel in present
        if rel in FORBIDDEN_STAGED_EXACT
        or rel.startswith(FORBIDDEN_STAGED_PREFIXES)
        or (rel.startswith("data/") and not rel.startswith("data/models/"))
    )
    if missing or leaked:
        raise RuntimeError(
            f"Staged bundle validation failed. Missing: {missing or '-'} | Leaked: {leaked or '-'}"
        )


def _run(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    print(f"+ {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env, check=True)


def install_standalone_python(staging: Path, python_version: str = "3.12", python_dir: Path | None = None) -> Path:
    """
    Install a self-contained relocatable Windows Python (with tkinter, ssl, sqlite3, pythonw.exe)
    into `staging/runtime/`.
    """
    runtime_dir = staging / "runtime"
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir)

    if python_dir is not None:
        shutil.copytree(python_dir, runtime_dir, symlinks=False)
    else:
        uv_bin = shutil.which("uv")
        if not uv_bin:
            raise RuntimeError("`uv` is required to download standalone relocatable Python 3.12.")
        tmp_install = staging.parent / "_uv_python_tmp"
        if tmp_install.exists():
            shutil.rmtree(tmp_install)
        tmp_install.mkdir(parents=True, exist_ok=True)
        try:
            env = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(tmp_install)}
            _run([uv_bin, "python", "install", python_version], env=env)
            # Locate installed directory containing python.exe (works across all uv layout versions)
            exe_name = "python.exe" if os.name == "nt" else "python3"
            found_exes = [p for p in tmp_install.rglob(exe_name) if p.is_file()]
            if not found_exes:
                raise RuntimeError(f"uv did not install {exe_name} into {tmp_install}")
            src_py_dir = found_exes[0].parent if os.name == "nt" else found_exes[0].parent.parent
            shutil.copytree(src_py_dir, runtime_dir, symlinks=False)
        finally:
            shutil.rmtree(tmp_install, ignore_errors=True)

    py_exe = runtime_dir / ("python.exe" if os.name == "nt" else "bin/python3")
    if not py_exe.is_file():
        raise RuntimeError(f"Expected Python executable at {py_exe} was not found.")
    # Our copied runtime is a dedicated per-app bundle, not a shared uv-managed system Python
    for marker in runtime_dir.rglob("EXTERNALLY-MANAGED"):
        marker.unlink(missing_ok=True)
    return py_exe


def install_dependencies(staging: Path, py_exe: Path) -> None:
    """Install requirements.txt (including onnxruntime & tzdata) into the bundled runtime."""
    req_file = staging / "requirements.txt"
    uv_bin = shutil.which("uv")
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "UV_LINK_MODE": "copy",
        "UV_COMPILE_BYTECODE": "1",
        "UV_NO_PROGRESS": "1",
    }
    if uv_bin:
        _run(
            [
                uv_bin,
                "pip",
                "install",
                "--system",
                "--break-system-packages",
                "--python",
                str(py_exe),
                "-r",
                str(req_file),
            ],
            cwd=staging,
            env=env,
        )
    else:
        _run([str(py_exe), "-m", "pip", "install", "--no-cache-dir", "-r", str(req_file)], cwd=staging, env=env)

    # Prune heavy unneeded dev/test artifacts inside runtime to reduce installer size
    runtime_dir = staging / "runtime"
    for pattern in ("Lib/test", "Lib/idlelib", "Lib/turtledemo", "Lib/ensurepip"):
        target = runtime_dir / pattern
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
    for pdb in runtime_dir.rglob("*.pdb"):
        pdb.unlink(missing_ok=True)


VC_RUNTIME_DLLS = (
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "concrt140.dll",
)


def bundle_vc_runtime_dlls(staging: Path) -> list[str]:
    """
    Bundle Microsoft Visual C++ 2015-2022 runtime DLLs alongside runtime/python.exe
    so clean Windows 10/11 PCs without VC++ Redistributable never fail loading onnxruntime/lxml.
    """
    if os.name != "nt":
        return []
    runtime_dir = staging / "runtime"
    system_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    sys32 = system_root / "System32"
    bundled: list[str] = []
    for dll_name in VC_RUNTIME_DLLS:
        dst = runtime_dir / dll_name
        if dst.is_file():
            bundled.append(dll_name)
            continue
        src = sys32 / dll_name
        if src.is_file():
            shutil.copy2(src, dst)
            bundled.append(dll_name)
    print(f"VC++ runtime DLLs ready in runtime/: {', '.join(bundled) or '(none)'}", flush=True)
    for required in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        if not (runtime_dir / required).is_file():
            raise RuntimeError(f"Missing required VC++ runtime DLL in bundle: {required}")
    return bundled


def bundle_onnx_model(staging: Path, model_path: Path | None = None) -> Path:
    """Place the pinned Real-ESRGAN ONNX model inside `staging/data/models/` for 100% offline AI."""
    dst = staging / "data" / "models" / MODEL_FILENAME
    dst.parent.mkdir(parents=True, exist_ok=True)

    if model_path and model_path.is_file() and model_path.stat().st_size > MIN_MODEL_BYTES:
        shutil.copy2(model_path, dst)
        print(f"Copied local ONNX model -> {dst} ({dst.stat().st_size:,} bytes)", flush=True)
        return dst

    tmp = dst.with_suffix(".onnx.tmp")
    print(f"Downloading Real-ESRGAN ONNX model from {MODEL_URL} ...", flush=True)
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "WordPressAgent-Builder/1.7"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out)

    size = tmp.stat().st_size
    if size < MIN_MODEL_BYTES:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Downloaded ONNX model too small ({size} bytes).")
    tmp.replace(dst)
    print(f"Bundled ONNX model -> {dst} ({size:,} bytes)", flush=True)
    return dst


def run_bundle_smoke_test(staging: Path, py_exe: Path, with_image_studio: bool = False) -> None:
    """Verify the staged Windows bundle imports cleanly completely offline."""
    ai_check = (
        "import onnxruntime\n"
        "from core import ai_upscaler\n"
        "assert ai_upscaler.MODEL_PATH.is_file(), f'Missing model: {ai_upscaler.MODEL_PATH}'\n"
        "assert ai_upscaler.is_ai_upscaler_available(), 'AI upscaler must be ready offline'\n"
        if with_image_studio
        else ""
    )
    smoke_code = (
        "import os, sys, pathlib\n"
        "os.environ['GRADIO_ANALYTICS_ENABLED'] = 'False'\n"
        "os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'\n"
        "root = pathlib.Path.cwd()\n"
        "sys.path.insert(0, str(root))\n"
        "import tkinter, sqlite3, ssl, gradio, PIL, sqlalchemy, cryptography, apscheduler\n"
        "if sys.platform == 'win32':\n"
        "    import tzdata\n"
        "from launcher import core as lcore\n"
        "assert lcore.is_bundled(root), 'is_bundled(root) must be True'\n"
        "assert not lcore.needs_install(root), 'needs_install(root) must be False for bundled build'\n"
        + ai_check
        + "from ui.main_ui import create_app\n"
        "demo = create_app()\n"
        "assert demo is not None\n"
        "print('SMOKE_TEST_OK', 'python=', sys.version.split()[0], 'gradio=', gradio.__version__)\n"
    )
    _run([str(py_exe), "-c", smoke_code], cwd=staging)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage self-contained Windows bundle for Inno Setup.")
    ap.add_argument("--staging", type=Path, default=DEFAULT_STAGING_DIR)
    ap.add_argument("--python-version", default="3.12")
    ap.add_argument("--python-dir", type=Path, default=None, help="Use an existing standalone Python dir instead of downloading via uv.")
    ap.add_argument("--model-path", type=Path, default=None, help="Copy local realesr-general-x4v3.onnx instead of downloading.")
    ap.add_argument("--with-image-studio", action="store_true", help="Also bundle Real-ESRGAN ONNX model for optional Image Studio.")
    ap.add_argument("--source-only", action="store_true", help="Only stage source files and validate zero secret leakage (skip runtime/deps/model).")
    ap.add_argument("--skip-smoke-test", action="store_true")
    args = ap.parse_args(argv)

    staged = stage_source_files(ROOT, args.staging)
    print(f"Staged {len(staged)} clean source files into {args.staging}", flush=True)

    if args.source_only:
        print("Source-only staging completed and verified clean.")
        return 0

    py_exe = install_standalone_python(args.staging, python_version=args.python_version, python_dir=args.python_dir)
    bundle_vc_runtime_dlls(args.staging)
    install_dependencies(args.staging, py_exe)
    if args.with_image_studio:
        bundle_onnx_model(args.staging, model_path=args.model_path)

    if not args.skip_smoke_test:
        run_bundle_smoke_test(args.staging, py_exe, with_image_studio=args.with_image_studio)

    # Remove any runtime DB created during smoke test so installer ships clean (keeping data/models/)
    data_dir = args.staging / "data"
    if data_dir.is_dir():
        for item in list(data_dir.iterdir()):
            if item.name != "models":
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
    for leftover in (".env", "logs"):
        p = args.staging / leftover
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists():
            p.unlink(missing_ok=True)

    verify_staged_tree(args.staging)
    print(f"Bundle ready for Inno Setup at {args.staging}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
