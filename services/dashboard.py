"""
services/dashboard.py — số liệu tổng quan cho trang Dashboard: thống kê bài, lịch sắp chạy, bài gần đây
và tình trạng kết nối các website.

Chỉ đọc. Trả dataclass thuần để UI nào cũng vẽ được (Gradio, web khác, API). Kiểm tra kết nối chạy song song,
có timeout và cache 5 phút — không gọi mạng mỗi lần mở trang.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import desc, func
from sqlalchemy.orm import defer

from core import wp_client
from core.timeutil import fmt_vn, now_vn
from db import crud
from db.database import session_scope
from db.models import PostHistory, ScheduledPost
from services.sync import edit_url

logger = logging.getLogger(__name__)

HEALTH_TTL_SECONDS = 300
HEALTH_TIMEOUT_SECONDS = 25
MAX_DAILY_SPAN = 180
ALL_TIME_MAX_DAILY_SPAN = 60

# Nhóm trạng thái trong kho bài -> nhóm hiển thị
BUCKET_OF = {
    "saved": "saved",
    "published": "published",
    "draft": "published",       # đã lên WordPress (ở dạng nháp WP) vẫn tính là đã đăng từ app
    "scheduled": "saved",       # đã hẹn giờ trên WordPress, chưa lên
    "failed": "failed",
    "trashed": "trashed",
    "missing": "trashed",
}
BUCKETS = ("published", "saved", "failed", "trashed")


@dataclass(frozen=True)
class DayCount:
    day: str                     # 'YYYY-MM-DD'
    published: int
    saved: int
    failed: int


@dataclass(frozen=True)
class SiteCount:
    site_name: str
    total: int
    published: int
    saved: int
    failed: int


@dataclass(frozen=True)
class RecentPost:
    id: int
    title: str
    site_name: str
    post_type: str
    status: str
    created_at: str              # GMT+7 đã định dạng
    url: str                     # link bài trên website ('' nếu chưa đăng)
    admin_url: str               # link sửa trong wp-admin ('' nếu chưa đăng)


@dataclass(frozen=True)
class DashboardStats:
    days: int
    totals: dict[str, int]       # published/saved/failed/trashed + 'total'
    daily: list[DayCount]        # đủ `days` ngày, ngày không có bài = 0
    by_site: list[SiteCount]
    pending_jobs: int
    next_job_time: str           # '' nếu không có lịch chờ
    recent: list[RecentPost]
    date_from: str = ""
    date_to: str = ""


@dataclass(frozen=True)
class SiteHealth:
    site_name: str
    url: str
    wp_ok: bool
    wc_ok: bool
    message: str
    checked_at: str              # GMT+7 đã định dạng

    @property
    def ok(self) -> bool:
        return self.wp_ok and self.wc_ok


def parse_date_input(value: date | datetime | str | None) -> date | None:
    """Chuyển đổi an toàn date / datetime / 'YYYY-MM-DD' / 'DD/MM/YYYY' -> date; trả None nếu rỗng hoặc không hợp lệ."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    if len(raw) > 10 and raw[4:5] == "-" and raw[7:8] == "-" and raw[10:11] in ("T", "t", " "):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return None


def resolve_date_preset(preset: str | None, today: date | None = None) -> tuple[date | None, date | None]:
    """Quy đổi preset thời gian nhanh sang khoảng (date_from, date_to) bao gồm cả 2 đầu."""
    key = (preset or "").strip().lower()
    if not key or key == "all":
        return None, None
    ref = parse_date_input(today) or now_vn().date()
    if key == "today":
        return ref, ref
    if key == "7d":
        return ref - timedelta(days=6), ref
    if key == "30d":
        return ref - timedelta(days=29), ref
    if key == "90d":
        return ref - timedelta(days=89), ref
    if key == "this_month":
        return ref.replace(day=1), ref
    if key == "last_month":
        last_day_prev = ref.replace(day=1) - timedelta(days=1)
        return last_day_prev.replace(day=1), last_day_prev
    return None, None


def _as_datetime(value):
    """func.min() trên SQLite trả chuỗi thay vì datetime."""
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return value


