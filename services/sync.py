"""
services/sync.py — đồng bộ với WordPress: phát hiện bài trùng, xem danh sách trên website (chỉ đọc),
làm mới trạng thái bài đã đăng, liên kết bài WP có sẵn và đưa bài vào thùng rác.

An toàn:
  * Đọc (list/search/get) không bao giờ ghi lên WordPress.
  * Xóa CHỈ là chuyển vào thùng rác (core.wp_client.trash_item không có tuỳ chọn xóa vĩnh viễn) và
    luôn cần `confirm=True` từ người gọi.
  * Cập nhật bài (PUT) nằm ở services/posts.publish_saved_post(update_existing=True).
Trả dataclass thuần; không import UI.
"""
from __future__ import annotations

import difflib
import json
import logging
import unicodedata
from dataclasses import dataclass

from core import taxonomy_service, wp_client
from core.timeutil import now_vn, utc_iso_to_vn
from db import crud
from db.database import session_scope
from db.models import PostHistory, SiteTaxonomy
from services.errors import ServiceError
from services.taxonomy import loads_list, normalize_category_ids, scope_of

logger = logging.getLogger(__name__)

DUPLICATE_THRESHOLD = 0.72

# Trạng thái WordPress -> trạng thái lưu trong kho bài (PostHistory.status)
_REMOTE_TO_LOCAL = {
    "publish": "published",
    "draft": "draft",
    "pending": "draft",
    "private": "draft",
    "future": "draft",
    "trash": "trashed",
}
SYNCABLE_STATUSES = ("published", "draft")


@dataclass(frozen=True)
class RemoteItem:
    id: int
    title: str
    status: str                  # trạng thái gốc của WordPress (publish/draft/trash...)
    url: str
    modified: str                # giờ GMT+7 đã định dạng ('-' nếu không có)
    type: str                    # 'product' | 'post'
    local_post_id: int | None    # id trong kho bài nếu bài này do app đăng/đã liên kết


@dataclass(frozen=True)
class RemotePage:
    items: list[RemoteItem]
    total: int
    page: int
    per_page: int


@dataclass(frozen=True)
class RemoteImageRef:
    id: int | None
    url: str
    alt: str = ""
    role: str = "inline"


@dataclass(frozen=True)
class RemoteItemDetail:
    id: int
    title: str
    status: str
    url: str
    edit_url: str
    modified: str
    type: str
    content: str
    short_description: str
    regular_price: str
    sale_price: str
    categories: list[str]
    tags: list[str]
    images: list[RemoteImageRef]
    local_post_id: int | None


@dataclass(frozen=True)
class DuplicateMatch:
    wp_id: int
    title: str
    status: str
    url: str
    similarity: float            # 0..1
    local_post_id: int | None


@dataclass(frozen=True)
class DuplicateResult:
    site_name: str
    matches: list[DuplicateMatch]
    error: str = ""              # có lỗi thì không kết luận được (không chặn việc đăng)


@dataclass(frozen=True)
class StatusChange:
    post_id: int
    old: str
    new: str


@dataclass(frozen=True)
class RefreshReport:
    checked: int
    changes: list[StatusChange]
    errors: list[str]


@dataclass(frozen=True)
class PullSyncReport:
    site_name: str
    fetched: int
    created: int
    updated: int
    conflicts: int
    errors: list[str]


@dataclass(frozen=True)
class PushSyncResult:
    post_id: int
    wp_post_id: str
    wp_post_url: str
    sync_state: str
    conflict: bool = False
    message: str = ""


# ── Tiện ích thuần ───────────────────────────────────────────────────────────

def _fold(text: str) -> str:
    """Hạ chữ thường + bỏ dấu + gộp khoảng trắng để so khớp tên sản phẩm tiếng Việt."""
    t = unicodedata.normalize("NFKD", (text or "").replace("đ", "d").replace("Đ", "D"))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in t).split())


def similarity(a: str, b: str) -> float:
    """Độ giống 0..1. Chuỗi này chứa chuỗi kia (sau khi chuẩn hóa) coi như ≥ 0.9."""
    fa, fb = _fold(a), _fold(b)
    if not fa or not fb:
        return 0.0
    ratio = difflib.SequenceMatcher(None, fa, fb).ratio()
    if fa in fb or fb in fa:
        ratio = max(ratio, 0.9)
    return ratio


def _modified_vn(item: dict) -> str:
    """Giờ sửa cuối theo GMT+7. Ưu tiên trường UTC (*_gmt) vì giờ 'local' của WP phụ thuộc cài đặt múi giờ của site."""
    return utc_iso_to_vn(item.get("modified_gmt")) if item.get("modified_gmt") else (item.get("modified") or "-")


def edit_url(site_url: str, wp_id: int | str) -> str:
    return f"{site_url.rstrip('/')}/wp-admin/post.php?post={wp_id}&action=edit"


def local_status_for(remote_status: str | None) -> str:
    """Trạng thái kho bài tương ứng với trạng thái WordPress (None = bài không còn trên WP)."""
    if remote_status is None:
        return "missing"
    return _REMOTE_TO_LOCAL.get(remote_status, "draft")


