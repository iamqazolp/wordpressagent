"""Unit tests cho Migration #4, 2-way Native WordPress Sync (Pull/Push/Conflict/Bulk) và Rich SQLite Posts Filter."""
from __future__ import annotations

import json
import re
from datetime import timedelta

import pytest
import requests
from sqlalchemy import create_engine, text

from core import wp_client
from core.timeutil import now_vn
from db import crud
from db.migrations import MIGRATIONS, column_names, get_schema_version, run_migrations
from db.models import PostHistory, Site, SiteTaxonomy
from services import posts as posts_svc
from services import sync
from services.errors import ServiceError

CFG = {
    "url": "https://shop.example.com",
    "client_key": "ck_test",
    "client_secret": "cs_test",
    "wp_user": "admin",
    "wp_app_password": "app_password",
}

EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


class FakeResp:
    def __init__(self, data, status: int = 200, headers: dict | None = None):
        self._data = data
        self.status_code = status
        self.headers = headers or {}
        self.text = str(data)

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}", response=self)


def _sample_product_detail(
    wp_id: int = 101,
    title: str = "Quạt hút công nghiệp 600mm",
    status: str = "publish",
    modified_gmt: str = "2026-10-05T09:00:00",
    content: str = "<p>Mô tả sản phẩm</p>",
    short_description: str = "<p>Ngắn</p>",
    regular_price: str = "2500000",
    sale_price: str = "2200000",
    slug: str = "quat-hut-600mm",
    sku: str = "QH-600",
    stock_status: str = "instock",
    categories: list[dict] | None = None,
    tags: list[dict] | None = None,
    images: list[dict] | None = None,
) -> dict:
    return {
        "id": wp_id,
        "title": title,
        "status": status,
        "url": f"https://shop.example.com/san-pham/{slug}/",
        "modified": modified_gmt,
        "modified_gmt": modified_gmt,
        "type": "product",
        "content": content,
        "short_description": short_description,
        "regular_price": regular_price,
        "sale_price": sale_price,
        "slug": slug,
        "sku": sku,
        "stock_status": stock_status,
        "builder_hint": wp_client.detect_page_builder(content),
        "categories": categories if categories is not None else [{"id": 12, "name": "Quạt công nghiệp"}],
        "tags": tags if tags is not None else [{"id": 31, "name": "quạt hút"}],
        "images": images
        if images is not None
        else [{"id": 501, "url": "https://shop.example.com/uploads/main.jpg", "alt": "Chính", "role": "featured"}],
    }


@pytest.fixture
def site_env(mem_db, monkeypatch):
    db = mem_db()
    site = Site(name="shop", url="https://shop.example.com")
    db.add(site)
    db.commit()
    site_id = site.id
    db.close()
    monkeypatch.setattr(crud, "get_site_config", lambda s, sid: CFG)
    return mem_db, site_id


# ── 1. Migration #4 idempotency ──────────────────────────────────────────────

def test_migration_4_adds_sync_columns_and_is_idempotent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'm4.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE sites (id INTEGER PRIMARY KEY, name VARCHAR(100))"))
        conn.execute(text("CREATE TABLE post_history (id INTEGER PRIMARY KEY, title VARCHAR(500))"))
        conn.execute(text("INSERT INTO post_history (id, title) VALUES (1, 'Bài cũ')"))

    v1 = run_migrations(engine)
    v2 = run_migrations(engine)
    assert v1 == v2 == max(m[0] for m in MIGRATIONS)
    assert v1 >= 4

    with engine.connect() as conn:
        cols = column_names(conn, "post_history")
        assert {
            "sync_state",
            "wp_modified_gmt",
            "slug",
            "sku",
            "stock_status",
            "remote_images_json",
            "builder_hint",
        } <= cols
        assert get_schema_version(conn) == v1
        row = conn.execute(
            text("SELECT title, sync_state, wp_modified_gmt, remote_images_json FROM post_history WHERE id=1")
        ).fetchone()
        assert row == ("Bài cũ", "local", "", "[]")


