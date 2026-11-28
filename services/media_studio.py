"""
services/media_studio.py
Lop dich vu cho Image Studio:
- Chinh sua, phong to bang Real-ESRGAN AI va toi uu anh don le / hang loat
- Tao cap anh soi chi tiet 100% (make_detail_comparison)
- Thay the anh trong kho bai viet cuc bo (replace_post_image / replace_all_post_images)
- Duyet, tra cuu theo URL, tai ve, ghi de giu nguyen URL (co xac minh URL) va khoi phuc anh tren WordPress
- Dong goi plugin WordPress wpa-media-replace.zip san sang tai len WP Admin
"""
from __future__ import annotations

import json
import logging
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from core import ai_upscaler, image_enhancer, wp_media
from core.image_enhancer import (
    RESIZE_PRESETS,
    STUDIO_DIR,
    EditParams,
    EditResult,
    convert_image_extension,
    enhance_image,
    get_upscale_engine_name,
    is_rembg_available,
)
from db import crud
from db.database import PROJECT_ROOT, session_scope
from services import images as images_service
from services import sites as site_service
from services.errors import ServiceError

logger = logging.getLogger(__name__)

_WP_PLUGIN_DIR = PROJECT_ROOT / "wp-plugin" / "wpa-media-replace"
_NO_WATERMARK_SENTINELS = {"", "none", "không dùng", "khong dung"}


@dataclass
class RemoteMediaItem:
    id: int
    title: str
    url: str
    filename: str
    mime_type: str
    width: int
    height: int
    file_size: int
    date: str


def _to_remote_item(data: dict[str, Any]) -> RemoteMediaItem:
    return RemoteMediaItem(
        id=int(data["id"]),
        title=str(data.get("title") or ""),
        url=str(data.get("url") or data.get("source_url") or ""),
        filename=str(data.get("filename") or ""),
        mime_type=str(data.get("mime_type") or ""),
        width=int(data.get("width") or 0),
        height=int(data.get("height") or 0),
        file_size=int(data.get("file_size") or 0),
        date=str(data.get("date") or ""),
    )


def _require_site_config(site_name: str) -> dict[str, Any]:
    name = (site_name or "").strip()
    if not name:
        raise ServiceError("Vui lòng chọn website.")
    cfg = site_service.get_site_config(name)
    if not cfg:
        raise ServiceError(f"Không tìm thấy cấu hình website '{name}'.")
    return cfg


def _resolve_watermark_config(watermark_site: str | None) -> tuple[str | None, str, float]:
    site = (watermark_site or "").strip()
    if site.lower() in _NO_WATERMARK_SENTINELS:
        return None, "bottom-right", 0.7
    cfg = site_service.get_site_config(site)
    if not cfg or not cfg.get("watermark_path"):
        return None, "bottom-right", 0.7
    try:
        opacity = float(cfg.get("watermark_opacity") if cfg.get("watermark_opacity") not in (None, "") else 0.7)
    except (TypeError, ValueError):
        opacity = 0.7
    position = str(cfg.get("watermark_position") or "bottom-right")
    return str(cfg["watermark_path"]), position, opacity


def is_rembg_ready() -> bool:
    """Kiem tra thu vien tach nen rembg da san sang chua."""
    return is_rembg_available()


def is_ai_upscaler_ready() -> bool:
    """Kiem tra engine AI lam net / phong to Real-ESRGAN ONNX da san sang chua."""
    return ai_upscaler.is_ai_upscaler_available()


def make_detail_comparison(
    original_path: str | Path,
    edited_path: str | Path,
    crop_size: int = 420,
) -> tuple[str, str]:
    """Tao cap anh cat trung tam 100% de so sanh do sac net truoc/sau."""
    if not original_path or not edited_path:
        raise ServiceError("Cần cả ảnh gốc và ảnh đã chỉnh sửa để soi chi tiết.")
    try:
        return image_enhancer.make_detail_comparison(
            original_path=original_path,
            edited_path=edited_path,
            crop_size=crop_size,
            output_dir=STUDIO_DIR / "comparisons",
        )
    except FileNotFoundError as e:
        raise ServiceError(str(e)) from e
    except Exception as e:
        raise ServiceError(f"Không thể tạo ảnh soi chi tiết: {e}") from e