# ── Truy cập site ────────────────────────────────────────────────────────────

def _site_and_config(db, site_name: str):
    site = crud.get_site_by_name(db, site_name)
    if not site:
        raise ServiceError(f"Không tìm thấy website '{site_name}'.")
    cfg = crud.get_site_config(db, site.id)
    if not cfg:
        raise ServiceError(f"Không đọc được cấu hình của website '{site_name}'.")
    return site, cfg


def _local_ids_by_wp_id(db, site_id: int, wp_ids: list) -> dict[str, int]:
    if not wp_ids:
        return {}
    rows = (
        db.query(PostHistory.id, PostHistory.wp_post_id)
        .filter(PostHistory.site_id == site_id, PostHistory.wp_post_id.in_([str(i) for i in wp_ids]))
        .order_by(PostHistory.id)
        .all()
    )
    out: dict[str, int] = {}
    for pid, wid in rows:
        out[str(wid)] = pid  # nếu có nhiều bản ghi trùng id WP, lấy bản mới nhất
    return out


# ── Danh sách trên website (chỉ đọc) ─────────────────────────────────────────

def list_remote(site_name: str, post_type: str, status: str = "any", search: str = "", page: int = 1, per_page: int = 20) -> RemotePage:
    """Sản phẩm/bài đang có trên website. Raise ServiceError nếu không đọc được."""
    scope = scope_of(post_type)
    with session_scope() as db:
        site, cfg = _site_and_config(db, site_name)
        try:
            items, total = wp_client.list_items(cfg, scope, page=page, per_page=per_page, status=status, search=search.strip())
        except Exception as e:
            logger.exception("Không đọc được danh sách từ WordPress")
            raise ServiceError(f"Không đọc được danh sách từ {site_name}: {e}")
        local = _local_ids_by_wp_id(db, site.id, [i["id"] for i in items])
        return RemotePage(
            items=[
                RemoteItem(
                    id=i["id"], title=i["title"], status=i["status"], url=i["url"], type=i["type"],
                    modified=_modified_vn(i), local_post_id=local.get(str(i["id"])),
                )
                for i in items
            ],
            total=total, page=page, per_page=per_page,
        )


# ── Phát hiện bài trùng ──────────────────────────────────────────────────────

def find_duplicates(site_name: str, name: str, post_type: str, threshold: float = DUPLICATE_THRESHOLD, limit: int = 5) -> list[DuplicateMatch]:
    """
    Tìm sản phẩm/bài đã có trên website có tên giống `name` (không tính bài đã vào thùng rác).
    Raise ServiceError khi không đọc được website — nơi gọi nên coi là "không kiểm tra được", không chặn đăng.
    """
    if not (name or "").strip():
        return []
    scope = scope_of(post_type)
    with session_scope() as db:
        site, cfg = _site_and_config(db, site_name)
        try:
            items, _ = wp_client.list_items(cfg, scope, page=1, per_page=20, status="any", search=name.strip())
        except Exception as e:
            logger.exception("Không kiểm tra được bài trùng")
            raise ServiceError(f"Không kiểm tra được bài trùng trên {site_name}: {e}")
        local = _local_ids_by_wp_id(db, site.id, [i["id"] for i in items])
    matches = []
    for it in items:
        if it["status"] == "trash":
            continue
        score = similarity(name, it["title"])
        if score >= threshold:
            matches.append(DuplicateMatch(
                wp_id=it["id"], title=it["title"], status=it["status"], url=it["url"],
                similarity=round(score, 2), local_post_id=local.get(str(it["id"])),
            ))
    matches.sort(key=lambda m: m.similarity, reverse=True)
    return matches[:limit]


def check_articles(articles: dict, post_type: str) -> list[DuplicateResult]:
    """Kiểm tra trùng cho từng website của bài đang soạn (articles_state). Không bao giờ raise."""
    results = []
    for site_name, art in (articles or {}).items():
        name = art.get("product_name") or art.get("title") or ""
        try:
            results.append(DuplicateResult(site_name, find_duplicates(site_name, name, post_type)))
        except ServiceError as e:
            results.append(DuplicateResult(site_name, [], error=str(e)))
        except Exception as e:  # noqa: BLE001 — phòng thủ: kiểm tra trùng không được làm hỏng luồng chính
            logger.exception("Lỗi không mong đợi khi kiểm tra trùng")
            results.append(DuplicateResult(site_name, [], error=str(e)))
    return results


def check_saved_post(post_id: int) -> DuplicateResult:
    """Kiểm tra trùng cho 1 bài trong kho (bỏ qua chính bài WP mà bài này đã liên kết)."""
    with session_scope() as db:
        h = crud.get_post_history_by_id(db, post_id)
        if not h or not h.site:
            raise ServiceError("Không tìm thấy bài viết.")
        site_name, name, ptype, own_wp = h.site.name, h.product_name or h.title or "", h.post_type, h.wp_post_id
    matches = [m for m in find_duplicates(site_name, name, ptype) if str(m.wp_id) != str(own_wp or "")]
    return DuplicateResult(site_name, matches)


