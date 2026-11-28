"""Unit tests cho lọc khoảng ngày (services/dashboard.py và services/posts.py)."""
from datetime import date, datetime, timedelta

from db.models import PostHistory, ScheduledPost, Site
from services import dashboard as dash
from services import posts as posts_svc


# ── parse_date_input ─────────────────────────────────────────────────────────

def test_parse_date_input_valid_formats():
    assert dash.parse_date_input(date(2026, 10, 5)) == date(2026, 10, 5)
    assert dash.parse_date_input(datetime(2026, 10, 5, 23, 59, 59)) == date(2026, 10, 5)
    assert dash.parse_date_input("2026-10-05") == date(2026, 10, 5)
    assert dash.parse_date_input("  2026-10-05  ") == date(2026, 10, 5)
    assert dash.parse_date_input("05/10/2026") == date(2026, 10, 5)
    assert dash.parse_date_input("5/10/2026") == date(2026, 10, 5)
    assert dash.parse_date_input("2026-10-05T14:30:00") == date(2026, 10, 5)
    assert dash.parse_date_input("2026-10-05 14:30:00") == date(2026, 10, 5)


def test_parse_date_input_blank_and_invalid():
    for bad in (None, "", "   ", "abc", "2026-02-30", "31/02/2026", "10-15-2026", 12345, []):
        assert dash.parse_date_input(bad) is None


# ── resolve_date_preset ──────────────────────────────────────────────────────

def test_resolve_date_preset_all_options():
    ref = date(2026, 11, 27)
    assert dash.resolve_date_preset("today", today=ref) == (date(2026, 11, 27), date(2026, 11, 27))
    assert dash.resolve_date_preset("7d", today=ref) == (date(2026, 11, 21), date(2026, 11, 27))
    assert dash.resolve_date_preset("30d", today=ref) == (date(2026, 10, 29), date(2026, 11, 27))
    assert dash.resolve_date_preset("90d", today=ref) == (date(2026, 8, 30), date(2026, 11, 27))
    assert dash.resolve_date_preset("this_month", today=ref) == (date(2026, 11, 1), date(2026, 11, 27))
    assert dash.resolve_date_preset("last_month", today=ref) == (date(2026, 10, 1), date(2026, 10, 31))
    assert dash.resolve_date_preset("all", today=ref) == (None, None)
    assert dash.resolve_date_preset("", today=ref) == (None, None)
    assert dash.resolve_date_preset(None, today=ref) == (None, None)
    assert dash.resolve_date_preset("unknown", today=ref) == (None, None)
    assert dash.resolve_date_preset("  TODAY ", today=ref) == (date(2026, 11, 27), date(2026, 11, 27))


def test_resolve_date_preset_last_month_year_and_leap_boundaries():
    assert dash.resolve_date_preset("last_month", today=date(2026, 1, 15)) == (date(2025, 12, 1), date(2025, 12, 31))
    assert dash.resolve_date_preset("last_month", today=date(2024, 3, 10)) == (date(2024, 2, 1), date(2024, 2, 29))


# ── dashboard.get_stats: date range & all_time ───────────────────────────────

def _seed_dashboard(mem_db):
    db = mem_db()
    s1 = Site(name="shop-a", url="https://a.example.com")
    s2 = Site(name="shop-b", url="https://b.example.com")
    db.add_all([s1, s2])
    db.commit()

    def add(site, title, status, dt):
        h = PostHistory(
            site_id=site.id,
            product_name=title,
            title=title,
            raw_html="<p>x</p>",
            post_type="product",
            status=status,
            created_at=dt,
        )
        db.add(h)
        db.commit()
        return h.id

    ids = {
        "sep": add(s1, "Sep Post", "published", datetime(2026, 9, 20, 10, 0, 0)),
        "oct_start": add(s1, "Oct Start", "published", datetime(2026, 10, 1, 0, 0, 0)),
        "oct_mid_a": add(s1, "Oct Mid A", "saved", datetime(2026, 10, 10, 12, 30, 0)),
        "oct_mid_b": add(s2, "Oct Mid B", "failed", datetime(2026, 10, 10, 18, 0, 0)),
        "oct_end": add(s2, "Oct End", "draft", datetime(2026, 10, 15, 23, 59, 59, 999999)),
        "nov": add(s1, "Nov Post", "published", datetime(2026, 11, 25, 9, 0, 0)),
    }
    db.add(
        ScheduledPost(
            product_name="Future",
            post_type="product",
            post_status="draft",
            status="pending",
            scheduled_time=datetime(2026, 12, 1, 8, 0, 0),
            site_names_json="[]",
            article_data_json="{}",
        )
    )
    db.commit()
    db.close()
    return ids