def get_stats(
    days: int = 30,
    recent_limit: int = 10,
    today: date | None = None,
    date_from: date | str | None = None,
    date_to: date | str | None = None,
    all_time: bool = False,
) -> DashboardStats:
    """Thống kê theo trạng thái / ngày / website, lịch chờ và bài gần đây (hỗ trợ lọc khoảng ngày và toàn thời gian)."""
    ref_today = parse_date_input(today) or now_vn().date()
    parsed_from = parse_date_input(date_from)
    parsed_to = parse_date_input(date_to)
    has_date_filter = parsed_from is not None or parsed_to is not None

    start_dt = datetime.combine(parsed_from, datetime.min.time()) if parsed_from is not None else None
    end_dt = datetime.combine(parsed_to, datetime.max.time()) if parsed_to is not None else None

    def _apply_range(query):
        if start_dt is not None:
            query = query.filter(PostHistory.created_at >= start_dt)
        if end_dt is not None:
            query = query.filter(PostHistory.created_at <= end_dt)
        return query

    with session_scope() as db:
        # Đếm bằng GROUP BY trong SQLite: không tải từng bài (kèm cả HTML) lên Python mỗi lần mở dashboard
        site_url = {s.id: (s.name, s.url) for s in crud.get_all_sites(db)}

        totals = {b: 0 for b in BUCKETS}
        per_site: dict[int, dict[str, int]] = {}
        total_count = 0

        status_site_q = db.query(PostHistory.status, PostHistory.site_id, func.count())
        if has_date_filter:
            status_site_q = _apply_range(status_site_q)
        by_status_site = status_site_q.group_by(PostHistory.status, PostHistory.site_id).all()
        for status, site_id, n in by_status_site:
            bucket = BUCKET_OF.get(status or "", "saved")
            totals[bucket] += n
            s = per_site.setdefault(site_id, {b: 0 for b in BUCKETS})
            s[bucket] += n
            total_count += n
        totals["total"] = total_count

        # Xác định khoảng ngày hiển thị trên biểu đồ daily
        chart_start: date | None = None
        chart_end: date | None = None
        if has_date_filter:
            if parsed_from is not None and parsed_to is not None:
                if parsed_from <= parsed_to:
                    chart_end = parsed_to
                    chart_start = max(parsed_from, chart_end - timedelta(days=MAX_DAILY_SPAN - 1))
            elif parsed_from is not None:
                _, max_created = _apply_range(
                    db.query(func.min(PostHistory.created_at), func.max(PostHistory.created_at))
                ).one()
                max_dt = _as_datetime(max_created)
                chart_end = max(ref_today, parsed_from, max_dt.date() if max_dt else parsed_from)
                chart_start = max(parsed_from, chart_end - timedelta(days=MAX_DAILY_SPAN - 1))
            else:
                assert parsed_to is not None
                min_created, _ = _apply_range(
                    db.query(func.min(PostHistory.created_at), func.max(PostHistory.created_at))
                ).one()
                min_dt = _as_datetime(min_created)
                chart_end = parsed_to
                if min_dt is not None:
                    chart_start = max(min_dt.date(), chart_end - timedelta(days=MAX_DAILY_SPAN - 1))
                else:
                    chart_start = chart_end - timedelta(days=min(max(days, 1), MAX_DAILY_SPAN) - 1)
        elif all_time:
            min_created, max_created = db.query(
                func.min(PostHistory.created_at), func.max(PostHistory.created_at)
            ).one()
            min_dt = _as_datetime(min_created)
            max_dt = _as_datetime(max_created)
            if min_dt is not None and max_dt is not None:
                min_day = min_dt.date()
                max_day = max_dt.date()
                # Neo chart_end vào max_day thay vì đệm thêm các ngày 0 bài đến today -> trục X luôn rõ chữ
                chart_end = max_day
                chart_start = max(min_day, chart_end - timedelta(days=ALL_TIME_MAX_DAILY_SPAN - 1))
            else:
                chart_end = ref_today
                chart_start = ref_today - timedelta(days=max(days, 1) - 1)
        else:
            chart_end = ref_today
            chart_start = ref_today - timedelta(days=days - 1)

        if chart_start is not None and chart_end is not None and chart_start <= chart_end:
            span_days = (chart_end - chart_start).days + 1
            per_day: dict[str, dict[str, int]] = {
                (chart_start + timedelta(days=i)).isoformat(): {b: 0 for b in BUCKETS}
                for i in range(span_days)
            }
            day_col = func.date(PostHistory.created_at)
            chart_start_dt = datetime.combine(chart_start, datetime.min.time())
            chart_end_dt = datetime.combine(chart_end, datetime.max.time())
            by_day_q = (
                db.query(day_col, PostHistory.status, func.count())
                .filter(PostHistory.created_at >= chart_start_dt)
                .filter(PostHistory.created_at <= chart_end_dt)
            )
            if has_date_filter:
                by_day_q = _apply_range(by_day_q)
            by_day = by_day_q.group_by(day_col, PostHistory.status).all()
            for day, status, n in by_day:
                if day in per_day:
                    per_day[day][BUCKET_OF.get(status or "", "saved")] += n
        else:
            span_days = 0
            per_day = {}

        daily = [DayCount(d, v["published"], v["saved"], v["failed"]) for d, v in per_day.items()]
        by_site = sorted(
            (SiteCount(site_url.get(sid, ("(đã xóa)", ""))[0], sum(v.values()), v["published"], v["saved"], v["failed"])
             for sid, v in per_site.items()),
            key=lambda x: x.total, reverse=True,
        )

        pending_count, next_time = (
            db.query(func.count(ScheduledPost.id), func.min(ScheduledPost.scheduled_time))
            .filter(ScheduledPost.status == "pending").one()
        )

        if has_date_filter:
            recent_q = db.query(PostHistory).options(defer(PostHistory.raw_html))
            recent_q = _apply_range(recent_q)
            recent_rows = (
                recent_q.order_by(desc(PostHistory.created_at), desc(PostHistory.id))
                .limit(recent_limit)
                .all()
            )
        else:
            recent_rows = crud.get_recent_posts(db, limit=recent_limit)
        recent = []
        for h in recent_rows:
            name, url = site_url.get(h.site_id, ("(đã xóa)", ""))
            live = h.status in ("published", "draft")
            recent.append(RecentPost(
                id=h.id,
                title=h.title or h.product_name,
                site_name=name,
                post_type=h.post_type or "product",
                status=h.status or "",
                created_at=fmt_vn(h.created_at),
                url=(h.wp_post_url or "") if live else "",
                admin_url=edit_url(url, h.wp_post_id) if (live and h.wp_post_id and url) else "",
            ))

        effective_days = span_days if (has_date_filter or all_time) else days
        return DashboardStats(
            days=effective_days,
            totals=totals,
            daily=daily,
            by_site=by_site,
            pending_jobs=pending_count,
            next_job_time=fmt_vn(_as_datetime(next_time)) if pending_count else "",
            recent=recent,
            date_from=parsed_from.isoformat() if parsed_from is not None else "",
            date_to=parsed_to.isoformat() if parsed_to is not None else "",
        )