# ── Liên kết / làm mới trạng thái / thùng rác ────────────────────────────────

def link_remote(post_id: int, wp_id: int) -> str:
    """
    Gắn một sản phẩm/bài ĐÃ CÓ trên WordPress vào bài trong kho (để lần sau 'Cập nhật' ghi đè đúng bài đó,
    thay vì đăng thêm bản trùng). Chỉ đọc WordPress; chỉ ghi DB. Trả trạng thái kho bài mới.
    """
    with session_scope() as db:
        h = crud.get_post_history_by_id(db, post_id)
        if not h or not h.site:
            raise ServiceError("Không tìm thấy bài viết.")
        _, cfg = _site_and_config(db, h.site.name)
        try:
            item = wp_client.get_item(cfg, scope_of(h.post_type), wp_id)
        except Exception as e:
            raise ServiceError(f"Không đọc được bài #{wp_id} trên WordPress: {e}")
        if item is None:
            raise ServiceError(f"Không có bài #{wp_id} trên website (loại nội dung: {scope_of(h.post_type)}).")
        h.wp_post_id = str(item["id"])
        h.wp_post_url = item["url"]
        h.status = local_status_for(item["status"])
        if item.get("modified_gmt"):
            h.wp_modified_gmt = str(item["modified_gmt"])
        db.commit()
        return h.status


def refresh_statuses(site_name: str | None = None) -> RefreshReport:
    """
    Đọc trạng thái hiện tại trên WordPress của các bài đã đăng từ app (draft → publish, vào thùng rác, bị xóa...)
    và cập nhật kho bài. Chỉ đọc WordPress. Lỗi từng bài được gom lại, không dừng cả lượt.
    """
    changes: list[StatusChange] = []
    errors: list[str] = []
    checked = 0
    with session_scope() as db:
        q = db.query(PostHistory).filter(PostHistory.wp_post_id.isnot(None), PostHistory.wp_post_id != "",
                                         PostHistory.status.in_(SYNCABLE_STATUSES))
        if site_name:
            site = crud.get_site_by_name(db, site_name)
            if not site:
                raise ServiceError(f"Không tìm thấy website '{site_name}'.")
            q = q.filter(PostHistory.site_id == site.id)
        configs: dict[int, dict | None] = {}
        for h in q.order_by(PostHistory.id).all():
            if h.site_id not in configs:
                configs[h.site_id] = crud.get_site_config(db, h.site_id)
            cfg = configs[h.site_id]
            if not cfg:
                errors.append(f"#{h.id}: thiếu cấu hình website")
                continue
            checked += 1
            try:
                item = wp_client.get_item(cfg, scope_of(h.post_type), h.wp_post_id)
            except Exception as e:
                errors.append(f"#{h.id}: {e}")
                continue
            new = local_status_for(item["status"] if item else None)
            if item and item["url"]:
                h.wp_post_url = item["url"]
            if new != h.status:
                changes.append(StatusChange(h.id, h.status, new))
                h.status = new
        db.commit()
    return RefreshReport(checked, changes, errors)


def trash_post(post_id: int, confirm: bool) -> str:
    """
    Đưa bài (đã đăng lên WordPress) vào THÙNG RÁC. Cần confirm=True. Không xóa vĩnh viễn, không xóa bản ghi trong
    kho bài (xóa bản ghi là thao tác riêng của tab Kho bài). Trả thông điệp kết quả.
    """
    if not confirm:
        raise ServiceError("Cần tick ô xác nhận trước khi chuyển bài vào thùng rác WordPress.")
    with session_scope() as db:
        h = crud.get_post_history_by_id(db, post_id)
        if not h or not h.site:
            raise ServiceError("Không tìm thấy bài viết.")
        if not h.wp_post_id:
            raise ServiceError("Bài này chưa được đăng lên WordPress (không có ID bài WP) nên không có gì để xóa.")
        _, cfg = _site_and_config(db, h.site.name)
        try:
            wp_client.trash_item(cfg, scope_of(h.post_type), h.wp_post_id)
        except Exception as e:
            logger.exception("Lỗi chuyển bài vào thùng rác")
            raise ServiceError(f"WordPress không chấp nhận: {e}")
        h.status = "trashed"
        db.commit()
        return f"Đã chuyển bài WP #{h.wp_post_id} trên {h.site.name} vào thùng rác (khôi phục được trong wp-admin)."


# ── Quản lý chi tiết bài viết / sản phẩm trực tiếp trên WordPress ────────────

def _extract_term_names(raw_terms) -> list[str]:
    names: list[str] = []
    for item in raw_terms or []:
        name = item.get("name", "") if isinstance(item, dict) else str(item or "")
        name = str(name).strip()
        if name and name not in names:
            names.append(name)
    return names