# ── 2. core.wp_client.detect_page_builder & list_items_full ──────────────────

def test_detect_page_builder_all_variants():
    assert wp_client.detect_page_builder("[ux_banner height='500px']Hi[/ux_banner]") == "Flatsome UX"
    assert wp_client.detect_page_builder("[vc_row][vc_column]Text[/vc_column][/vc_row]") == "WPBakery"
    assert wp_client.detect_page_builder("[et_pb_section][et_pb_row][/et_pb_row][/et_pb_section]") == "Divi"
    assert wp_client.detect_page_builder('<div data-elementor-type="wp-post">Hi</div>') == "Elementor"
    assert wp_client.detect_page_builder('<section class="elementor-section">Hi</section>') == "Elementor"
    assert wp_client.detect_page_builder("<p>HTML chuẩn WordPress</p>") == ""
    assert wp_client.detect_page_builder("") == ""
    assert wp_client.detect_page_builder(None) == ""


def test_list_items_full_woocommerce_and_wp_posts(monkeypatch):
    def fake_get_wc(url, **kw):
        assert url == "https://shop.example.com/wp-json/wc/v3/products"
        assert kw["params"]["consumer_key"] == "ck_test"
        return FakeResp(
            [
                {
                    "id": 101,
                    "name": "Quạt &amp; Bơm",
                    "status": "publish",
                    "permalink": "https://shop.example.com/p/101",
                    "date_modified": "2026-10-05T16:00:00",
                    "date_modified_gmt": "2026-10-05T09:00:00",
                    "description": "[ux_banner]Banner[/ux_banner]<img src='https://shop.example.com/in.jpg'>",
                    "short_description": "<p>Ngắn</p>",
                    "regular_price": "1500000",
                    "sale_price": "1200000",
                    "slug": "quat-bom",
                    "sku": "QB-01",
                    "stock_status": "instock",
                    "categories": [{"id": 10, "name": "Quạt &amp; Máy"}],
                    "tags": [{"id": 20, "name": "công nghiệp"}],
                    "images": [{"id": 501, "src": "https://shop.example.com/main.jpg", "alt": "Ảnh chính"}],
                }
            ],
            headers={"X-WP-Total": "1"},
        )

    monkeypatch.setattr(wp_client.requests, "get", fake_get_wc)
    items, total = wp_client.list_items_full(CFG, "product", page=1, per_page=25)
    assert total == 1 and len(items) == 1
    it = items[0]
    assert it["title"] == "Quạt & Bơm"
    assert it["slug"] == "quat-bom"
    assert it["sku"] == "QB-01"
    assert it["stock_status"] == "instock"
    assert it["builder_hint"] == "Flatsome UX"
    assert len(it["images"]) == 2
    assert it["images"][0]["role"] == "featured" and it["images"][1]["role"] == "inline"

    # WP blog posts with _embed=1
    seen_params = []

    def fake_get_post(url, **kw):
        seen_params.append(kw["params"])
        return FakeResp(
            [
                {
                    "id": 202,
                    "title": {"raw": "Hướng dẫn bảo trì"},
                    "content": {"raw": '<div class="elementor-section"><img src="https://shop.example.com/b.jpg"></div>'},
                    "excerpt": {"raw": "Tóm tắt"},
                    "status": "draft",
                    "slug": "huong-dan-bao-tri",
                    "link": "https://shop.example.com/huong-dan-bao-tri/",
                    "modified": "2026-10-06T08:00:00",
                    "modified_gmt": "2026-10-06T01:00:00",
                    "_embedded": {
                        "wp:featuredmedia": [{"id": 701, "source_url": "https://shop.example.com/f.jpg", "alt_text": "Bìa"}],
                        "wp:term": [
                            [{"id": 5, "name": "Tin tức", "taxonomy": "category"}],
                            [{"id": 9, "name": "bảo trì", "taxonomy": "post_tag"}],
                        ],
                    },
                }
            ],
            headers={"X-WP-Total": "1"},
        )

    monkeypatch.setattr(wp_client.requests, "get", fake_get_post)
    posts_list, post_total = wp_client.list_items_full(CFG, "post", page=1, per_page=25)
    assert post_total == 1 and seen_params[0]["_embed"] == 1
    p = posts_list[0]
    assert p["type"] == "post" and p["slug"] == "huong-dan-bao-tri" and p["builder_hint"] == "Elementor"
    assert p["categories"] == [{"id": 5, "name": "Tin tức"}]
    assert p["tags"] == [{"id": 9, "name": "bảo trì"}]
    assert [img["role"] for img in p["images"]] == ["featured", "inline"]