def test_dashboard_get_stats_strict_date_range(mem_db):
    ids = _seed_dashboard(mem_db)
    st = dash.get_stats(
        date_from="01/10/2026",
        date_to="2026-10-15",
        recent_limit=3,
        today=date(2026, 11, 27),
    )
    assert st.date_from == "2026-10-01"
    assert st.date_to == "2026-10-15"
    assert st.days == 15
    assert len(st.daily) == 15
    assert st.daily[0].day == "2026-10-01"
    assert st.daily[-1].day == "2026-10-15"

    # Strict totals within Oct 1 .. Oct 15 (oct_start=published, oct_mid_a=saved, oct_mid_b=failed, oct_end=draft->published)
    assert st.totals == {"published": 2, "saved": 1, "failed": 1, "trashed": 0, "total": 4}

    # Strict by_site within Oct 1 .. Oct 15 (shop-a: 2, shop-b: 2)
    by_site = {s.site_name: s for s in st.by_site}
    assert set(by_site) == {"shop-a", "shop-b"}
    assert (by_site["shop-a"].total, by_site["shop-a"].published, by_site["shop-a"].saved) == (2, 1, 1)
    assert (by_site["shop-b"].total, by_site["shop-b"].published, by_site["shop-b"].failed) == (2, 1, 1)

    # Daily bars match exact days
    by_day = {d.day: d for d in st.daily}
    assert (by_day["2026-10-01"].published, by_day["2026-10-01"].saved, by_day["2026-10-01"].failed) == (1, 0, 0)
    assert (by_day["2026-10-10"].published, by_day["2026-10-10"].saved, by_day["2026-10-10"].failed) == (0, 1, 1)
    assert (by_day["2026-10-15"].published, by_day["2026-10-15"].saved, by_day["2026-10-15"].failed) == (1, 0, 0)
    assert sum(d.published + d.saved + d.failed for d in st.daily) == 4

    # Strict recent sorted newest first, capped at recent_limit=3
    assert [r.id for r in st.recent] == [ids["oct_end"], ids["oct_mid_b"], ids["oct_mid_a"]]
    assert st.pending_jobs == 1


def test_dashboard_get_stats_open_ended_and_clamped_range(mem_db):
    _seed_dashboard(mem_db)
    # date_from only
    st_from = dash.get_stats(date_from=date(2026, 11, 1), today=date(2026, 11, 27))
    assert st_from.date_from == "2026-11-01" and st_from.date_to == ""
    assert st_from.totals["total"] == 1
    assert [r.title for r in st_from.recent] == ["Nov Post"]
    assert st_from.daily[0].day == "2026-11-01" and st_from.daily[-1].day == "2026-11-27"

    # date_to only
    st_to = dash.get_stats(date_to="2026-09-30", today=date(2026, 11, 27))
    assert st_to.date_from == "" and st_to.date_to == "2026-09-30"
    assert st_to.totals["total"] == 1
    assert [r.title for r in st_to.recent] == ["Sep Post"]
    assert st_to.daily[-1].day == "2026-09-30"

    # Wide span > 180 days: daily clamped to 180 days ending at date_to, totals still full SQL range
    st_wide = dash.get_stats(date_from="2025-01-01", date_to="2026-11-27", today=date(2026, 11, 27))
    assert st_wide.totals["total"] == 6
    assert len(st_wide.daily) == dash.MAX_DAILY_SPAN
    assert st_wide.daily[-1].day == "2026-11-27"

    # Reversed range returns empty cleanly
    st_rev = dash.get_stats(date_from="2026-11-01", date_to="2026-10-01", today=date(2026, 11, 27))
    assert st_rev.totals["total"] == 0 and st_rev.daily == [] and st_rev.by_site == [] and st_rev.recent == []