def _build_remote_detail(db, site, cfg: dict, site_name: str, scope: str, wp_id: int | str) -> RemoteItemDetail:
    try:
        detail = wp_client.get_item_detail(cfg, scope, wp_id)
    except Exception as e:
        logger.exception("Không đọc được chi tiết từ WordPress")
        raise ServiceError(f"Không đọc được chi tiết #{wp_id} trên {site_name}: {e}")
    if detail is None:
        raise ServiceError(f"Không tìm thấy bài #{wp_id} trên {site_name} (loại nội dung: {scope}).")

    item_id = int(detail["id"])
    local = _local_ids_by_wp_id(db, site.id, [item_id])
    images = [
        RemoteImageRef(
            id=img.get("id"),
            url=str(img.get("url") or ""),
            alt=str(img.get("alt") or ""),
            role=str(img.get("role") or "inline"),
        )
        for img in (detail.get("images") or [])
        if isinstance(img, dict) and img.get("url")
    ]
    return RemoteItemDetail(
        id=item_id,
        title=str(detail.get("title") or ""),
        status=str(detail.get("status") or ""),
        url=str(detail.get("url") or ""),
        edit_url=edit_url(cfg["url"], item_id),
        modified=_modified_vn(detail),
        type=str(detail.get("type") or scope),
        content=str(detail.get("content") or ""),
        short_description=str(detail.get("short_description") or ""),
        regular_price=str(detail.get("regular_price") or ""),
        sale_price=str(detail.get("sale_price") or ""),
        categories=_extract_term_names(detail.get("categories")),
        tags=_extract_term_names(detail.get("tags")),
        images=images,
        local_post_id=local.get(str(item_id)),
    )


def get_remote_detail(site_name: str, post_type: str, wp_id: int | str) -> RemoteItemDetail:
    """Đọc toàn bộ chi tiết 1 bài viết hoặc sản phẩm trực tiếp trên WordPress (kèm danh sách ảnh)."""
    scope = scope_of(post_type)
    with session_scope() as db:
        site, cfg = _site_and_config(db, site_name)
        return _build_remote_detail(db, site, cfg, site_name, scope, wp_id)


def _resolve_category_ids(db, site_name: str, cfg: dict, scope: str, category_names: list[str]) -> list[int]:
    wanted = [str(n).strip() for n in category_names if n and str(n).strip()]
    if not wanted:
        return []

    def _index_cats(cats: list[dict]) -> dict[str, int]:
        idx: dict[str, int] = {}
        labels = taxonomy_service.category_labels(cats) if cats else {}
        for c in cats:
            cid = c.get("id")
            if cid is None:
                continue
            cid_int = int(cid)
            raw_name = wp_client._norm_name(str(c.get("name") or ""))
            if raw_name and raw_name not in idx:
                idx[raw_name] = cid_int
            full_label = wp_client._norm_name(str(labels.get(cid_int) or ""))
            if full_label and full_label not in idx:
                idx[full_label] = cid_int
        return idx

    def _match(idx: dict[str, int]) -> tuple[list[int], list[str]]:
        ids: list[int] = []
        missing: list[str] = []
        for raw_name in wanted:
            key = wp_client._norm_name(raw_name)
            cid = idx.get(key)
            if cid is None and "›" in raw_name:
                leaf = wp_client._norm_name(raw_name.split("›")[-1])
                cid = idx.get(leaf)
            if cid is not None:
                if cid not in ids:
                    ids.append(cid)
            else:
                missing.append(raw_name)
        return ids, missing

    cached = taxonomy_service.get_categories(db, site_name, scope)
    ids, missing = _match(_index_cats(cached))
    if missing:
        try:
            remote_cats = wp_client.fetch_categories(cfg, scope)
        except Exception as e:
            logger.warning("Không tải được danh mục từ WordPress khi cập nhật: %s", e)
            remote_cats = []
        if remote_cats:
            merged = _index_cats(remote_cats)
            for k, v in _index_cats(cached).items():
                merged.setdefault(k, v)
            ids, _ = _match(merged)
    return ids