def test_get_item_detail_includes_slug_sku_stock_and_builder_hint(monkeypatch):
    monkeypatch.setattr(
        wp_client.requests,
        "get",
        lambda url, **kw: FakeResp(
            {
                "id": 105,
                "name": "Bơm nước",
                "status": "publish",
                "permalink": "https://shop.example.com/p/105",
                "date_modified_gmt": "2026-10-05T09:00:00",
                "description": "[vc_row]Nội dung[/vc_row]",
                "short_description": "",
                "regular_price": "900000",
                "sale_price": "",
                "slug": "bom-nuoc",
                "sku": "BN-900",
                "stock_status": "outofstock",
                "categories": [],
                "tags": [],
                "images": [],
            }
        ),
    )
    d = wp_client.get_item_detail(CFG, "product", 105)
    assert d["slug"] == "bom-nuoc"
    assert d["sku"] == "BN-900"
    assert d["stock_status"] == "outofstock"
    assert d["builder_hint"] == "WPBakery"


# ── 3. pull_from_wordpress (create, update, conflict preservation) ───────────

def test_pull_from_wordpress_create_update_and_conflict_preservation(site_env, monkeypatch):
    mem_db, site_id = site_env

    # Lần 1: kéo 2 sản phẩm mới
    batch_1 = [
        _sample_product_detail(wp_id=101, title="Quạt 101", modified_gmt="2026-10-05T09:00:00", sku="Q-101"),
        _sample_product_detail(
            wp_id=102,
            title="Quạt 102",
            status="draft",
            modified_gmt="2026-10-05T10:00:00",
            content="[ux_row]Layout[/ux_row]",
            sku="Q-102",
        ),
    ]
    monkeypatch.setattr(wp_client, "list_items_full", lambda cfg, scope, page=1, per_page=25, status="any": (batch_1, 2))
    rep1 = sync.pull_from_wordpress("shop", "Sản phẩm WooCommerce")
    assert rep1 == sync.PullSyncReport(site_name="shop", fetched=2, created=2, updated=0, conflicts=0, errors=[])

    # Kiểm tra DB + cache danh mục
    db = mem_db()
    rows = {r.wp_post_id: r for r in db.query(PostHistory).all()}
    assert rows["101"].sync_state == "synced" and rows["101"].sku == "Q-101" and rows["101"].status == "published"
    assert rows["102"].sync_state == "synced" and rows["102"].builder_hint == "Flatsome UX" and rows["102"].status == "draft"
    assert len(json.loads(rows["101"].remote_images_json)) == 1
    assert db.query(SiteTaxonomy).filter(SiteTaxonomy.site_id == site_id, SiteTaxonomy.wp_id == 12).first() is not None
    p101_id, p102_id = rows["101"].id, rows["102"].id
    db.close()

    # Sửa cục bộ bài 102 -> tự động đánh dấu local_edited
    edited = posts_svc.update_saved_post(
        p102_id, "Quạt 102 (đã sửa ở máy)", "ngắn", "3000000", "", "<p>Sửa ở máy</p>",
        slug="quat-102-local", sku="Q-102-LOCAL", stock_status="onbackorder",
    )
    assert edited.sync_state == "local_edited"
    assert edited.slug == "quat-102-local" and edited.sku == "Q-102-LOCAL" and edited.stock_status == "onbackorder"

    # Lần 2: WP giữ nguyên modified_gmt của 102, nhưng sửa 101 -> 101 cập nhật, 102 giữ local_edited!
    batch_2 = [
        _sample_product_detail(wp_id=101, title="Quạt 101 v2", modified_gmt="2026-10-05T11:00:00", sku="Q-101"),
        _sample_product_detail(wp_id=102, title="Quạt 102 gốc", modified_gmt="2026-10-05T10:00:00", sku="Q-102"),
    ]
    monkeypatch.setattr(wp_client, "list_items_full", lambda cfg, scope, page=1, per_page=25, status="any": (batch_2, 2))
    rep2 = sync.pull_from_wordpress("shop", "Sản phẩm WooCommerce")
    assert (rep2.fetched, rep2.created, rep2.updated, rep2.conflicts) == (2, 0, 1, 0)
    assert posts_svc.get_post(p101_id).title == "Quạt 101 v2"
    d102 = posts_svc.get_post(p102_id)
    assert d102.sync_state == "local_edited" and d102.title == "Quạt 102 (đã sửa ở máy)"

    # Lần 3: WP cũng sửa 102 (modified_gmt mới) -> 102 chuyển sang conflict, KHÔNG mất bản sửa ở máy!
    batch_3 = [
        _sample_product_detail(wp_id=102, title="Quạt 102 người khác sửa", modified_gmt="2026-10-05T15:00:00", sku="Q-102"),
    ]
    monkeypatch.setattr(wp_client, "list_items_full", lambda cfg, scope, page=1, per_page=25, status="any": (batch_3, 1))
    rep3 = sync.pull_from_wordpress("shop", "Sản phẩm WooCommerce")
    assert rep3.conflicts == 1 and rep3.updated == 0
    d102_conflict = posts_svc.get_post(p102_id)
    assert d102_conflict.sync_state == "conflict"
    assert d102_conflict.title == "Quạt 102 (đã sửa ở máy)"


