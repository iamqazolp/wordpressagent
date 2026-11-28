"""
core/wp_media.py
Client lam viec voi WordPress Media Library va plugin WPA Media Replace (ghi de anh giu nguyen URL).
Su dung chung session va helper xac thuc tu core/wp_client.py.
"""
from __future__ import annotations

import html
import logging
import mimetypes
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import requests

from core import wp_client
from core.wp_client import _get_wp_auth, _safe_call, describe_upload_error, get_session

logger = logging.getLogger(__name__)

_ORIG_GET = requests.get
_ORIG_POST = requests.post

DEFAULT_DOWNLOAD_MAX_BYTES = 30 * 1024 * 1024  # 30 MB
_DIM_SUFFIX_RE = re.compile(r"-\d+x\d+$", re.IGNORECASE)
_WP_VARIANT_SUFFIX_RE = re.compile(r"-(scaled|rotated)$", re.IGNORECASE)

_MIME_BY_EXT: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def _http_callers():
    """Tra ve (get_fn, post_fn), ton trong monkeypatch tren requests hoac wp_client.requests trong test."""
    session = get_session()
    if requests.get is not _ORIG_GET:
        get_fn = requests.get
    elif wp_client.requests.get is not wp_client._ORIG_GET:
        get_fn = wp_client.requests.get
    else:
        get_fn = session.get

    if requests.post is not _ORIG_POST:
        post_fn = requests.post
    elif wp_client.requests.post is not wp_client._ORIG_POST:
        post_fn = wp_client.requests.post
    else:
        post_fn = session.post

    return get_fn, post_fn


def _extract_rendered(value: Any) -> str:
    if isinstance(value, dict):
        return html.unescape(str(value.get("rendered") or ""))
    return html.unescape(str(value or ""))


def _normalize_media_item(raw: dict[str, Any]) -> dict[str, Any]:
    """Chuan hoa ban ghi media tu WP REST API (/wp/v2/media)."""
    source_url = str(raw.get("source_url") or "")
    parsed_path = unquote(urlparse(source_url).path)
    filename = Path(parsed_path).name if parsed_path else ""

    details = raw.get("media_details") or {}
    if not isinstance(details, dict):
        details = {}

    width = int(details.get("width") or 0)
    height = int(details.get("height") or 0)
    file_size = int(details.get("filesize") or 0)

    return {
        "id": int(raw["id"]),
        "title": _extract_rendered(raw.get("title")),
        "source_url": source_url,
        "url": source_url,
        "filename": filename,
        "mime_type": str(raw.get("mime_type") or ""),
        "width": width,
        "height": height,
        "file_size": file_size,
        "date": str(raw.get("date") or ""),
        "media_details": details,
    }


def _canonical_stem_and_ext(url_or_name: str) -> tuple[str, str]:
    """
    Tach ten file goc (bo hau to -300x300, -scaled, -rotated cua WordPress).
    Vi du: 'may-bom-scaled-300x300.jpg' -> ('may-bom', '.jpg')
    """
    parsed = urlparse(url_or_name)
    name = unquote(Path(parsed.path if parsed.scheme or "/" in url_or_name else url_or_name).name)
    p = Path(name)
    stem = p.stem
    ext = p.suffix.lower()
    stem = _DIM_SUFFIX_RE.sub("", stem)
    stem = _WP_VARIANT_SUFFIX_RE.sub("", stem)
    stem = _DIM_SUFFIX_RE.sub("", stem)
    return stem, ext


def _normalized_url_path(url: str) -> str:
    """Lay duong dan URL da decode va chuan hoa (khong gom query/fragment)."""
    parsed = urlparse((url or "").strip())
    return unquote(parsed.path).rstrip("/").lower()