def update_remote_item(
    site_name: str,
    post_type: str,
    wp_id: int | str,
    *,
    title: str,
    status: str,
    content: str,
    short_description: str = "",
    regular_price: str = "",
    sale_price: str = "",
    category_names: list[str] | None = None,
    tag_names: list[str] | None = None,
) -> RemoteItemDetail:
    """
    Cập nhật trực tiếp bài viết/sản phẩm đang có trên WordPress (PUT) và đồng bộ lại tiêu đề/trạng thái
    với kho bài cục bộ nếu đã liên kết. Trả về RemoteItemDetail đã làm mới.
    """
    clean_title = (title or "").strip()
    if not clean_title:
        raise ServiceError("Tiêu đề không được để trống.")
    clean_status = (status or "").strip() or "draft"
    scope = scope_of(post_type)

    with session_scope() as db:
        site, cfg = _site_and_config(db, site_name)

        if scope == "product":
            fields: dict = {
                "name": clean_title,
                "status": clean_status,
                "description": content or "",
                "short_description": short_description or "",
                "regular_price": wp_client._clean_price(regular_price),
                "sale_price": wp_client._clean_price(sale_price),
            }
        else:
            fields = {
                "title": clean_title,
                "status": clean_status,
                "content": content or "",
                "excerpt": short_description or "",
            }

        if category_names is not None:
            cat_ids = _resolve_category_ids(db, site_name, cfg, scope, category_names)
            fields["categories"] = [{"id": cid} for cid in cat_ids] if scope == "product" else cat_ids

        if tag_names is not None:
            clean_tags = [str(t).strip() for t in tag_names if t and str(t).strip()]
            tag_ids = wp_client.ensure_tags(cfg, scope, clean_tags) if clean_tags else []
            fields["tags"] = [{"id": tid} for tid in tag_ids] if scope == "product" else tag_ids

        try:
            updated = wp_client.update_item(cfg, scope, wp_id, fields)
        except Exception as e:
            logger.exception("Lỗi cập nhật bài viết/sản phẩm trên WordPress")
            raise ServiceError(f"Không cập nhật được bài #{wp_id} trên {site_name}: {e}")

        linked_rows = (
            db.query(PostHistory)
            .filter(PostHistory.site_id == site.id, PostHistory.wp_post_id == str(wp_id))
            .all()
        )
        if linked_rows:
            new_local_status = local_status_for(updated.get("status") or clean_status)
            new_url = updated.get("url") or ""
            for h in linked_rows:
                h.title = clean_title
                h.status = new_local_status
                if new_url:
                    h.wp_post_url = new_url
                if updated.get("modified_gmt"):
                    h.wp_modified_gmt = str(updated["modified_gmt"])
                h.sync_state = "synced"
            db.commit()

        return _build_remote_detail(db, site, cfg, site_name, scope, wp_id)


def trash_remote_item(site_name: str, post_type: str, wp_id: int | str, confirm: bool = False) -> str:
    """
    Chuyển trực tiếp 1 bài viết/sản phẩm trên WordPress vào thùng rác (cần confirm=True).
    Đồng bộ PostHistory.status = 'trashed' nếu có liên kết trong kho bài cục bộ.
    """
    if not confirm:
        raise ServiceError("Cần xác nhận trước khi chuyển bài vào thùng rác WordPress.")
    scope = scope_of(post_type)
    label = "sản phẩm" if scope == "product" else "bài viết"
    with session_scope() as db:
        site, cfg = _site_and_config(db, site_name)
        try:
            wp_client.trash_item(cfg, scope, wp_id)
        except Exception as e:
            logger.exception("Lỗi chuyển bài trực tiếp vào thùng rác")
            raise ServiceError(f"WordPress không chấp nhận chuyển {label} #{wp_id} vào thùng rác: {e}")

        linked_rows = (
            db.query(PostHistory)
            .filter(PostHistory.site_id == site.id, PostHistory.wp_post_id == str(wp_id))
            .all()
        )
        if linked_rows:
            for h in linked_rows:
                h.status = "trashed"
            db.commit()

        return f"Đã chuyển {label} WP #{wp_id} trên {site_name} vào thùng rác (có thể khôi phục trong wp-admin)."


# ── Đồng bộ 2 chiều bản địa (Pull / Push / Conflict / Bulk) ──────────────────

def _extract_category_ids(raw_cats) -> list[int]:
    ids: list[int] = []
    for item in raw_cats or []:
        cid = item.get("id") if isinstance(item, dict) else item
        try:
            cid_int = int(cid)
        except (TypeError, ValueError):
            continue
        if cid_int not in ids:
            ids.append(cid_int)
    return ids


def _normalize_remote_images(raw_images) -> list[dict]:
    out: list[dict] = []
    for img in raw_images or []:
        if not isinstance(img, dict):
            continue
        url = str(img.get("url") or "").strip()
        if not url:
            continue
        img_id = img.get("id")
        out.append({
            "id": int(img_id) if img_id is not None else None,
            "url": url,
            "alt": str(img.get("alt") or ""),
            "role": str(img.get("role") or "inline"),
        })
    return out


def _cache_discovered_categories(db, site_id: int, scope: str, items: list[dict]) -> None:
    """Lưu bổ sung tên danh mục thu được từ các bài kéo về để bộ lọc danh mục hoạt động ngay mà không cần gọi thêm API."""
    discovered: dict[int, str] = {}
    for item in items:
        for cat in item.get("categories") or []:
            if not isinstance(cat, dict) or cat.get("id") is None:
                continue
            name = str(cat.get("name") or "").strip()
            if not name:
                continue
            try:
                cid = int(cat["id"])
            except (TypeError, ValueError):
                continue
            discovered.setdefault(cid, name)
    if not discovered:
        return
    existing_ids = {
        int(row[0])
        for row in db.query(SiteTaxonomy.wp_id)
        .filter(
            SiteTaxonomy.site_id == site_id,
            SiteTaxonomy.kind == "category",
            SiteTaxonomy.scope == scope,
            SiteTaxonomy.wp_id.in_(list(discovered.keys())),
        )
        .all()
    }
    now = now_vn()
    for cid, name in discovered.items():
        if cid not in existing_ids:
            db.add(
                SiteTaxonomy(
                    site_id=site_id,
                    kind="category",
                    scope=scope,
                    wp_id=cid,
                    name=name,
                    parent_id=None,
                    fetched_at=now,
                )
            )