# ── 4. push_to_wordpress (normal, conflict guard, force overwrite, new post) ─

def test_push_to_wordpress_normal_conflict_and_force(site_env, monkeypatch):
    mem_db, site_id = site_env
    db = mem_db()
    h = PostHistory(
        site_id=site_id,
        product_name="Máy bơm 3HP",
        title="Máy bơm 3HP mới",
        raw_html="<p>Nội dung mới</p>",
        short_description="<p>Ngắn</p>",
        post_type="product",
        status="published",
        wp_post_id="301",
        wp_post_url="https://shop.example.com/p/301",
        regular_price="4500000",
        sale_price="4200000",
        slug="may-bom-3hp",
        sku="MB-3HP",
        stock_status="instock",
        category_ids_json="[12, 15]",
        tags_json='["máy bơm"]',
        sync_state="local_edited",
        wp_modified_gmt="2026-10-05T09:00:00",
    )
    db.add(h)
    db.commit()
    pid = h.id
    db.close()

    sent = {}
    monkeypatch.setattr(
        wp_client,
        "get_item",
        lambda cfg, scope, wp_id: {
            "id": 301,
            "title": "Máy bơm 3HP",
            "status": "publish",
            "url": "https://shop.example.com/p/301",
            "modified_gmt": "2026-10-05T09:00:00",
            "type": "product",
        },
    )
    monkeypatch.setattr(wp_client, "ensure_tags", lambda cfg, scope, names: [44] if names == ["máy bơm"] else [])

    def fake_update(cfg, scope, wp_id, fields):
        sent["update"] = (scope, str(wp_id), fields)
        return {
            "id": 301,
            "title": fields["name"],
            "status": fields["status"],
            "url": "https://shop.example.com/san-pham/may-bom-3hp/",
            "modified_gmt": "2026-10-05T12:00:00",
            "type": "product",
        }

    def fake_tax(cfg, scope, wp_id, cat_ids, tag_ids):
        sent["tax"] = (scope, str(wp_id), cat_ids, tag_ids)
        return {"id": 301, "status": "publish", "modified_gmt": "2026-10-05T12:01:00", "url": "https://shop.example.com/san-pham/may-bom-3hp/"}

    monkeypatch.setattr(wp_client, "update_item", fake_update)
    monkeypatch.setattr(wp_client, "update_item_taxonomy", fake_tax)

    # Normal push (no conflict)
    res = sync.push_to_wordpress(pid, force=False)
    assert res.conflict is False and res.sync_state == "synced" and res.wp_post_id == "301"
    assert not EMOJI_RE.search(res.message)
    assert sent["update"][2]["slug"] == "may-bom-3hp"
    assert sent["update"][2]["sku"] == "MB-3HP"
    assert sent["update"][2]["stock_status"] == "instock"
    assert sent["update"][2]["status"] == "publish"
    assert sent["tax"] == ("product", "301", [12, 15], [44])

    d = posts_svc.get_post(pid)
    assert d.sync_state == "synced" and d.wp_modified_gmt == "2026-10-05T12:01:00"

    # Remote modified by someone else -> conflict guard blocks push!
    sent.clear()
    monkeypatch.setattr(
        wp_client,
        "get_item",
        lambda cfg, scope, wp_id: {
            "id": 301,
            "title": "Sửa từ wp-admin",
            "status": "publish",
            "url": "https://shop.example.com/p/301",
            "modified_gmt": "2026-10-05T18:00:00",
            "type": "product",
        },
    )
    res_conflict = sync.push_to_wordpress(pid, force=False)
    assert res_conflict.conflict is True and res_conflict.sync_state == "conflict"
    assert "Bài trên WordPress vừa được sửa" in res_conflict.message
    assert not EMOJI_RE.search(res_conflict.message)
    assert "update" not in sent
    assert posts_svc.get_post(pid).sync_state == "conflict"

    # Force overwrite bypasses conflict check and restores sync_state='synced'
    res_force = sync.push_to_wordpress(pid, force=True)
    assert res_force.conflict is False and res_force.sync_state == "synced"
    assert "update" in sent and "tax" in sent
    assert posts_svc.get_post(pid).sync_state == "synced"