# ── Tình trạng website (song song + cache) ───────────────────────────────────

_health_lock = threading.Lock()
_health_cache: tuple[float, list[SiteHealth]] | None = None


def _check_one(name: str, url: str, config: dict) -> SiteHealth:
    try:
        r = wp_client.test_connection(config)
        return SiteHealth(name, url, bool(r.get("wp_ok")), bool(r.get("wc_ok")), r.get("message", ""), fmt_vn(now_vn()))
    except Exception as e:  # noqa: BLE001 — một site lỗi không được làm hỏng cả bảng
        return SiteHealth(name, url, False, False, f"Lỗi: {e}", fmt_vn(now_vn()))


def cached_site_health(clock=time.monotonic) -> list[SiteHealth] | None:
    """Kết quả kiểm tra gần nhất nếu còn hạn (không gọi mạng); None nếu chưa có/đã hết hạn."""
    with _health_lock:
        if _health_cache and clock() - _health_cache[0] < HEALTH_TTL_SECONDS:
            return list(_health_cache[1])
    return None


def check_sites(force: bool = False, clock=time.monotonic) -> list[SiteHealth]:
    """
    Kiểm tra kết nối từng website song song. Dùng cache 5 phút trừ khi force=True.
    Site nào quá HEALTH_TIMEOUT_SECONDS thì báo "quá thời gian" thay vì treo cả trang.
    """
    global _health_cache
    if not force:
        cached = cached_site_health(clock)
        if cached is not None:
            return cached

    with session_scope() as db:
        targets = []
        for s in crud.get_all_sites(db):
            cfg = crud.get_site_config(db, s.id)
            if cfg:
                targets.append((s.name, s.url, cfg))

    results: list[SiteHealth] = []
    if targets:
        pool = ThreadPoolExecutor(max_workers=min(4, len(targets)))
        try:
            futures = [(n, u, pool.submit(_check_one, n, u, c)) for n, u, c in targets]
            deadline = time.monotonic() + HEALTH_TIMEOUT_SECONDS
            for n, u, f in futures:
                try:
                    results.append(f.result(timeout=max(0.1, deadline - time.monotonic())))
                except FutureTimeout:
                    results.append(SiteHealth(n, u, False, False, "Quá thời gian chờ kiểm tra kết nối.", fmt_vn(now_vn())))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    with _health_lock:
        _health_cache = (clock(), results)
    return list(results)


def clear_health_cache() -> None:
    global _health_cache
    with _health_lock:
        _health_cache = None