def _apply_remote_detail_to_post(h: PostHistory, detail: dict, scope: str) -> None:
    title = str(detail.get("title") or "")
    content = str(detail.get("content") or "")
    short_desc = str(detail.get("short_description") or "")
    wp_id = str(detail.get("id") or h.wp_post_id or "")

    h.title = title
    if not (h.product_name or "").strip():
        h.product_name = title or f"#{wp_id}"
    h.raw_html = content
    h.short_description = short_desc
    h.regular_price = str(detail.get("regular_price") or "")
    h.sale_price = str(detail.get("sale_price") or "")
    h.post_type = str(detail.get("type") or scope)
    h.wp_post_id = wp_id
    h.wp_post_url = str(detail.get("url") or h.wp_post_url or "")
    h.status = local_status_for(detail.get("status"))
    h.category_ids_json = json.dumps(_extract_category_ids(detail.get("categories")), ensure_ascii=False)
    h.tags_json = json.dumps(_extract_term_names(detail.get("tags")), ensure_ascii=False)
    h.sync_state = "synced"
    h.wp_modified_gmt = str(detail.get("modified_gmt") or "")
    h.slug = str(detail.get("slug") or "")
    h.sku = str(detail.get("sku") or "")
    h.stock_status = str(detail.get("stock_status") or "")
    h.remote_images_json = json.dumps(_normalize_remote_images(detail.get("images")), ensure_ascii=False)
    h.builder_hint = str(
        detail.get("builder_hint")
        or wp_client.detect_page_builder(content)
        or wp_client.detect_page_builder(short_desc)
    )


def pull_from_wordpress(
    site_name: str,
    post_type: str = "Sản phẩm WooCommerce",
    max_pages: int = 5,
    per_page: int = 25,
) -> PullSyncReport:
    """
    Kéo bài viết/sản phẩm từ WordPress về SQLite (tối đa max_pages trang).
    - Bài mới -> thêm mới với sync_state='synced'.
    - Bài đã tồn tại và sync_state != 'local_edited' (và != 'conflict') -> ghi đè từ WP, sync_state='synced'.
    - Bài đang sync_state == 'local_edited' -> nếu modified_gmt trên WP khác bản lưu cục bộ thì đánh dấu 'conflict'
      (KHÔNG ghi đè bản sửa cục bộ); nếu không đổi thì giữ 'local_edited'.
    """
    scope = scope_of(post_type)
    fetched = created = updated = conflicts = 0
    errors: list[str] = []
    all_items: list[dict] = []

    with session_scope() as db:
        site, cfg = _site_and_config(db, site_name)

        for page in range(1, max(1, int(max_pages)) + 1):
            try:
                batch, total = wp_client.list_items_full(cfg, scope, page=page, per_page=per_page, status="any")
            except Exception as e:
                logger.exception("Lỗi kéo trang %s từ %s", page, site_name)
                errors.append(f"Trang {page}: {e}")
                break
            if not batch:
                break
            all_items.extend(batch)
            fetched += len(batch)
            if len(batch) < per_page or (total and fetched >= total):
                break

        _cache_discovered_categories(db, site.id, scope, all_items)

        seen_wp_ids: set[str] = set()
        for item in all_items:
            raw_id = item.get("id")
            wp_id = str(raw_id).strip() if raw_id is not None else ""
            if not wp_id or wp_id in seen_wp_ids:
                continue
            seen_wp_ids.add(wp_id)

            existing = (
                db.query(PostHistory)
                .filter(PostHistory.site_id == site.id, PostHistory.wp_post_id == wp_id)
                .order_by(PostHistory.id.desc())
                .first()
            )
            if existing is None:
                title = str(item.get("title") or "")
                row = PostHistory(
                    site_id=site.id,
                    product_name=title or f"#{wp_id}",
                    image_paths_json="[]",
                )
                _apply_remote_detail_to_post(row, item, scope)
                db.add(row)
                created += 1
            else:
                cur_state = (getattr(existing, "sync_state", None) or "local").strip()
                remote_mod = str(item.get("modified_gmt") or "")
                local_mod = str(getattr(existing, "wp_modified_gmt", None) or "")
                if cur_state == "local_edited":
                    if remote_mod and remote_mod != local_mod:
                        existing.sync_state = "conflict"
                        conflicts += 1
                elif cur_state == "conflict":
                    conflicts += 1
                else:
                    _apply_remote_detail_to_post(existing, item, scope)
                    updated += 1

        db.commit()

    return PullSyncReport(
        site_name=site_name,
        fetched=fetched,
        created=created,
        updated=updated,
        conflicts=conflicts,
        errors=errors,
    )


