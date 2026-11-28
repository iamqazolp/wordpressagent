"""Tiện ích dùng chung cho các tab Gradio (đọc giá trị component, không chứa nghiệp vụ)."""
from __future__ import annotations


def extract_file_paths(files) -> list[str]:
    """Trích xuất danh sách đường dẫn file an toàn từ Gradio input."""
    if not files:
        return []
    paths = []
    for f in files:
        if isinstance(f, str):
            paths.append(f)
        elif hasattr(f, "name"):
            paths.append(f.name)
        else:
            paths.append(str(f))
    return paths


def extract_gallery_paths(items) -> list[str]:
    """Trích đường dẫn ảnh từ giá trị gr.Gallery (tuple (path, caption), dict hoặc str)."""
    paths: list[str] = []
    for it in items or []:
        if isinstance(it, (tuple, list)) and it:
            it = it[0]
        if isinstance(it, dict):
            it = it.get("path") or (it.get("image") or {}).get("path") or it.get("name")
        elif not isinstance(it, str):
            it = getattr(getattr(it, "image", it), "path", None)
        if it and str(it) not in paths:
            paths.append(str(it))
    return paths


def merge_image_selection(gallery_items, new_files) -> list[str]:
    """Bộ ảnh cuối cùng = ảnh còn lại trong album (sau khi xoá) + ảnh mới tải thêm, giữ thứ tự, bỏ trùng."""
    merged = extract_gallery_paths(gallery_items)
    for p in extract_file_paths(new_files):
        if p not in merged:
            merged.append(p)
    return merged


def extract_id_from_choice(choice_str: str | None) -> int | None:
    """Trích xuất ID từ chuỗi hiển thị '#12 - Tên sản phẩm...'"""
    if not choice_str or not choice_str.startswith("#"):
        return None
    try:
        id_part = choice_str.split(" - ")[0].replace("#", "").strip()
        return int(id_part)
    except Exception:
        return None


def friendly_error(exc: Exception, fallback: str = "Đã xảy ra lỗi không mong muốn. Vui lòng thử lại.") -> str:
    """Chuyển exception kỹ thuật thành thông báo ngắn gọn, dễ hiểu cho người dùng cuối."""
    raw = str(exc or "").strip()
    low = raw.lower()
    if any(k in low for k in ("timed out", "timeout", "readtimeout", "connecttimeout")):
        return "Kết nối quá hạn. Kiểm tra mạng hoặc thử lại sau ít giây."
    if any(k in low for k in ("connectionerror", "connection refused", "name or service not known", "nodename nor servname")):
        return "Không thể kết nối tới máy chủ. Kiểm tra lại URL và kết nối mạng."
    if "401" in low or "unauthorized" in low:
        return "Lỗi xác thực (401). Kiểm tra lại khóa API hoặc WP App Password trong Cài đặt."
    if "403" in low or "forbidden" in low:
        return "Không đủ quyền thực hiện (403). Kiểm tra quyền tài khoản WordPress."
    if "404" in low or "not found" in low:
        return "Không tìm thấy tài nguyên trên máy chủ (404)."
    if "file not found" in low or "no such file" in low:
        return "Không tìm thấy tệp trên máy. Hãy tải lại tệp và thử lại."
    if raw and len(raw) <= 140 and "\n" not in raw and "Traceback" not in raw and "<" not in raw:
        return raw
    return fallback
