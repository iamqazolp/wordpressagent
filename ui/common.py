"""Tiện ích dùng chung cho các tab Gradio (đọc giá trị component, không chứa nghiệp vụ)."""
from __future__ import annotations

import threading
import time
from typing import Any

import gradio as gr

from core.wp_client import _clean_price


# ── Chống chạy trùng khi bấm đúp nút đăng/ghi ─────────────────────────────────
# Khóa nút trên trình duyệt là chưa đủ: cú bấm thứ hai có thể tới server trước khi nút kịp mờ đi, và mỗi cú bấm
# lọt qua là một bộ sản phẩm trùng trên website thật. Vì vậy server giữ cờ "đang chạy" theo từng phiên trình duyệt.
_BUSY_TTL_SECONDS = 2 * 60 * 60
# Cú bấm muộn rơi đúng lúc vừa xong (nút vừa mở lại) cũng là bấm nhầm: bỏ qua trong vài giây.
_COOLDOWN_SECONDS = 3.0
_busy: dict[tuple[str, str], float] = {}
_finished: dict[tuple[str, str], float] = {}
_busy_guard = threading.Lock()


def _session_key(action: str, request: gr.Request | None) -> tuple[str, str] | None:
    session = getattr(request, "session_hash", None)
    return (action, str(session)) if session else None


def try_begin(action: str, request: gr.Request | None) -> bool:
    """Giữ cờ cho tác vụ. False nếu phiên này đang chạy, hoặc vừa chạy xong, chính tác vụ đó."""
    key = _session_key(action, request)
    if key is None:
        return True
    now = time.monotonic()
    with _busy_guard:
        for old in [k for k, started in _busy.items() if now - started > _BUSY_TTL_SECONDS]:
            del _busy[old]
        for old in [k for k, ended in _finished.items() if now - ended > _COOLDOWN_SECONDS]:
            del _finished[old]
        if key in _busy or key in _finished:
            return False
        _busy[key] = now
        return True


def finish(action: str, request: gr.Request | None) -> None:
    key = _session_key(action, request)
    if key is not None:
        with _busy_guard:
            if _busy.pop(key, None) is not None:
                _finished[key] = time.monotonic()


def begin_exclusive(action: str, busy_label: str, *values: Any):
    """
    Bước đầu của chuỗi `.click(begin_exclusive(...)).success(việc chính).then(end_exclusive(...))`.
    Trả `values` cho các output rồi khóa nút (output cuối). Nếu đang chạy thì raise, nên `.success()` phía sau không chạy.
    """
    def _begin(request: gr.Request):
        if not try_begin(action, request):
            raise gr.Error(
                "Tác vụ này đang chạy hoặc vừa chạy xong. Xem kết quả trước khi bấm lại; nếu chờ quá lâu, hãy tải lại trang.",
                title="Chưa chạy lại",
                print_exception=False,
            )
        return (*values, gr.update(interactive=False, value=busy_label))

    return _begin


def end_exclusive(action: str, idle_label: str):
    """Bước cuối của chuỗi: bỏ cờ và mở lại nút. Gắn bằng `.then()` để chạy cả khi việc chính bị lỗi."""
    def _end(request: gr.Request):
        finish(action, request)
        return gr.update(interactive=True, value=idle_label)

    return _end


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


# ── Ô nhập giá: hiện 4.500.000 cho dễ đọc, nhưng luôn lưu và gửi đi 4500000 ──
def format_price_input(value: Any) -> str:
    """'4500000' hoặc '4500000.00' -> '4.500.000'. Nội dung không phải giá thì giữ nguyên."""
    text = str(value or "").strip()
    clean = _clean_price(text)
    if not clean or "." in clean:
        return clean or text
    return f"{int(clean):,}".replace(",", ".")


def parse_price_input(value: Any) -> str:
    """Ngược lại của format_price_input, dùng trước khi lưu hoặc gửi lên WordPress."""
    text = str(value or "").strip()
    return _clean_price(text) or text


# Chạy ngay trên trình duyệt khi rời ô: không đi qua server nên không thể ghi giá của bài cũ đè lên bài vừa mở.
PRICE_FORMAT_JS = r"""(v) => {
  const text = String(v ?? '').trim();
  const bare = text.replace(/vnđ|vnd|[₫đ\s]/gi, '');
  if (!/^\d[\d.,]*$/.test(bare)) return text;
  const c = bare.replace(/[.,]+$/, '');
  const m = c.match(/([.,])(\d{1,2})$/);
  let whole = c;
  if (m && !c.slice(0, m.index).includes(m[1])) {
    whole = c.slice(0, m.index);
    if (Number(m[2]) !== 0) return whole.replace(/\D/g, '') + '.' + m[2];
  }
  return whole.replace(/\D/g, '').replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+$)/g, '.');
}"""


def bind_price_format(*boxes: gr.Textbox) -> None:
    """Tự thêm dấu chấm hàng nghìn khi người dùng rời ô giá hoặc nhấn Enter."""
    for box in boxes:
        box.blur(fn=None, inputs=[box], outputs=[box], js=PRICE_FORMAT_JS)
        box.submit(fn=None, inputs=[box], outputs=[box], js=PRICE_FORMAT_JS)