def edit_image(input_path: str, params: EditParams) -> EditResult:
    """Xu ly 1 anh theo EditParams va tra ve EditResult."""
    if not input_path:
        return EditResult(
            success=False,
            original_path="",
            error="Chưa chọn ảnh đầu vào.",
            upscale_engine=image_enhancer.FALLBACK_ENGINE_NAME,
        )
    wm_path, wm_pos, wm_opacity = _resolve_watermark_config(params.watermark_site)
    return enhance_image(
        input_path=input_path,
        params=params,
        output_dir=STUDIO_DIR,
        watermark_path=wm_path,
        watermark_position=wm_pos,
        watermark_opacity=wm_opacity,
    )


def edit_image_batch(input_paths: list[str], params: EditParams) -> list[EditResult]:
    """Xu ly hang loat danh sach anh theo cung EditParams."""
    if not input_paths:
        return []
    wm_path, wm_pos, wm_opacity = _resolve_watermark_config(params.watermark_site)
    results: list[EditResult] = []
    for path in input_paths:
        res = enhance_image(
            input_path=path,
            params=params,
            output_dir=STUDIO_DIR,
            watermark_path=wm_path,
            watermark_position=wm_pos,
            watermark_opacity=wm_opacity,
        )
        results.append(res)
    return results


def _load_post_image_list(raw_json: str | None) -> list[str]:
    if not raw_json:
        return []
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, list):
            return [str(p) for p in parsed]
    except Exception:
        pass
    return []


def replace_post_image(post_id: int, image_index: int, new_image_path: str) -> list[str]:
    """
    Thay the 1 anh tai vi tri image_index cua bai viet trong kho (PostHistory):
    - Luu ben anh moi qua services.images.persist_images
    - Cap nhat PostHistory.image_paths_json trong DB
    - Tra ve danh sach duong dan anh da cap nhat.
    """
    if not new_image_path or not Path(new_image_path).is_file():
        raise ServiceError("Không tìm thấy file ảnh mới để lưu vào kho bài viết.")

    with session_scope() as db:
        post = crud.get_post_history_by_id(db, int(post_id))
        if not post:
            raise ServiceError(f"Không tìm thấy bài viết #{post_id} trong kho.")

        current_paths = _load_post_image_list(post.image_paths_json)
        idx = int(image_index)
        if idx < 0 or idx >= len(current_paths):
            raise ServiceError(f"Vị trí ảnh #{idx + 1} không hợp lệ (bài viết có {len(current_paths)} ảnh).")

        persisted_new = images_service.persist_images([new_image_path])
        if not persisted_new:
            raise ServiceError("Không thể lưu bền ảnh mới vào kho.")

        updated_paths = list(current_paths)
        updated_paths[idx] = persisted_new[0]

        updated = crud.update_post_history(
            db,
            int(post_id),
            image_paths_json=json.dumps(updated_paths, ensure_ascii=False),
        )
        if not updated:
            raise ServiceError(f"Không thể cập nhật danh sách ảnh cho bài viết #{post_id}.")
        return updated_paths


def replace_all_post_images(post_id: int, new_image_paths: list[str]) -> list[str]:
    """
    Thay the toan bo danh sach anh cua bai viet trong kho (PostHistory):
    - Luu ben tat ca anh moi qua services.images.persist_images
    - Cap nhat PostHistory.image_paths_json trong DB
    - Tra ve danh sach duong dan anh da cap nhat.
    """
    for p in new_image_paths or []:
        if not p or not Path(p).is_file():
            raise ServiceError(f"Không tìm thấy file ảnh: {p}")

    with session_scope() as db:
        post = crud.get_post_history_by_id(db, int(post_id))
        if not post:
            raise ServiceError(f"Không tìm thấy bài viết #{post_id} trong kho.")

        persisted = images_service.persist_images(list(new_image_paths or []))
        updated = crud.update_post_history(
            db,
            int(post_id),
            image_paths_json=json.dumps(persisted, ensure_ascii=False),
        )
        if not updated:
            raise ServiceError(f"Không thể cập nhật danh sách ảnh cho bài viết #{post_id}.")
        return persisted