def test_push_to_wordpress_new_local_post_publishes_and_marks_synced(site_env, monkeypatch):
    mem_db, site_id = site_env
    db = mem_db()
    h = PostHistory(
        site_id=site_id,
        product_name="Sản phẩm mới",
        title="Sản phẩm mới",
        raw_html="<p>New</p>",
        post_type="product",
        status="saved",
        sync_state="local",
    )
    db.add(h)
    db.commit()
    pid = h.id
    db.close()

    monkeypatch.setattr(
        wp_client,
        "publish_product",
        lambda **kw: {
            "post_id": 777,
            "post_url": "https://shop.example.com/p/777",
            "edit_url": "https://shop.example.com/wp-admin/post.php?post=777&action=edit",
            "status": kw["status"],
        },
    )

    res = sync.push_to_wordpress(pid)
    assert res.conflict is False and res.wp_post_id == "777" and res.sync_state == "synced"
    d = posts_svc.get_post(pid)
    assert d.wp_post_id == "777" and d.sync_state == "synced" and d.status == "draft"


# ── 5. pull_single_post ──────────────────────────────────────────────────────

def test_pull_single_post_overwrites_conflict_and_restores_synced(site_env, monkeypatch):
    mem_db, site_id = site_env
    db = mem_db()
    h = PostHistory(
        site_id=site_id,
        product_name="Bơm cũ",
        title="Bản sửa cục bộ bị xung đột",
        raw_html="<p>local</p>",
        post_type="product",
        status="draft",
        wp_post_id="401",
        sync_state="conflict",
        wp_modified_gmt="2026-10-01T00:00:00",
    )
    db.add(h)
    db.commit()
    pid = h.id
    db.close()

    monkeypatch.setattr(
        wp_client,
        "get_item_detail",
        lambda cfg, scope, wp_id: _sample_product_detail(
            wp_id=401,
            title="Bản chuẩn từ WordPress",
            status="publish",
            modified_gmt="2026-10-06T09:00:00",
            content="<p>remote</p>",
            regular_price="1800000",
            sku="B-401",
        ),
    )

    msg = sync.pull_single_post(pid)
    assert "#401" in msg and not EMOJI_RE.search(msg)
    d = posts_svc.get_post(pid)
    assert d.title == "Bản chuẩn từ WordPress"
    assert d.raw_html == "<p>remote</p>"
    assert d.regular_price == "1800000"
    assert d.sku == "B-401"
    assert d.status == "published"
    assert d.sync_state == "synced"
    assert d.wp_modified_gmt == "2026-10-06T09:00:00"

    with pytest.raises(ServiceError):
        sync.pull_single_post(99999)