def test_dashboard_get_stats_all_time_shows_historical_posts(mem_db):
    db = mem_db()
    site = Site(name="hist", url="https://hist.example.com")
    db.add(site)
    db.commit()
    db.add_all([
        PostHistory(site_id=site.id, product_name="Oct 1", title="Oct 1", status="published", created_at=datetime(2026, 10, 5, 10, 0)),
        PostHistory(site_id=site.id, product_name="Oct 2", title="Oct 2", status="saved", created_at=datetime(2026, 10, 12, 15, 0)),
    ])
    db.commit()
    db.close()

    # Today is Nov 27, 2026 -> all_time anchors strictly to active span [Oct 5 .. Oct 12] without padding empty days to today!
    st_all = dash.get_stats(all_time=True, today=date(2026, 11, 27))
    assert st_all.totals["total"] == 2
    assert st_all.daily[0].day == "2026-10-05"
    assert st_all.daily[-1].day == "2026-10-12"
    assert len(st_all.daily) == 8
    assert sum(d.published + d.saved + d.failed for d in st_all.daily) == 2

    # Even if today is >180 days after the latest post, all_time anchors to [min_day .. max_day]
    st_far = dash.get_stats(all_time=True, today=date(2027, 10, 1))
    assert st_far.totals["total"] == 2
    assert st_far.daily[0].day == "2026-10-05"
    assert st_far.daily[-1].day == "2026-10-12"
    assert sum(d.published + d.saved + d.failed for d in st_far.daily) == 2

    # When active span exceeds ALL_TIME_MAX_DAILY_SPAN (60d), daily caps to last 60d ending at max_day while totals keep all posts
    db = mem_db()
    site = db.query(Site).first()
    db.add(PostHistory(site_id=site.id, product_name="Jan Old", title="Jan Old", status="published", created_at=datetime(2026, 1, 10, 9, 0)))
    db.commit()
    db.close()
    st_capped = dash.get_stats(all_time=True, today=date(2026, 11, 27))
    assert st_capped.totals["total"] == 3
    assert len(st_capped.daily) == dash.ALL_TIME_MAX_DAILY_SPAN
    assert st_capped.daily[-1].day == "2026-10-12"


def test_dashboard_get_stats_all_time_empty_db(mem_db):
    st = dash.get_stats(days=14, all_time=True, today=date(2026, 11, 27))
    assert st.totals["total"] == 0
    assert len(st.daily) == 14
    assert st.daily[-1].day == "2026-11-27"


def test_dashboard_get_stats_legacy_default_preserved(mem_db):
    _seed_dashboard(mem_db)
    st = dash.get_stats(days=30, today=date(2026, 11, 27))
    assert st.days == 30 and len(st.daily) == 30
    assert st.date_from == "" and st.date_to == ""
    assert st.totals["total"] == 6
    assert sum(d.published + d.saved + d.failed for d in st.daily) == 1  # only Nov 25 is within last 30d


# ── posts.list_posts: SQL date range filter before LIMIT ─────────────────────

def test_posts_list_date_range_applies_before_limit(mem_db):
    db = mem_db()
    site = Site(name="shop", url="https://shop.example.com")
    db.add(site)
    db.commit()

    # 2 old posts in Oct 2026 + 205 newer posts in Nov 2026 (> default limit=200)
    db.add_all([
        PostHistory(site_id=site.id, product_name="Old A", title="Old A", status="published", created_at=datetime(2026, 10, 5, 0, 0, 0)),
        PostHistory(site_id=site.id, product_name="Old B", title="Old B", status="saved", created_at=datetime(2026, 10, 20, 23, 59, 59, 999999)),
        PostHistory(site_id=site.id, product_name="Too Old", title="Too Old", status="saved", created_at=datetime(2026, 9, 30, 23, 59, 59)),
    ])
    db.add_all([
        PostHistory(
            site_id=site.id,
            product_name=f"New {i}",
            title=f"New {i}",
            status="saved",
            created_at=datetime(2026, 11, 20, 12, 0, 0) + timedelta(minutes=i),
        )
        for i in range(205)
    ])
    db.commit()
    db.close()

    # Without SQL pre-LIMIT filtering, default limit=200 would miss Oct posts completely
    oct_rows = posts_svc.list_posts(date_from="05/10/2026", date_to="2026-10-20")
    assert [r.product_name for r in oct_rows] == ["Old B", "Old A"]

    # Single-day filter via date objects
    single = posts_svc.list_posts(date_from=date(2026, 10, 5), date_to=date(2026, 10, 5))
    assert [r.product_name for r in single] == ["Old A"]

    # Open-ended date_to only (still pre-LIMIT!)
    until_oct = posts_svc.list_posts(date_to="20/10/2026")
    assert [r.product_name for r in until_oct] == ["Old B", "Old A", "Too Old"]

    # Combined with status filter
    oct_published = posts_svc.list_posts(statuses=("published",), date_from="2026-10-01", date_to="2026-10-31")
    assert [r.product_name for r in oct_published] == ["Old A"]

    # Backward compatibility when None / blank / invalid
    assert len(posts_svc.list_posts()) == 200
    assert len(posts_svc.list_posts(date_from="", date_to="invalid")) == 200