def push_to_wordpress(post_id: int, force: bool = False) -> PushSyncResult:
    """
    Đẩy 1 bài viết từ SQLite lên WordPress.
    - Nếu đã có wp_post_id và force=False: kiểm tra modified_gmt trên WP; nếu khác bản lưu cục bộ thì đánh dấu
      sync_state='conflict' và trả PushSyncResult(conflict=True).
    - Nếu không xung đột hoặc force=True: cập nhật nội dung/giá/slug/SKU/tồn kho qua update_item và taxonomy qua
      update_item_taxonomy, cập nhật sync_state='synced' và wp_modified_gmt mới.
    - Nếu chưa có wp_post_id: đăng bài mới qua services.posts.publish_saved_post và đánh dấu sync_state='synced'.
    """
    with session_scope() as db:
        h = crud.get_post_history_by_id(db, post_id)
        if not h or not h.site:
            raise ServiceError("Không tìm thấy bài viết.")
        site_name = h.site.name
        scope = scope_of(h.post_type)
        wp_id = (h.wp_post_id or "").strip()

        if not wp_id:
            # Thu thập dữ liệu rồi thoát session trước khi gọi publish_saved_post để tránh lồng transaction
            publish_args = dict(
                post_id=post_id,
                title=h.title or h.product_name or "",
                short_description=h.short_description or "",
                regular_price=h.regular_price or "",
                sale_price=h.sale_price or "",
                raw_html=h.raw_html or "",
                post_type=h.post_type or "product",
                post_status="publish" if h.status in ("published", "publish") else "draft",
            )
            extra_slug = (getattr(h, "slug", None) or "").strip()
            extra_sku = (getattr(h, "sku", None) or "").strip()
            extra_stock = (getattr(h, "stock_status", None) or "").strip()
        else:
            _, cfg = _site_and_config(db, site_name)

            if not force:
                try:
                    remote = wp_client.get_item(cfg, scope, wp_id)
                except Exception as e:
                    raise ServiceError(f"Không kiểm tra được bài #{wp_id} trên WordPress: {e}")
                if remote is None:
                    raise ServiceError(f"Bài #{wp_id} không còn tồn tại trên WordPress.")
                if remote.get("status") == "trash":
                    raise ServiceError(f"Bài #{wp_id} đang nằm trong thùng rác WordPress.")
                remote_mod = str(remote.get("modified_gmt") or "")
                local_mod = str(getattr(h, "wp_modified_gmt", None) or "")
                if remote_mod and local_mod and remote_mod != local_mod:
                    h.sync_state = "conflict"
                    db.commit()
                    return PushSyncResult(
                        post_id=post_id,
                        wp_post_id=wp_id,
                        wp_post_url=h.wp_post_url or str(remote.get("url") or ""),
                        sync_state="conflict",
                        conflict=True,
                        message="Bài trên WordPress vừa được sửa bởi người khác. Chọn Ghi đè hoặc Kéo lại từ WP.",
                    )

            wp_status = "publish" if h.status in ("published", "publish") else "draft"
            clean_title = (h.title or h.product_name or "").strip()
            if scope == "product":
                fields: dict = {
                    "name": clean_title,
                    "status": wp_status,
                    "description": h.raw_html or "",
                    "short_description": h.short_description or "",
                    "regular_price": wp_client._clean_price(h.regular_price or ""),
                    "sale_price": wp_client._clean_price(h.sale_price or ""),
                }
                if (getattr(h, "slug", None) or "").strip():
                    fields["slug"] = h.slug.strip()
                if (getattr(h, "sku", None) or "").strip():
                    fields["sku"] = h.sku.strip()
                if (getattr(h, "stock_status", None) or "").strip():
                    fields["stock_status"] = h.stock_status.strip()
            else:
                fields = {
                    "title": clean_title,
                    "status": wp_status,
                    "content": h.raw_html or "",
                    "excerpt": h.short_description or "",
                }
                if (getattr(h, "slug", None) or "").strip():
                    fields["slug"] = h.slug.strip()

            try:
                updated = wp_client.update_item(cfg, scope, wp_id, fields)
            except Exception as e:
                logger.exception("Lỗi đẩy bài #%s lên WordPress #%s", post_id, wp_id)
                raise ServiceError(f"Không đẩy được bài #{post_id} lên {site_name}: {e}")

            cat_ids = normalize_category_ids(loads_list(h.category_ids_json))
            tag_names = [str(t).strip() for t in loads_list(h.tags_json) if t and str(t).strip()]
            tag_ids = wp_client.ensure_tags(cfg, scope, tag_names) if tag_names else []
            try:
                tax_updated = wp_client.update_item_taxonomy(cfg, scope, wp_id, cat_ids, tag_ids)
            except Exception as e:
                logger.exception("Lỗi cập nhật danh mục/tag bài #%s lên WordPress #%s", post_id, wp_id)
                raise ServiceError(f"Đã cập nhật nội dung nhưng lỗi cập nhật danh mục/tag bài #{wp_id}: {e}")

            new_mod = str(
                (tax_updated or {}).get("modified_gmt")
                or (updated or {}).get("modified_gmt")
                or getattr(h, "wp_modified_gmt", None)
                or ""
            )
            if (updated or {}).get("url"):
                h.wp_post_url = str(updated["url"])
            h.status = local_status_for((updated or {}).get("status") or wp_status)
            h.wp_modified_gmt = new_mod
            h.sync_state = "synced"
            db.commit()

            return PushSyncResult(
                post_id=post_id,
                wp_post_id=wp_id,
                wp_post_url=h.wp_post_url or "",
                sync_state="synced",
                conflict=False,
                message=f"Đã đẩy bài #{post_id} lên {site_name} (WP #{wp_id}).",
            )

    # Nhánh đăng mới khi chưa có wp_post_id
    from services import posts as posts_svc

    outcome = posts_svc.publish_saved_post(**publish_args)
    with session_scope() as db:
        h = crud.get_post_history_by_id(db, post_id)
        if not h:
            raise ServiceError("Không tìm thấy bài viết sau khi đăng.")
        new_wp_id = (h.wp_post_id or "").strip()
        _, cfg = _site_and_config(db, site_name)
        extra_fields: dict = {}
        if extra_slug:
            extra_fields["slug"] = extra_slug
        if scope == "product":
            if extra_sku:
                extra_fields["sku"] = extra_sku
            if extra_stock:
                extra_fields["stock_status"] = extra_stock
        if new_wp_id and extra_fields:
            try:
                upd = wp_client.update_item(cfg, scope, new_wp_id, extra_fields)
                if upd and upd.get("modified_gmt"):
                    h.wp_modified_gmt = str(upd["modified_gmt"])
            except Exception as e:
                logger.warning("Không cập nhật được trường bổ sung (slug/sku/tồn kho) cho WP #%s: %s", new_wp_id, e)
        h.sync_state = "synced"
        db.commit()
        return PushSyncResult(
            post_id=post_id,
            wp_post_id=new_wp_id,
            wp_post_url=outcome.post_url or h.wp_post_url or "",
            sync_state="synced",
            conflict=False,
            message=f"Đã đăng bài #{post_id} lên {site_name} (WP #{new_wp_id}).",
        )