# ── 6. bulk_update_posts ─────────────────────────────────────────────────────

def test_bulk_update_posts_status_price_and_optional_push(site_env, monkeypatch):
    mem_db, site_id = site_env
    db = mem_db()
    p1 = PostHistory(
        site_id=site_id, product_name="A", title="A", post_type="product", status="draft",
        regular_price="1000000", wp_post_id="501", sync_state="synced", wp_modified_gmt="2026-10-05T09:00:00",
    )
    p2 = PostHistory(
        site_id=site_id, product_name="B", title="B", post_type="product", status="published",
        regular_price="2000000", wp_post_id="", sync_state="local",
    )
    db.add_all([p1, p2])
    db.commit()
    ids = [p1.id, p2.id]
    db.close()

    # Local bulk update: +10% giá và đổi sang published
    res_local = sync.bulk_update_posts(ids + [9999], new_status="published", price_delta_pct=10.0, push_to_wp=False)
    assert len(res_local) == 3
    assert res_local[0]["success"] is True and res_local[1]["success"] is True and res_local[2]["success"] is False
    for r in res_local:
        assert not EMOJI_RE.search(r["message"])

    d1, d2 = posts_svc.get_post(ids[0]), posts_svc.get_post(ids[1])
    assert d1.regular_price == "1100000" and d1.status == "published" and d1.sync_state == "local_edited"
    assert d2.regular_price == "2200000" and d2.status == "published" and d2.sync_state == "local"

    # Bulk update với push_to_wp=True (-5% giá cho p1)
    pushed = []
    monkeypatch.setattr(
        sync,
        "push_to_wordpress",
        lambda post_id, force=False: pushed.append(post_id)
        or sync.PushSyncResult(post_id=post_id, wp_post_id="501", wp_post_url="u", sync_state="synced", message="Đã đẩy"),
    )
    res_push = sync.bulk_update_posts([ids[0]], price_delta_pct=-5.0, push_to_wp=True)
    assert res_push[0]["success"] is True and pushed == [ids[0]]
    assert posts_svc.get_post(ids[0]).regular_price == "1045000"


# ── 7. Rich instant SQLite Posts Filter (list_posts & count_total_posts) ─────