def urls_match(url_a: str, url_b: str) -> bool:
    """
    So sanh hai URL anh WordPress sau khi chuan hoa:
    bo qua giao thuc http/https, query string (?ver=...), fragment va ma hoa phan tram.
    """
    a = (url_a or "").strip()
    b = (url_b or "").strip()
    if not a or not b:
        return False
    pa = urlparse(a)
    pb = urlparse(b)
    path_a = unquote(pa.path or "").rstrip("/").lower()
    path_b = unquote(pb.path or "").rstrip("/").lower()
    if not path_a or path_a != path_b:
        return False
    host_a = (pa.netloc or "").lower()
    host_b = (pb.netloc or "").lower()
    if host_a and host_b and host_a != host_b:
        return False
    return True


def _extract_wp_error_detail(response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            msg = data.get("message") or data.get("error") or ""
            if msg:
                return str(msg)[:200]
    except Exception:
        pass
    return (getattr(response, "text", "") or "")[:150].strip()


def _is_missing_route(response) -> bool:
    if getattr(response, "status_code", None) != 404:
        return False
    try:
        data = response.json()
        if isinstance(data, dict):
            code = str(data.get("code") or "")
            if code == "rest_no_route":
                return True
            if code.startswith("wpa_"):
                return False
    except Exception:
        pass
    return True


def list_media(
    site_config: dict,
    search: str = "",
    page: int = 1,
    per_page: int = 20,
) -> tuple[list[dict], int]:
    """
    Lay danh sach anh trong WordPress Media Library (GET /wp-json/wp/v2/media?media_type=image).
    Tra ve (danh_sach_media_chuan_hoa, tong_so_anh).
    """
    base_url = site_config["url"].rstrip("/")
    endpoint = f"{base_url}/wp-json/wp/v2/media"
    auth = _get_wp_auth(site_config)

    params: dict[str, Any] = {
        "media_type": "image",
        "page": max(1, int(page)),
        "per_page": max(1, min(100, int(per_page))),
        "orderby": "date",
        "order": "desc",
    }
    if search and search.strip():
        params["search"] = search.strip()

    s_get, _ = _http_callers()
    response = _safe_call(s_get, endpoint, auth=auth, params=params, timeout=20)
    if response.status_code == 400 and params["page"] > 1:
        return [], 0
    response.raise_for_status()

    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("Phản hồi Media Library không hợp lệ")

    items = [_normalize_media_item(item) for item in payload if isinstance(item, dict) and "id" in item]
    headers = getattr(response, "headers", None) or {}
    total_hdr = headers.get("X-WP-Total") or headers.get("x-wp-total")
    try:
        total = int(total_hdr) if total_hdr is not None else len(items)
    except (TypeError, ValueError):
        total = len(items)

    return items, total


def _match_candidate(target_url: str, target_path: str, target_stem: str, target_ext: str, item: dict) -> int:
    """
    Tinh diem khop giua URL nguoi dung va 1 attachment WP.
    Tra ve diem uu tien (cao hon = khop chinh xac hon; 0 = khong khop).
    """
    source_url = str(item.get("source_url") or "")
    source_path = _normalized_url_path(source_url)
    if not source_path:
        return 0

    # 1. Khop chinh xac duong dan URL
    if source_path == target_path:
        return 100

    # 2. Khop voi 1 trong cac kich thuoc thumbnail trong media_details.sizes
    details = item.get("media_details") or {}
    sizes = details.get("sizes") if isinstance(details, dict) else None
    if isinstance(sizes, dict):
        for size_info in sizes.values():
            if isinstance(size_info, dict):
                s_url = str(size_info.get("source_url") or "")
                if s_url and _normalized_url_path(s_url) == target_path:
                    return 90

    # 3. Khop duoi duong dan (truong hop khac domain/CDN hoac tien to)
    src_name = Path(source_path).name
    tgt_name = Path(target_path).name
    if src_name and tgt_name and src_name == tgt_name:
        return 80

    # 4. Khop ten goc sau khi bo hau to -scaled / -300x300
    src_stem, src_ext = _canonical_stem_and_ext(source_url)
    if src_stem.lower() == target_stem.lower() and (not target_ext or src_ext == target_ext):
        # Uu tien khop cung thu muc thang/nam (/2026/01/) neu ca hai deu co
        src_parent = str(Path(source_path).parent)
        tgt_parent = str(Path(target_path).parent)
        if src_parent and tgt_parent and src_parent == tgt_parent:
            return 75
        return 60

    return 0


def find_media_by_url(site_config: dict, image_url: str) -> dict | None:
    """
    Tim attachment tren WordPress tu URL anh (ho tro ca anh -scaled va anh thumbnail -300x300).
    Tra ve dict media chuan hoa hoac None neu khong tim thay.
    """
    raw_url = (image_url or "").strip()
    if not raw_url:
        return None

    target_path = _normalized_url_path(raw_url)
    target_stem, target_ext = _canonical_stem_and_ext(raw_url)
    if not target_stem:
        return None

    base_url = site_config["url"].rstrip("/")
    endpoint = f"{base_url}/wp-json/wp/v2/media"
    auth = _get_wp_auth(site_config)
    s_get, _ = _http_callers()

    search_terms = [target_stem]
    spaced = re.sub(r"[-_]+", " ", target_stem).strip()
    if spaced and spaced != target_stem:
        search_terms.append(spaced)

    best_item: dict | None = None
    best_score = 0

    for term in search_terms:
        response = _safe_call(
            s_get,
            endpoint,
            auth=auth,
            params={"media_type": "image", "search": term, "per_page": 50},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            continue

        for raw in payload:
            if not isinstance(raw, dict) or "id" not in raw:
                continue
            item = _normalize_media_item(raw)
            score = _match_candidate(raw_url, target_path, target_stem, target_ext, item)
            if score > best_score:
                best_score = score
                best_item = item

        if best_score >= 80:
            break

    return best_item


def download_media(
    site_config: dict,
    image_url: str,
    dest_dir: str | Path,
    max_bytes: int = DEFAULT_DOWNLOAD_MAX_BYTES,
) -> Path:
    """
    Tai anh tu WordPress ve thu muc cuc bo an toan (co timeout, gioi han dung luong, giu nguyen ten file goc).
    """
    url = (image_url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL ảnh không hợp lệ (phải bắt đầu bằng http:// hoặc https://)")

    raw_name = unquote(Path(parsed.path).name)
    safe_name = Path(raw_name).name.replace("\x00", "")
    if not safe_name or safe_name in (".", ".."):
        safe_name = "wp_media.jpg"

    target_dir = Path(dest_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    dest_path = target_dir / safe_name

    s_get, _ = _http_callers()
    response = _safe_call(s_get, url, stream=True, timeout=30)
    response.raise_for_status()

    headers = getattr(response, "headers", None) or {}
    content_length = headers.get("Content-Length") or headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_bytes:
                raise ValueError(f"Ảnh quá lớn (vượt giới hạn {max_bytes // (1024 * 1024)} MB)")
        except (TypeError, ValueError) as exc:
            if "quá lớn" in str(exc):
                raise

    written = 0
    try:
        with open(dest_path, "wb") as fh:
            if hasattr(response, "iter_content"):
                for chunk in response.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_bytes:
                        raise ValueError(f"Ảnh quá lớn (vượt giới hạn {max_bytes // (1024 * 1024)} MB)")
                    fh.write(chunk)
            else:
                data = getattr(response, "content", b"")
                if len(data) > max_bytes:
                    raise ValueError(f"Ảnh quá lớn (vượt giới hạn {max_bytes // (1024 * 1024)} MB)")
                written = len(data)
                fh.write(data)
    except Exception:
        dest_path.unlink(missing_ok=True)
        raise

    if written == 0:
        dest_path.unlink(missing_ok=True)
        raise ValueError("File tải về bị rỗng")

    return dest_path


def check_replace_plugin_health(site_config: dict) -> dict[str, Any]:
    """
    Kiem tra plugin WPA Media Replace da duoc cai dat va kich hoat tren website chua.
    """
    base_url = site_config["url"].rstrip("/")
    endpoint = f"{base_url}/wp-json/wpa-media/v1/health"
    auth = _get_wp_auth(site_config)
    s_get, _ = _http_callers()

    try:
        response = _safe_call(s_get, endpoint, auth=auth, timeout=10)
    except Exception as e:
        return {
            "installed": False,
            "version": None,
            "message": f"Không kết nối được website ({type(e).__name__})",
        }

    if response.status_code == 200:
        try:
            data = response.json()
        except Exception:
            data = {}
        version = str(data.get("version") or "1.0.0") if isinstance(data, dict) else "1.0.0"
        return {
            "installed": True,
            "version": version,
            "message": "Sẵn sàng",
        }

    if response.status_code == 404:
        return {
            "installed": False,
            "version": None,
            "message": "Chưa cài plugin WPA Media Replace",
        }

    return {
        "installed": False,
        "version": None,
        "message": f"Không thể xác thực plugin ({describe_upload_error(response)})",
    }


def _guess_image_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _MIME_BY_EXT:
        return _MIME_BY_EXT[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "image/jpeg"


def replace_media_in_place(
    site_config: dict,
    media_id: int,
    file_path: str | Path,
) -> dict[str, Any]:
    """
    Ghi de file anh cua attachment tren WordPress giu nguyen URL qua plugin WPA Media Replace.
    POST /wp-json/wpa-media/v1/replace/{media_id}
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Không tìm thấy file ảnh để tải lên: {file_path}")

    base_url = site_config["url"].rstrip("/")
    endpoint = f"{base_url}/wp-json/wpa-media/v1/replace/{int(media_id)}"
    auth = _get_wp_auth(site_config)
    mime_type = _guess_image_mime(path)

    _, s_post = _http_callers()
    with open(path, "rb") as fh:
        files = {"file": (path.name, fh, mime_type)}
        response = _safe_call(s_post, endpoint, auth=auth, files=files, timeout=60)

    if response.status_code == 200:
        data = response.json()
        return data if isinstance(data, dict) else {"ok": True, "id": int(media_id)}

    if _is_missing_route(response):
        raise RuntimeError("Chưa cài plugin WPA Media Replace trên website")

    detail = _extract_wp_error_detail(response)
    raise RuntimeError(
        f"Ghi đè ảnh #{media_id} thất bại (HTTP {response.status_code})"
        + (f": {detail}" if detail else "")
    )


def restore_media_backup(site_config: dict, media_id: int) -> dict[str, Any]:
    """
    Khoi phuc anh goc tu ban sao luu cua plugin WPA Media Replace.
    POST /wp-json/wpa-media/v1/restore/{media_id}
    """
    base_url = site_config["url"].rstrip("/")
    endpoint = f"{base_url}/wp-json/wpa-media/v1/restore/{int(media_id)}"
    auth = _get_wp_auth(site_config)

    _, s_post = _http_callers()
    response = _safe_call(s_post, endpoint, auth=auth, timeout=30)

    if response.status_code == 200:
        data = response.json()
        return data if isinstance(data, dict) else {"ok": True, "id": int(media_id)}

    if _is_missing_route(response):
        try:
            err_data = response.json()
            if isinstance(err_data, dict) and err_data.get("code") == "wpa_no_backup":
                raise RuntimeError(str(err_data.get("message") or "Không tìm thấy bản sao lưu của ảnh này"))
        except RuntimeError:
            raise
        except Exception:
            pass
        raise RuntimeError("Chưa cài plugin WPA Media Replace trên website")

    detail = _extract_wp_error_detail(response)
    raise RuntimeError(
        f"Khôi phục ảnh #{media_id} thất bại (HTTP {response.status_code})"
        + (f": {detail}" if detail else "")
    )


__all__ = [
    "urls_match",
    "list_media",
    "find_media_by_url",
    "download_media",
    "check_replace_plugin_health",
    "replace_media_in_place",
    "restore_media_backup",
]
