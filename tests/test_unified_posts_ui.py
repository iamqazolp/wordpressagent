"""Tests for unified Native Bài viết UI (ui/tab_history.py) and polished ui/tab_scheduler.py."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import gradio as gr
from PIL import Image
import pytest

from services import dashboard as dash_service
from services.media_studio import RemoteMediaItem
from ui import tab_dashboard, tab_history, tab_scheduler


_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u27BF"
    "]",
    flags=re.UNICODE,
)


def _make_img(path: Path, color=(20, 120, 200)) -> str:
    Image.new("RGB", (64, 64), color).save(path, format="JPEG")
    return str(path)


@dataclass
class _FakeRow:
    id: int
    product_name: str
    title: str
    site_name: str = "Shop A"
    post_type: str = "product"
    status: str = "published"
    image_count: int = 2
    regular_price: str = "500000"
    sale_price: str = "450000"
    category_ids: list[int] = field(default_factory=lambda: [1])
    tags: list[str] = field(default_factory=lambda: ["quạt"])
    taxonomy_summary: str = "Quạt · Tag: quạt"
    created_at: datetime | None = None
    wp_post_url: str = "https://shopa.test/p/101"
    sync_state: str = "synced"
    wp_post_id: str = "101"
    wp_modified_gmt: str = "2026-05-01T10:00:00"
    slug: str = "quat-cong-nghiep"
    sku: str = "SKU-101"
    stock_status: str = "instock"
    remote_images: list[dict] = field(default_factory=list)
    builder_hint: str = ""


@dataclass
class _FakeDetail:
    id: int
    site_name: str = "Shop A"
    site_url: str = "https://shopa.test"
    product_name: str = "Quạt X"
    title: str = "Quạt X"
    short_description: str = "<p>Ngắn</p>"
    regular_price: str = "500000"
    sale_price: str = "450000"
    raw_html: str = "<p>Chi tiết</p>"
    post_type: str = "product"
    status: str = "published"
    wp_post_url: str = "https://shopa.test/p/101"
    error_message: str = ""
    image_paths: list[str] = field(default_factory=list)
    existing_image_paths: list[str] = field(default_factory=list)
    category_ids: list[int] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    created_at: datetime | None = None
    published_at: datetime | None = None
    wp_post_id: str = "101"
    sync_state: str = "synced"
    wp_modified_gmt: str = "2026-05-01T10:00:00"
    slug: str = "quat-x"
    sku: str = "QX-01"
    stock_status: str = "instock"
    remote_images: list[dict] = field(default_factory=list)
    builder_hint: str = ""


# ── 1. Zero-emoji & smoke build checks ───────────────────────────────────────

def test_zero_emojis_in_history_and_scheduler_sources():
    root = Path(__file__).resolve().parent.parent
    for rel in (
        "ui/tab_dashboard.py",
        "ui/tab_history.py",
        "ui/tab_remote.py",
        "ui/tab_sites.py",
        "ui/tab_templates.py",
        "ui/tab_bulk.py",
        "ui/tab_scheduler.py",
    ):
        src = (root / rel).read_text(encoding="utf-8")
        found = _EMOJI_RE.findall(src)
        assert not found, f"Found emojis in {rel}: {found}"


def test_build_tab_history_and_scheduler_smoke():
    with (
        patch.object(tab_history.site_service, "list_site_names", return_value=["Shop A"]),
        patch.object(tab_history.post_service, "list_posts", return_value=[]),
        patch.object(tab_history.taxonomy_svc, "article_controls", return_value=SimpleNamespace(choices=[])),
        patch.object(tab_scheduler.sched_svc, "list_jobs", return_value=[]),
    ):
        with gr.Blocks():
            h = tab_history.build_tab_history()
            s = tab_scheduler.build_tab_scheduler()

    # Legacy compatibility keys required by ui/main_ui.py
    for k in (
        "site_filter",
        "status_filter",
        "refresh_btn",
        "history_table",
        "post_selector",
        "title_input",
        "short_desc_input",
        "reg_price_input",
        "sale_price_input",
        "images_gallery",
        "mini_editor",
        "images_upload",
        "post_type_selector",
        "post_status_selector",
        "save_edits_btn",
        "publish_single_btn",
        "update_single_btn",
        "sync",
        "delete_btn",
        "preview_output",
        "html_editor",
        "action_result_box",
        "post_info_box",
        "taxonomy",
    ):
        assert k in h, f"Missing legacy key: {k}"

    # New unified Posts hub keys
    for k in (
        "search_input",
        "sync_filter",
        "pull_wp_btn",
        "cat_filter",
        "sort_by",
        "date_preset",
        "date_from",
        "date_to",
        "missing_img_chk",
        "missing_cat_chk",
        "reset_filter_btn",
        "filter_count_html",
        "pull_status_banner",
        "builder_banner",
        "conflict_banner",
        "conflict_row",
        "force_push_btn",
        "pull_one_btn",
        "sku_input",
        "stock_status_dd",
        "slug_input",
        "push_wp_btn",
        "remote_img_box",
        "remote_img_picker",
        "replace_wp_img_btn",
        "restore_wp_img_btn",
        "bulk_apply_btn",
        "history_vlist_html",
        "history_vlist_click",
    ):
        assert k in h, f"Missing new key: {k}"

    # Compact master table + hidden legacy gallery + mounted Vertical Image List click bridge
    assert h["history_table"].max_height == 220
    assert h["images_gallery"].visible is False
    assert h["history_vlist_click"].visible is True
    assert h["history_vlist_click"].elem_id == tab_history.HISTORY_VLIST_TARGET_ID
    assert "wpa-vlist-bridge" in (h["history_vlist_click"].elem_classes or [])

    for k in ("taxonomy", "refresh_btn", "jobs_table", "job_id_input", "cancel_btn", "delete_btn", "action_status"):
        assert k in s
    assert s["jobs_table"].max_height == 220


# ── 2. Rich filter bar & table rendering ─────────────────────────────────────

def test_rich_filter_bar_forwards_params_and_renders_count_badge():
    captured = {}
    r1 = _FakeRow(id=1, product_name="Quạt X", title="Quạt X", sync_state="conflict", wp_post_id="77")

    def fake_list(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return [r1]

    with (
        patch.object(tab_history.post_service, "list_posts", side_effect=fake_list),
        patch.object(tab_history, "_count_total", return_value=86),
    ):
        df, sel_upd, count_html = tab_history.on_filter_posts(
            site_filter="Shop A",
            status_filter="Đã đăng",
            search="SKU-77",
            sync_filter="Xung đột",
            cat_filter=12,
            sort_by="Tên A-Z",
            missing_images=True,
            missing_category=True,
        )

    assert captured["args"] == ("Shop A", ("published",))
    assert captured["kwargs"] == {
        "search": "SKU-77",
        "sync_states": ("conflict",),
        "category_id": 12,
        "post_type": None,
        "missing_images": True,
        "missing_category": True,
        "sort_by": "title_asc",
        "date_from": None,
        "date_to": None,
    }
    assert len(df) == 1
    assert list(df.columns) == tab_history._TABLE_COLUMNS
    assert df.iloc[0]["Đồng bộ"] == "Xung đột (#77)"
    assert "https://" not in str(df.iloc[0]["Đồng bộ"])
    assert "Hiển thị 1 / 86 bài" in count_html
    assert sel_upd["value"].startswith("#1 - ")


def test_reset_filters_clears_all_controls():
    r1 = _FakeRow(id=5, product_name="Đèn A", title="Đèn A", sync_state="local", wp_post_id="")
    with (
        patch.object(tab_history.post_service, "list_posts", return_value=[r1]),
        patch.object(tab_history, "_count_total", return_value=10),
        patch.object(tab_history, "_load_category_filter_choices", return_value=[(tab_history.ALL, 0)]),
    ):
        out = tab_history.on_reset_filters()

    (
        search_v,
        site_v,
        status_v,
        sync_v,
        cat_upd,
        sort_v,
        miss_i,
        miss_c,
        date_preset_v,
        date_from_v,
        date_to_v,
        df,
        sel_upd,
        count_html,
    ) = out
    assert search_v == ""
    assert site_v == tab_history.ALL
    assert status_v == tab_history.ALL
    assert sync_v == tab_history.ALL
    assert cat_upd["value"] == 0
    assert sort_v == "Mới nhất"
    assert miss_i is False and miss_c is False
    assert date_preset_v == tab_history.DATE_ALL
    assert date_from_v == "" and date_to_v == ""
    assert len(df) == 1 and df.iloc[0]["Đồng bộ"] == "Chỉ ở máy"
    assert "Hiển thị 1 / 10 bài" in count_html
    assert sel_upd["value"].startswith("#5 - ")


def test_posts_date_range_filter_and_preset_change():
    captured = {}
    r1 = _FakeRow(id=21, product_name="Máy nén", title="Máy nén", created_at=datetime(2026, 10, 15, 9, 0))

    def fake_list(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return [r1]

    with (
        patch.object(tab_history.post_service, "list_posts", side_effect=fake_list),
        patch.object(tab_history, "_count_total", return_value=39),
    ):
        df, sel_upd, count_html = tab_history.on_filter_posts(
            site_filter="Shop A",
            date_from="2026-10-01",
            date_to="2026-10-31",
        )

    assert captured["kwargs"]["date_from"] == "2026-10-01"
    assert captured["kwargs"]["date_to"] == "2026-10-31"
    assert len(df) == 1
    assert sel_upd["value"].startswith("#21 - ")
    assert "Hiển thị 1 / 39 bài" in count_html

    captured.clear()
    with (
        patch.object(
            tab_history.dash_service,
            "resolve_date_preset",
            return_value=(date(2026, 11, 21), date(2026, 11, 27)),
        ) as mock_res,
        patch.object(tab_history.post_service, "list_posts", side_effect=fake_list),
        patch.object(tab_history, "_count_total", return_value=39),
    ):
        new_from, new_to, df2, sel_upd2, count_html2 = tab_history.on_date_preset_change(
            date_preset="7 ngày qua",
            site_filter=tab_history.ALL,
        )

    mock_res.assert_called_once_with("7d")
    assert new_from == "2026-11-21" and new_to == "2026-11-27"
    assert captured["kwargs"]["date_from"] == "2026-11-21"
    assert captured["kwargs"]["date_to"] == "2026-11-27"
    assert len(df2) == 1 and sel_upd2["value"].startswith("#21 - ")
    assert "Hiển thị 1 / 39 bài" in count_html2


# ── 2b. Dashboard date range filter, KPI icon tiles & chart polish ───────────

def _fake_stats(date_from: str = "2026-10-01", date_to: str = "2026-10-31") -> dash_service.DashboardStats:
    return dash_service.DashboardStats(
        days=31,
        totals={"published": 4, "saved": 2, "failed": 1, "trashed": 1, "total": 8},
        daily=[
            dash_service.DayCount("2026-10-10", published=2, saved=1, failed=0),
            dash_service.DayCount("2026-10-11", published=2, saved=1, failed=1),
        ],
        by_site=[dash_service.SiteCount("Shop A", total=8, published=4, saved=2, failed=1)],
        pending_jobs=2,
        next_job_time="28/11/2026 09:00",
        recent=[
            dash_service.RecentPost(
                id=10,
                title="Quạt hút",
                site_name="Shop A",
                post_type="product",
                status="published",
                created_at="10/10/2026 08:30",
                url="https://shopa.test/p/10",
                admin_url="https://shopa.test/wp-admin/post.php?post=10&action=edit",
            )
        ],
        date_from=date_from,
        date_to=date_to,
    )


def test_build_tab_dashboard_smoke_and_kpi_icons():
    st = _fake_stats()
    with (
        patch.object(tab_dashboard.dash_service, "get_stats", return_value=st),
        patch.object(tab_dashboard.dash_service, "cached_site_health", return_value=None),
    ):
        tab_dashboard._cached_stats = None
        with gr.Blocks():
            d = tab_dashboard.build_tab_dashboard()

    for k in (
        "date_preset",
        "date_from",
        "date_to",
        "apply_date_btn",
        "refresh_btn",
        "cards",
        "chart_hdr",
        "daily_plot",
        "sites_table",
        "recent_table",
        "health_btn",
        "health_table",
        "health_msg",
    ):
        assert k in d, f"Missing dashboard key: {k}"

    assert d["date_preset"].value == "Tất cả"
    assert d["apply_date_btn"].scale == 0
    assert d["refresh_btn"].scale == 0

    cards_markup = tab_dashboard.cards_markdown(st)
    for cls in (
        "wpa-kpi-icon-indigo",
        "wpa-kpi-icon-emerald",
        "wpa-kpi-icon-sky",
        "wpa-kpi-icon-rose",
        "wpa-kpi-icon-slate",
        "wpa-kpi-icon-amber",
    ):
        assert cls in cards_markup

    assert tab_dashboard._PLOT_COLOR_MAP == {
        "Đã đăng": "#059669",
        "Đã lưu": "#0284c7",
        "Lỗi": "#e11d48",
    }


def test_dashboard_date_preset_and_custom_range():
    st = _fake_stats("2026-10-01", "2026-10-31")
    calls = []

    def fake_get_stats(**kwargs):
        calls.append(kwargs)
        return st

    with (
        patch.object(
            tab_dashboard.dash_service,
            "resolve_date_preset",
            return_value=(date(2026, 11, 21), date(2026, 11, 27)),
        ) as mock_res,
        patch.object(tab_dashboard.dash_service, "get_stats", side_effect=fake_get_stats),
    ):
        new_from, new_to, cards_v, chart_hdr_v, daily_df, sites_df, recent_df = (
            tab_dashboard.on_dashboard_date_change("7 ngày qua")
        )

    mock_res.assert_called_once_with("7d")
    assert new_from == "2026-11-21" and new_to == "2026-11-27"
    assert calls[-1]["date_from"] == "2026-11-21"
    assert calls[-1]["date_to"] == "2026-11-27"
    assert calls[-1]["recent_limit"] == 50
    assert calls[-1]["all_time"] is False
    assert "7 ngày qua" in chart_hdr_v
    assert isinstance(daily_df, tab_dashboard.pd.DataFrame) and len(daily_df) == 6
    assert list(daily_df["Ngày"].unique()) == ["10-10", "10-11"]
    assert len(sites_df) == 1 and len(recent_df) == 1
    assert "wpa-kpi-icon-indigo" in cards_v

    # Custom range via Lọc ngày / Enter returns plain DataFrame so BarPlot redraws reliably
    calls.clear()
    with patch.object(tab_dashboard.dash_service, "get_stats", side_effect=fake_get_stats):
        preset_out, _cards, chart_hdr2, daily_df2, _sites, _recent = tab_dashboard.on_dashboard_date_apply(
            "2026-10-01", "2026-10-31"
        )

    assert preset_out == "Tùy chọn"
    assert calls[-1]["date_from"] == "2026-10-01"
    assert calls[-1]["date_to"] == "2026-10-31"
    assert calls[-1]["recent_limit"] == 50
    assert calls[-1]["all_time"] is False
    assert "2026-10-01" in chart_hdr2 and "2026-10-31" in chart_hdr2
    assert isinstance(daily_df2, tab_dashboard.pd.DataFrame) and len(daily_df2) == 6

    # Switching back to Tất cả uses all_time=True and clears inputs
    calls.clear()
    with patch.object(tab_dashboard.dash_service, "get_stats", side_effect=fake_get_stats):
        f_all, t_all, _c, chart_hdr_all, daily_df_all, _s, _r = tab_dashboard.on_dashboard_date_change("Tất cả")

    assert f_all == "" and t_all == ""
    assert calls[-1]["all_time"] is True
    assert calls[-1]["date_from"] is None and calls[-1]["date_to"] is None
    assert "Toàn bộ thời gian" in chart_hdr_all
    assert isinstance(daily_df_all, tab_dashboard.pd.DataFrame)


# ── 3. Pull from WordPress UI handler ────────────────────────────────────────

def test_pull_from_wordpress_aggregates_all_sites_and_refreshes():
    rep_a = SimpleNamespace(site_name="Shop A", fetched=20, created=5, updated=15, conflicts=0, errors=[])
    rep_b = SimpleNamespace(site_name="Shop B", fetched=22, created=7, updated=15, conflicts=0, errors=[])
    row = _FakeRow(id=10, product_name="Sản phẩm mới", title="Sản phẩm mới")

    mock_pull = MagicMock(side_effect=[rep_a, rep_b])
    with (
        patch.object(tab_history.site_service, "list_site_names", return_value=["Shop A", "Shop B"]),
        patch.object(tab_history.sync_service, "pull_from_wordpress", mock_pull, create=True),
        patch.object(tab_history.post_service, "list_posts", return_value=[row]),
        patch.object(tab_history, "_count_total", return_value=42),
        patch.object(tab_history, "_load_category_filter_choices", return_value=[(tab_history.ALL, 0)]),
    ):
        banner_upd, df, sel_upd, count_html, _cat_upd = tab_history.on_pull_from_wordpress(
            site_filter=tab_history.ALL
        )

    assert mock_pull.call_count == 2
    assert banner_upd["visible"] is True
    assert "Đã kéo 42 bài (12 mới, 30 cập nhật, 0 xung đột)" in banner_upd["value"]
    assert len(df) == 1
    assert sel_upd["value"].startswith("#10 - ")
    assert "Hiển thị 1 / 42 bài" in count_html


# ── 4. Push to WordPress (normal + conflict + force) & Pull single ───────────

def test_push_to_wordpress_normal_conflict_and_force():
    d_synced = _FakeDetail(id=12, sync_state="synced", wp_post_id="205")
    d_conflict = _FakeDetail(id=12, sync_state="conflict", wp_post_id="205")
    row = _FakeRow(id=12, product_name="Quạt X", title="Quạt X", sync_state="synced", wp_post_id="205")

    ok_res = SimpleNamespace(
        post_id=12,
        wp_post_id="205",
        wp_post_url="https://shopa.test/p/205",
        sync_state="synced",
        conflict=False,
        message="Đã cập nhật lên WordPress",
    )
    conflict_res = SimpleNamespace(
        post_id=12,
        wp_post_id="205",
        wp_post_url="https://shopa.test/p/205",
        sync_state="conflict",
        conflict=True,
        message="Bài trên WordPress vừa được sửa bởi người khác.",
    )

    with (
        patch.object(tab_history.sync_service, "push_to_wordpress", return_value=ok_res, create=True) as mock_push,
        patch.object(tab_history.post_service, "list_posts", return_value=[row]),
        patch.object(tab_history.post_service, "get_post", return_value=d_synced),
        patch.object(tab_history, "_count_total", return_value=1),
    ):
        msg, df, sel_upd, count_html, info_md, c_banner, c_row = tab_history.on_push_history_post(
            "#12 - Quạt X (Shop A) [Đã đăng]", force=False
        )
        mock_push.assert_called_once_with(12, force=False)
        assert "WP #205" in msg
        assert c_banner["visible"] is False and c_row["visible"] is False
        assert "Hiển thị 1 / 1 bài" in count_html
        assert "Bài viết #12" in info_md

    with (
        patch.object(tab_history.sync_service, "push_to_wordpress", return_value=conflict_res, create=True),
        patch.object(tab_history.post_service, "list_posts", return_value=[row]),
        patch.object(tab_history.post_service, "get_post", return_value=d_conflict),
        patch.object(tab_history, "_count_total", return_value=1),
    ):
        msg, _df, _sel, _cnt, _info, c_banner, c_row = tab_history.on_push_history_post(
            "#12 - Quạt X (Shop A) [Đã đăng]", force=False
        )
        assert "Xung đột đồng bộ" in msg
        assert c_banner["visible"] is True and c_row["visible"] is True

    with (
        patch.object(tab_history.sync_service, "push_to_wordpress", return_value=ok_res, create=True) as mock_force,
        patch.object(tab_history.post_service, "list_posts", return_value=[row]),
        patch.object(tab_history.post_service, "get_post", return_value=d_synced),
        patch.object(tab_history, "_count_total", return_value=1),
    ):
        msg, _df, _sel, _cnt, _info, c_banner, c_row = tab_history.on_push_history_post(
            "#12 - Quạt X (Shop A) [Đã đăng]", force=True
        )
        mock_force.assert_called_once_with(12, force=True)
        assert c_banner["visible"] is False and c_row["visible"] is False


def test_pull_single_post_resolves_conflict():
    row = _FakeRow(id=12, product_name="Quạt X", title="Quạt X", sync_state="synced", wp_post_id="205")
    with (
        patch.object(tab_history.sync_service, "pull_single_post", return_value="Đã kéo bản mới nhất #205", create=True) as mock_one,
        patch.object(tab_history.post_service, "list_posts", return_value=[row]),
        patch.object(tab_history, "_count_total", return_value=1),
    ):
        msg, df, sel_upd, count_html, c_banner, c_row = tab_history.on_pull_single_history_post(
            "#12 - Quạt X (Shop A) [Đã đăng]"
        )
    mock_one.assert_called_once_with(12)
    assert "205" in msg
    assert c_banner["visible"] is False and c_row["visible"] is False
    assert len(df) == 1 and sel_upd["value"].startswith("#12 - ")
    assert "Hiển thị 1 / 1 bài" in count_html


# ── 5. Detail extra banners (page builder & conflict) + remote images ────────

def test_select_post_extra_shows_builder_and_conflict_banners():
    d = _FakeDetail(
        id=9,
        sync_state="conflict",
        builder_hint="Flatsome UX",
        sku="FL-09",
        stock_status="outofstock",
        slug="quat-flatsome",
        remote_images=[{"id": 501, "url": "https://shopa.test/wp-content/uploads/a.jpg", "alt": "A", "role": "featured"}],
    )
    with patch.object(tab_history.post_service, "get_post", return_value=d):
        sku, stock, slug, b_upd, c_upd, c_row, r_imgs, r_box, r_pick, r_url_html, _r_st = (
            tab_history.on_select_history_post_extra("#9 - Quạt (Shop A) [Đã đăng]")
        )
    assert sku == "FL-09" and stock == "outofstock" and slug == "quat-flatsome"
    assert b_upd["visible"] is True and "Flatsome UX" in b_upd["value"] and "wp-admin" in b_upd["value"]
    assert c_upd["visible"] is True and c_row["visible"] is True
    assert len(r_imgs) == 1 and r_box["visible"] is True
    assert r_pick["value"].startswith("#1 [Ảnh đại diện]")
    assert "Media #501" in r_url_html


# ── 6. Click-Image-in-Gallery to Mini Editor & Remote WP Image Replace ───────

def test_gallery_click_selects_image_in_mini_editor(tmp_path):
    p1 = _make_img(tmp_path / "one.jpg", (255, 0, 0))
    p2 = _make_img(tmp_path / "two.jpg", (0, 255, 0))

    evt = SimpleNamespace(index=1)
    acc_upd, out_paths, picker_upd, active_orig, active_ed, _tf, slider_val, crop_val, meta_html, st_html = (
        tab_history.on_gallery_image_select(evt, [p1, p2], None)
    )
    assert acc_upd["open"] is True
    assert out_paths == [p1, p2]
    assert picker_upd["value"] == "#2 - two.jpg"
    assert active_orig == p2
    assert active_ed == ""
    assert slider_val == (p2, p2)
    assert crop_val == p2
    assert "64×64" in meta_html
    assert "two.jpg" in st_html


def test_history_vertical_image_list_render_and_click(tmp_path):
    p1 = _make_img(tmp_path / "one.jpg", (255, 0, 0))
    p2 = _make_img(tmp_path / "two.jpg", (0, 255, 0))

    empty_html = tab_history.render_history_vlist([])
    assert "wpa-vlist" in empty_html and "Bài viết chưa có ảnh." in empty_html

    list_html = tab_history.render_history_vlist([p1, p2], selected_index=0)
    assert "wpa-vlist-item active" in list_html
    assert "one.jpg" in list_html and "two.jpg" in list_html
    assert tab_history.HISTORY_VLIST_TARGET_ID in list_html

    # Clicking row #2 updates active highlight and loads image #2 in Mini Editor
    vlist_out, acc_upd, out_paths, picker_upd, active_orig, active_ed, _tf, slider_val, crop_val, meta_html, st_html = (
        tab_history.on_history_vlist_click("1:1700000000", [p1, p2], None)
    )
    assert 'data-wpa-idx="1"' in vlist_out
    assert "wpa-vlist-item active" in vlist_out
    assert acc_upd["open"] is True
    assert out_paths == [p1, p2]
    assert picker_upd["value"] == "#2 - two.jpg"
    assert active_orig == p2
    assert active_ed == ""
    assert slider_val == (p2, p2)
    assert crop_val == p2
    assert "64×64" in meta_html
    assert "two.jpg" in st_html

    # Invalid/out-of-range payload is a safe no-op
    noop = tab_history.on_history_vlist_click("99:1700000000", [p1, p2], None)
    assert all(isinstance(x, dict) and x.get("__type__") == "update" for x in noop)


def test_remote_wp_image_load_replace_and_restore(tmp_path):
    local_img = _make_img(tmp_path / "orig.jpg")
    edited_img = _make_img(tmp_path / "edited.jpg")
    d = _FakeDetail(id=15, site_name="Shop A")
    remote_imgs = [{"id": 88, "url": "https://shopa.test/wp-content/uploads/orig.jpg", "alt": "Orig", "role": "featured"}]

    with (
        patch.object(tab_history.post_service, "get_post", return_value=d),
        patch.object(tab_history.media_studio, "download_wp_media", return_value=local_img),
    ):
        acc_upd, url_html, orig_p, _ed, wp_item, _tf, _sl, crop_p, _meta, _st, r_st = (
            tab_history.on_load_history_remote_image("#15 - Quạt (Shop A) [Đã đăng]", "#1 [Ảnh đại diện] orig.jpg", remote_imgs)
        )
    assert acc_upd["open"] is True
    assert orig_p == local_img and crop_p == local_img
    assert isinstance(wp_item, RemoteMediaItem) and wp_item.id == 88
    assert "Media #88" in url_html and "Đã nạp ảnh WP" in r_st

    with (
        patch.object(tab_history.post_service, "get_post", return_value=d),
        patch.object(
            tab_history.media_studio,
            "replace_wp_media_in_place",
            return_value={"success": True, "url": wp_item.url, "url_preserved": True},
        ) as mock_rep,
    ):
        rep_html = tab_history.on_replace_history_wp_image("#15 - Quạt", wp_item, edited_img)
    mock_rep.assert_called_once_with("Shop A", 88, edited_img, original_url=wp_item.url)
    assert "URL giữ nguyên 100%" in rep_html

    with (
        patch.object(tab_history.post_service, "get_post", return_value=d),
        patch.object(
            tab_history.media_studio,
            "restore_wp_media_backup",
            return_value={"success": True, "message": "Đã khôi phục #88"},
        ) as mock_res,
    ):
        res_html = tab_history.on_restore_history_wp_image("#15 - Quạt", wp_item)
    mock_res.assert_called_once_with("Shop A", 88)
    assert "Đã khôi phục ảnh gốc" in res_html


# ── 7. Bulk quick update handler ─────────────────────────────────────────────

def test_bulk_quick_update_handler():
    row = _FakeRow(id=1, product_name="A", title="A")
    with (
        patch.object(
            tab_history.sync_service,
            "bulk_update_posts",
            return_value=[{"post_id": 1, "success": True, "message": "OK"}],
            create=True,
        ) as mock_bulk,
        patch.object(tab_history.post_service, "list_posts", return_value=[row]),
        patch.object(tab_history, "_count_total", return_value=1),
    ):
        msg, df, _sel, count_html, _multi = tab_history.on_bulk_quick_update(
            ["#1 - A (Shop A) [Đã lưu]"], "publish", 10.0, True
        )
    mock_bulk.assert_called_once_with([1], new_status="publish", price_delta_pct=10.0, push_to_wp=True)
    assert "1/1" in msg
    assert len(df) == 1
    assert "Hiển thị 1 / 1 bài" in count_html