def pull_single_post(post_id: int) -> str:
    """Ép kéo phiên bản mới nhất từ WordPress cho 1 bài (ghi đè chỉnh sửa cục bộ, đặt sync_state='synced')."""
    with session_scope() as db:
        h = crud.get_post_history_by_id(db, post_id)
        if not h or not h.site:
            raise ServiceError("Không tìm thấy bài viết.")
        wp_id = (h.wp_post_id or "").strip()
        if not wp_id:
            raise ServiceError("Bài viết chưa liên kết với bài nào trên WordPress.")
        site, cfg = _site_and_config(db, h.site.name)
        scope = scope_of(h.post_type)
        try:
            detail = wp_client.get_item_detail(cfg, scope, wp_id)
        except Exception as e:
            raise ServiceError(f"Không đọc được bài #{wp_id} trên {site.name}: {e}")
        if detail is None:
            raise ServiceError(f"Không tìm thấy bài #{wp_id} trên {site.name}.")
        _cache_discovered_categories(db, site.id, scope, [detail])
        _apply_remote_detail_to_post(h, detail, scope)
        db.commit()
        return f"Đã kéo phiên bản mới nhất từ WordPress cho bài #{post_id} (WP #{wp_id})."


def bulk_update_posts(
    post_ids: list[int],
    *,
    new_status: str | None = None,
    price_delta_pct: float | None = None,
    push_to_wp: bool = False,
) -> list[dict]:
    """
    Cập nhật hàng loạt trạng thái và/hoặc điều chỉnh phần trăm giá gốc cho các bài được chọn,
    tùy chọn đẩy từng bài lên WordPress qua push_to_wordpress.
    Trả về list[{"post_id": int, "success": bool, "message": str}].
    """
    status_map = {
        "publish": "published",
        "published": "published",
        "draft": "draft",
        "saved": "saved",
        "trashed": "trashed",
    }
    normalized_status = status_map.get(new_status.strip(), new_status.strip()) if new_status and new_status.strip() else None

    results: list[dict] = []
    for pid in post_ids or []:
        with session_scope() as db:
            h = crud.get_post_history_by_id(db, pid)
            if not h:
                results.append({"post_id": pid, "success": False, "message": "Không tìm thấy bài viết."})
                continue

            changed = False
            if normalized_status is not None:
                h.status = normalized_status
                changed = True

            if price_delta_pct is not None:
                clean_p = wp_client._clean_price(h.regular_price or "")
                if clean_p:
                    base_price = float(clean_p)
                    adjusted = max(0, int(round(base_price * (1.0 + float(price_delta_pct) / 100.0))))
                    h.regular_price = str(adjusted)
                    changed = True

            if changed and (h.wp_post_id or "").strip():
                h.sync_state = "local_edited"
            db.commit()

        if push_to_wp:
            try:
                res = push_to_wordpress(pid, force=False)
                if res.conflict:
                    results.append({"post_id": pid, "success": False, "message": res.message})
                else:
                    results.append({"post_id": pid, "success": True, "message": res.message})
            except Exception as e:
                results.append({"post_id": pid, "success": False, "message": str(e)})
        else:
            results.append({"post_id": pid, "success": True, "message": f"Đã cập nhật bài #{pid}."})

    return results