def test_rich_list_posts_filters_and_sorting(site_env):
    mem_db, site_id = site_env
    t0 = now_vn() - timedelta(days=5)
    db = mem_db()
    rows_in = [
        PostHistory(
            site_id=site_id,
            product_name="Quạt hút 600mm",
            title="Quạt hút công nghiệp 600mm",
            post_type="product",
            status="published",
            wp_post_id="601",
            slug="quat-hut-600mm",
            sku="QH-600",
            category_ids_json="[12]",
            remote_images_json=json.dumps([{"id": 1, "url": "https://shop.example.com/1.jpg", "alt": "", "role": "featured"}]),
            sync_state="synced",
            wp_modified_gmt="2026-10-05T12:00:00",
            created_at=t0 + timedelta(days=1),
        ),
        PostHistory(
            site_id=site_id,
            product_name="Bơm chìm 2HP",
            title="An toàn máy bơm chìm 2HP",
            post_type="product",
            status="draft",
            wp_post_id="602",
            slug="bom-chim-2hp",
            sku="BC-200",
            category_ids_json="[]",
            image_paths_json="[]",
            remote_images_json="[]",
            sync_state="local_edited",
            wp_modified_gmt="2026-10-06T12:00:00",
            created_at=t0 + timedelta(days=2),
        ),
        PostHistory(
            site_id=site_id,
            product_name="Bài hướng dẫn",
            title="Zebra bài viết blog",
            post_type="post",
            status="saved",
            wp_post_id="",
            slug="bai-huong-dan",
            sku="",
            category_ids_json="[5]",
            image_paths_json='["/local/a.jpg"]',
            sync_state="local",
            wp_modified_gmt="",
            created_at=t0 + timedelta(days=3),
        ),
        PostHistory(
            site_id=site_id,
            product_name="Xung đột",
            title="Quạt ly tâm xung đột",
            post_type="product",
            status="published",
            wp_post_id="604",
            slug="quat-ly-tam",
            sku="QLT-04",
            category_ids_json="[12, 15]",
            image_paths_json="[]",
            remote_images_json="[]",
            sync_state="conflict",
            wp_modified_gmt="2026-10-07T12:00:00",
            created_at=t0 + timedelta(days=4),
        ),
    ]
    db.add_all(rows_in)
    db.commit()
    ids = [r.id for r in rows_in]
    db.close()

    assert posts_svc.count_total_posts() == 4
    assert posts_svc.count_total_posts("shop") == 4
    assert posts_svc.count_total_posts("ghost") == 0

    # Search by SKU, wp_post_id, slug, title (Vietnamese + accent-insensitive)
    assert [r.id for r in posts_svc.list_posts(search="BC-200")] == [ids[1]]
    assert [r.id for r in posts_svc.list_posts(search="601")] == [ids[0]]
    assert [r.id for r in posts_svc.list_posts(search="quat-ly-tam")] == [ids[3]]
    assert sorted(r.id for r in posts_svc.list_posts(search="quat")) == sorted([ids[0], ids[3]])

    # Filter by sync_states
    assert [r.id for r in posts_svc.list_posts(sync_states=["conflict"])] == [ids[3]]
    assert [r.id for r in posts_svc.list_posts(sync_states=["local"])] == [ids[2]]
    assert sorted(r.id for r in posts_svc.list_posts(sync_states=["synced", "local_edited"])) == sorted([ids[0], ids[1]])

    # Filter by category_id
    assert sorted(r.id for r in posts_svc.list_posts(category_id=12)) == sorted([ids[0], ids[3]])
    assert [r.id for r in posts_svc.list_posts(category_id=5)] == [ids[2]]

    # Filter by post_type
    assert [r.id for r in posts_svc.list_posts(post_type="Bài viết Blog")] == [ids[2]]
    assert len(posts_svc.list_posts(post_type="Sản phẩm WooCommerce")) == 3

    # Filter missing_images (p0 has remote image -> NOT missing; p2 has local image -> NOT missing; p1 & p3 -> missing)
    assert sorted(r.id for r in posts_svc.list_posts(missing_images=True)) == sorted([ids[1], ids[3]])

    # Filter missing_category
    assert [r.id for r in posts_svc.list_posts(missing_category=True)] == [ids[1]]

    # Sorting
    assert [r.id for r in posts_svc.list_posts(sort_by="newest")] == [ids[3], ids[2], ids[1], ids[0]]
    assert [r.id for r in posts_svc.list_posts(sort_by="oldest")] == [ids[0], ids[1], ids[2], ids[3]]
    assert [r.id for r in posts_svc.list_posts(sort_by="wp_modified")] == [ids[3], ids[1], ids[0], ids[2]]
    assert [r.id for r in posts_svc.list_posts(sort_by="title_asc")] == [ids[1], ids[0], ids[3], ids[2]]

    # Verify PostRow exposes all new fields
    r0 = next(r for r in posts_svc.list_posts() if r.id == ids[0])
    assert r0.sync_state == "synced" and r0.wp_post_id == "601" and r0.sku == "QH-600" and r0.slug == "quat-hut-600mm"
    assert r0.image_count == 1 and len(r0.remote_images) == 1