def list_wp_media(
    site_name: str,
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[RemoteMediaItem], int]:
    """Lay danh sach anh trong Media Library cua website WordPress."""
    cfg = _require_site_config(site_name)
    try:
        raw_items, total = wp_media.list_media(cfg, search=search, page=page, per_page=per_page)
    except Exception as e:
        raise ServiceError(f"Không tải được thư viện ảnh: {e}") from e
    return [_to_remote_item(item) for item in raw_items], total


def lookup_wp_media_by_url(site_name: str, image_url: str) -> RemoteMediaItem:
    """Tim anh WordPress theo URL de dua vao Image Studio chinh sua giu nguyen URL."""
    cfg = _require_site_config(site_name)
    url = (image_url or "").strip()
    if not url:
        raise ServiceError("Vui lòng nhập URL ảnh WordPress.")
    try:
        found = wp_media.find_media_by_url(cfg, url)
    except Exception as e:
        raise ServiceError(f"Lỗi khi tra cứu URL ảnh: {e}") from e
    if not found:
        raise ServiceError("Không tìm thấy ảnh tương ứng trong Media Library của website.")
    return _to_remote_item(found)


def download_wp_media(site_name: str, media_item: RemoteMediaItem) -> str:
    """Tai file anh goc tu WordPress ve thu muc Studio de chinh sua."""
    cfg = _require_site_config(site_name)
    if not media_item or not media_item.url:
        raise ServiceError("Thông tin ảnh WordPress không hợp lệ.")
    dest_dir = STUDIO_DIR / "wp_downloads" / str(media_item.id)
    try:
        path = wp_media.download_media(cfg, media_item.url, dest_dir)
    except Exception as e:
        raise ServiceError(f"Không tải được ảnh từ WordPress: {e}") from e
    return str(path)


def check_wp_replace_plugin(site_name: str) -> dict[str, Any]:
    """Kiem tra trang thai plugin WPA Media Replace tren website."""
    cfg = _require_site_config(site_name)
    return wp_media.check_replace_plugin_health(cfg)


def _ensure_matching_extension(edited_path: Path, original_url: str) -> Path:
    """
    Dam bao file upload len WordPress co dung dinh dang voi URL goc (.jpg/.jpeg/.png/.webp)
    de plugin ghi de tai cho ma khong doi URL.
    """
    if not original_url:
        return edited_path
    orig_ext = Path(unquote(urlparse(original_url).path)).suffix.lower()
    if orig_ext not in (".jpg", ".jpeg", ".png", ".webp"):
        return edited_path

    cur_ext = edited_path.suffix.lower()
    same_jpeg = orig_ext in (".jpg", ".jpeg") and cur_ext in (".jpg", ".jpeg")
    if cur_ext == orig_ext or same_jpeg:
        return edited_path

    return convert_image_extension(edited_path, orig_ext, output_dir=STUDIO_DIR / "wp_upload_tmp")


def replace_wp_media_in_place(
    site_name: str,
    media_id: int,
    edited_file_path: str,
    original_url: str = "",
) -> dict[str, Any]:
    """
    Ghi de anh da chinh sua len WordPress giu nguyen URL goc:
    - Dam bao duoi file khop voi original_url (tu dong chuyen doi dinh dang neu can)
    - So sanh URL WordPress tra ve sau chuan hoa voi original_url, gan url_preserved=True
    - Raise ServiceError neu WordPress tra ve URL khac voi URL goc.
    """
    cfg = _require_site_config(site_name)
    if not media_id or int(media_id) <= 0:
        raise ServiceError("ID ảnh WordPress không hợp lệ.")
    src = Path(edited_file_path or "")
    if not edited_file_path or not src.is_file():
        raise ServiceError("Không tìm thấy file ảnh đã chỉnh sửa để ghi đè.")

    upload_path = src
    converted_temp: Path | None = None
    try:
        upload_path = _ensure_matching_extension(src, original_url)
        if upload_path != src:
            converted_temp = upload_path
        raw_result = wp_media.replace_media_in_place(cfg, int(media_id), upload_path)
    except ServiceError:
        raise
    except Exception as e:
        raise ServiceError(str(e)) from e
    finally:
        if converted_temp is not None:
            converted_temp.unlink(missing_ok=True)

    result = dict(raw_result) if isinstance(raw_result, dict) else {"ok": True, "id": int(media_id)}
    returned_url = str(result.get("url") or "").strip()
    orig_clean = (original_url or "").strip()

    if orig_clean:
        if returned_url:
            preserved = wp_media.urls_match(orig_clean, returned_url)
            if not preserved:
                raise ServiceError(
                    f"URL ảnh sau ghi đè không khớp URL gốc (gốc: {orig_clean} · trả về: {returned_url})."
                )
            result["url_preserved"] = True
        else:
            result["url"] = orig_clean
            result["url_preserved"] = True
    else:
        result["url_preserved"] = bool(result.get("url_preserved", True))

    return result


def restore_wp_media_backup(site_name: str, media_id: int) -> dict[str, Any]:
    """Khoi phuc anh goc tren WordPress tu ban sao luu cua plugin."""
    cfg = _require_site_config(site_name)
    if not media_id or int(media_id) <= 0:
        raise ServiceError("ID ảnh WordPress không hợp lệ.")
    try:
        return wp_media.restore_media_backup(cfg, int(media_id))
    except Exception as e:
        raise ServiceError(str(e)) from e


def batch_replace_wp_media(
    site_name: str,
    items: list[RemoteMediaItem],
    params: EditParams,
) -> list[dict[str, Any]]:
    """
    Tai ve, chinh sua theo EditParams va ghi de hang loat anh WordPress giu nguyen URL.
    Loi o tung anh duoc ghi nhan rieng, khong lam dung ca loat.
    """
    _require_site_config(site_name)
    if not items:
        return []

    results: list[dict[str, Any]] = []
    for item in items:
        entry: dict[str, Any] = {
            "id": item.id,
            "filename": item.filename,
            "url": item.url,
            "url_preserved": False,
            "success": False,
            "message": "",
            "orig_bytes": 0,
            "new_bytes": 0,
            "width": item.width,
            "height": item.height,
        }
        try:
            local_path = download_wp_media(site_name, item)
            edit_res = edit_image(local_path, params)
            if not edit_res.success or not edit_res.output_path:
                entry["message"] = edit_res.error or "Xử lý ảnh thất bại"
                results.append(entry)
                continue

            entry["orig_bytes"] = edit_res.orig_bytes
            entry["new_bytes"] = edit_res.new_bytes
            entry["width"] = edit_res.new_width
            entry["height"] = edit_res.new_height

            replace_res = replace_wp_media_in_place(
                site_name=site_name,
                media_id=item.id,
                edited_file_path=edit_res.output_path,
                original_url=item.url,
            )
            entry["success"] = True
            entry["url"] = str(replace_res.get("url") or item.url)
            entry["url_preserved"] = bool(replace_res.get("url_preserved", True))
            entry["message"] = str(replace_res.get("message") or "Đã ghi đè giữ nguyên URL")
        except ServiceError as e:
            entry["message"] = e.message
        except Exception as e:
            entry["message"] = str(e)
        results.append(entry)

    return results


def build_wp_plugin_zip() -> str:
    """
    Dong goi plugin wpa-media-replace thanh file .zip chuan WordPress de cai dat qua WP Admin.
    Tra ve duong dan tuyet doi toi file .zip.
    """
    plugin_php = _WP_PLUGIN_DIR / "wpa-media-replace.php"
    if not plugin_php.is_file():
        raise ServiceError("Không tìm thấy mã nguồn plugin WPA Media Replace.")

    export_dir = STUDIO_DIR / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    zip_path = export_dir / "wpa-media-replace.zip"

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(_WP_PLUGIN_DIR.rglob("*")):
            if file_path.is_file():
                rel = file_path.relative_to(_WP_PLUGIN_DIR).as_posix()
                zf.write(file_path, arcname=f"wpa-media-replace/{rel}")

    return str(zip_path)


__all__ = [
    "STUDIO_DIR",
    "RESIZE_PRESETS",
    "EditParams",
    "EditResult",
    "RemoteMediaItem",
    "get_upscale_engine_name",
    "is_rembg_ready",
    "is_ai_upscaler_ready",
    "make_detail_comparison",
    "edit_image",
    "edit_image_batch",
    "replace_post_image",
    "replace_all_post_images",
    "list_wp_media",
    "lookup_wp_media_by_url",
    "download_wp_media",
    "check_wp_replace_plugin",
    "replace_wp_media_in_place",
    "restore_wp_media_backup",
    "batch_replace_wp_media",
    "build_wp_plugin_zip",
]
