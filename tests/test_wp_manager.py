"""Unit tests cho WordPress Manager backend (core/wp_client detail/image helpers + services/sync remote CRUD)."""
from __future__ import annotations

import re

import pytest
import requests

from core import wp_client
from core.timeutil import now_vn
from db import crud
from db.models import PostHistory, Site
from services import sync
from services.errors import ServiceError

CFG = {
    "url": "https://shop.example.com/",
    "client_key": "ck_test",
    "client_secret": "cs_test",
    "wp_user": "admin",
    "wp_app_password": "app_password",
}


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


@pytest.fixture
def env(mem_db, monkeypatch):
    s = mem_db()
    site = Site(name="shop", url="https://shop.example.com")
    s.add(site)
    s.commit()

    linked_product = PostHistory(
        site_id=site.id,
        product_name="Quạt hút 600mm",
        title="Quạt hút cũ",
        raw_html="<p>old</p>",
        post_type="product",
        status="draft",
        wp_post_id="101",
        wp_post_url="https://shop.example.com/p/101-old",
        created_at=now_vn(),
    )
    linked_post = PostHistory(
        site_id=site.id,
        product_name="Tin bảo trì",
        title="Tin bảo trì cũ",
        raw_html="<p>blog</p>",
        post_type="post",
        status="published",
        wp_post_id="202",
        wp_post_url="https://shop.example.com/tin-bao-tri",
        created_at=now_vn(),
    )
    s.add_all([linked_product, linked_post])
    s.commit()
    ids = {"site_id": site.id, "product_local": linked_product.id, "post_local": linked_post.id}
    s.close()

    monkeypatch.setattr(crud, "get_site_config", lambda db, sid: CFG)
    return mem_db, ids


# ── core.wp_client.extract_inline_image_urls ─────────────────────────────────

def test_extract_inline_image_urls_parses_dedupes_and_skips_data_uris():
    html = """
    <p>Intro</p>
    <img class="aligncenter" src="https://shop.example.com/wp-content/uploads/a.jpg" alt="A" />
    <IMG SRC='https://shop.example.com/wp-content/uploads/b.webp?v=1&amp;w=800'>
    <img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==" />
    <img src="DATA:image/svg+xml;utf8,<svg></svg>">
    <img src="   " />
    <img alt="no src" />
    <img src="https://shop.example.com/wp-content/uploads/a.jpg" />
    <figure><img
        loading="lazy"
        src=" https://shop.example.com/wp-content/uploads/c.png "
    ></figure>
    """
    urls = wp_client.extract_inline_image_urls(html)
    assert urls == [
        "https://shop.example.com/wp-content/uploads/a.jpg",
        "https://shop.example.com/wp-content/uploads/b.webp?v=1&w=800",
        "https://shop.example.com/wp-content/uploads/c.png",
    ]
    assert wp_client.extract_inline_image_urls("") == []
    assert wp_client.extract_inline_image_urls(None) == []


# ── core.wp_client.get_item_detail ───────────────────────────────────────────

def test_get_item_detail_woocommerce_product_images_and_fields(monkeypatch):
    seen = {}

    def fake_get(url, **kw):
        seen["url"] = url
        seen["params"] = kw.get("params")
        return FakeResp({
            "id": 101,
            "name": "Quạt hút &amp; Thông gió 600mm",
            "status": "publish",
            "permalink": "https://shop.example.com/san-pham/quat-hut-600mm/",
            "date_modified": "2026-10-04T16:30:00",
            "date_modified_gmt": "2026-10-04T09:30:00",
            "description": (
                '<p>Mô tả</p>'
                '<img src="https://shop.example.com/uploads/main.jpg">'
                '<img src="https://shop.example.com/uploads/inline-1.jpg">'
                '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">'
            ),
            "short_description": '<p>Ngắn</p><img src="https://shop.example.com/uploads/inline-short.webp">',
            "regular_price": "2500000",
            "sale_price": "2190000",
            "categories": [{"id": 12, "name": "Quạt &amp; Máy"}, {"id": 15, "name": "Công nghiệp"}],
            "tags": [{"id": 31, "name": "quạt hút"}, {"id": 32, "name": "thông gió"}],
            "images": [
                {"id": 501, "src": "https://shop.example.com/uploads/main.jpg", "alt": "Ảnh chính &amp; 1"},
                {"id": 502, "src": "https://shop.example.com/uploads/gallery-1.jpg", "alt": "Góc nghiêng"},
            ],
        })

    monkeypatch.setattr(wp_client.requests, "get", fake_get)
    detail = wp_client.get_item_detail(CFG, "product", 101)

    assert seen["url"] == "https://shop.example.com/wp-json/wc/v3/products/101"
    assert seen["params"]["consumer_key"] == "ck_test"
    assert detail["id"] == 101
    assert detail["title"] == "Quạt hút & Thông gió 600mm"
    assert detail["type"] == "product"
    assert detail["status"] == "publish"
    assert detail["regular_price"] == "2500000"
    assert detail["sale_price"] == "2190000"
    assert detail["categories"] == [{"id": 12, "name": "Quạt & Máy"}, {"id": 15, "name": "Công nghiệp"}]
    assert detail["tags"] == [{"id": 31, "name": "quạt hút"}, {"id": 32, "name": "thông gió"}]
    assert detail["images"] == [
        {"id": 501, "url": "https://shop.example.com/uploads/main.jpg", "alt": "Ảnh chính & 1", "role": "featured"},
        {"id": 502, "url": "https://shop.example.com/uploads/gallery-1.jpg", "alt": "Góc nghiêng", "role": "gallery"},
        {"id": None, "url": "https://shop.example.com/uploads/inline-1.jpg", "alt": "", "role": "inline"},
        {"id": None, "url": "https://shop.example.com/uploads/inline-short.webp", "alt": "", "role": "inline"},
    ]


def test_get_item_detail_wp_post_edit_context_and_embedded(monkeypatch):
    calls = []

    def fake_get(url, **kw):
        calls.append((url, kw.get("params")))
        return FakeResp({
            "id": 202,
            "title": {"raw": "Hướng dẫn & bảo trì", "rendered": "Hướng dẫn &amp; bảo trì"},
            "content": {
                "raw": '<p>Raw</p><img src="https://shop.example.com/uploads/feat.jpg"><img src="https://shop.example.com/uploads/body.jpg">',
                "rendered": "<p>Rendered</p>",
            },
            "excerpt": {"raw": "Tóm tắt raw", "rendered": "<p>Tóm tắt rendered</p>"},
            "status": "publish",
            "link": "https://shop.example.com/huong-dan-bao-tri/",
            "modified": "2026-10-05T08:00:00",
            "modified_gmt": "2026-10-05T01:00:00",
            "_embedded": {
                "wp:featuredmedia": [
                    {"id": 701, "source_url": "https://shop.example.com/uploads/feat.jpg", "alt_text": "Ảnh bìa"}
                ],
                "wp:term": [
                    [{"id": 5, "name": "Kỹ thuật &amp; Mẹo", "taxonomy": "category"}],
                    [{"id": 8, "name": "bảo trì", "taxonomy": "post_tag"}],
                ],
            },
        })

    monkeypatch.setattr(wp_client.requests, "get", fake_get)
    detail = wp_client.get_item_detail(CFG, "post", 202)

    assert len(calls) == 1
    assert calls[0][0] == "https://shop.example.com/wp-json/wp/v2/posts/202"
    assert calls[0][1] == {"_embed": 1, "context": "edit"}
    assert detail["type"] == "post"
    assert detail["title"] == "Hướng dẫn & bảo trì"
    assert detail["content"].startswith("<p>Raw</p>")
    assert detail["short_description"] == "Tóm tắt raw"
    assert detail["categories"] == [{"id": 5, "name": "Kỹ thuật & Mẹo"}]
    assert detail["tags"] == [{"id": 8, "name": "bảo trì"}]
    assert detail["images"] == [
        {"id": 701, "url": "https://shop.example.com/uploads/feat.jpg", "alt": "Ảnh bìa", "role": "featured"},
        {"id": None, "url": "https://shop.example.com/uploads/body.jpg", "alt": "", "role": "inline"},
    ]


def test_get_item_detail_wp_post_falls_back_when_edit_context_forbidden(monkeypatch):
    calls = []

    def fake_get(url, **kw):
        params = kw.get("params") or {}
        calls.append(params)
        if params.get("context") == "edit":
            return FakeResp({"code": "rest_forbidden_context"}, status=403)
        return FakeResp({
            "id": 203,
            "title": {"rendered": "Bài đọc công khai"},
            "content": {"rendered": '<p>Public</p><img src="https://shop.example.com/uploads/p1.png">'},
            "excerpt": {"rendered": "<p>Mô tả</p>"},
            "status": "publish",
            "link": "https://shop.example.com/bai-doc/",
            "_embedded": {},
        })

    monkeypatch.setattr(wp_client.requests, "get", fake_get)
    detail = wp_client.get_item_detail(CFG, "post", 203)

    assert calls == [{"_embed": 1, "context": "edit"}, {"_embed": 1}]
    assert detail["title"] == "Bài đọc công khai"
    assert detail["short_description"] == "<p>Mô tả</p>"
    assert detail["images"] == [{"id": None, "url": "https://shop.example.com/uploads/p1.png", "alt": "", "role": "inline"}]


def test_get_item_detail_404_returns_none_and_500_raises(monkeypatch):
    monkeypatch.setattr(wp_client.requests, "get", lambda *a, **kw: FakeResp({}, status=404))
    assert wp_client.get_item_detail(CFG, "product", 999) is None
    assert wp_client.get_item_detail(CFG, "post", 999) is None

    monkeypatch.setattr(wp_client.requests, "get", lambda *a, **kw: FakeResp({"message": "err"}, status=500))
    with pytest.raises(requests.exceptions.HTTPError):
        wp_client.get_item_detail(CFG, "product", 999)


# ── services.sync.get_remote_detail ──────────────────────────────────────────

def test_get_remote_detail_returns_dataclass_with_local_link_and_images(env, monkeypatch):
    _, ids = env
    monkeypatch.setattr(
        wp_client,
        "get_item_detail",
        lambda cfg, scope, wp_id: {
            "id": 101,
            "title": "Quạt hút 600mm",
            "status": "publish",
            "url": "https://shop.example.com/san-pham/quat-hut-600mm/",
            "modified": "2026-10-04T16:30:00",
            "modified_gmt": "2026-10-04T09:30:00",
            "type": "product",
            "content": "<p>Chi tiết</p>",
            "short_description": "<p>Ngắn</p>",
            "regular_price": "2500000",
            "sale_price": "2200000",
            "categories": [{"id": 12, "name": "Quạt công nghiệp"}],
            "tags": [{"id": 31, "name": "quạt hút"}],
            "images": [
                {"id": 501, "url": "https://shop.example.com/uploads/main.jpg", "alt": "Chính", "role": "featured"},
                {"id": None, "url": "https://shop.example.com/uploads/in.jpg", "alt": "", "role": "inline"},
            ],
        },
    )

    detail = sync.get_remote_detail("shop", "Sản phẩm WooCommerce", 101)
    assert isinstance(detail, sync.RemoteItemDetail)
    assert detail.id == 101
    assert detail.edit_url == "https://shop.example.com/wp-admin/post.php?post=101&action=edit"
    assert detail.modified == "04/10/2026 16:30"
    assert detail.categories == ["Quạt công nghiệp"]
    assert detail.tags == ["quạt hút"]
    assert detail.local_post_id == ids["product_local"]
    assert detail.images == [
        sync.RemoteImageRef(id=501, url="https://shop.example.com/uploads/main.jpg", alt="Chính", role="featured"),
        sync.RemoteImageRef(id=None, url="https://shop.example.com/uploads/in.jpg", alt="", role="inline"),
    ]


def test_get_remote_detail_404_raises_service_error(env, monkeypatch):
    monkeypatch.setattr(wp_client, "get_item_detail", lambda cfg, scope, wp_id: None)
    with pytest.raises(ServiceError, match="Không tìm thấy"):
        sync.get_remote_detail("shop", "product", 999)


# ── services.sync.update_remote_item ─────────────────────────────────────────

def test_update_remote_item_product_payload_taxonomy_and_local_sync(env, monkeypatch):
    mem_db, ids = env
    sent = {}

    monkeypatch.setattr(
        wp_client,
        "fetch_categories",
        lambda cfg, scope: [
            {"id": 10, "name": "Thiết bị", "parent": 0},
            {"id": 12, "name": "Quạt công nghiệp", "parent": 10},
        ],
    )
    monkeypatch.setattr(
        wp_client,
        "ensure_tags",
        lambda cfg, scope, names: [31, 32] if names == ["quạt hút", "chính hãng"] else [],
    )

    def fake_update(cfg, scope, wp_id, fields):
        sent["scope"] = scope
        sent["wp_id"] = wp_id
        sent["fields"] = fields
        return {
            "id": 101,
            "title": fields["name"],
            "status": fields["status"],
            "url": "https://shop.example.com/san-pham/quat-hut-moi/",
            "modified": "2026-10-05T10:00:00",
            "modified_gmt": "2026-10-05T03:00:00",
            "type": "product",
        }

    monkeypatch.setattr(wp_client, "update_item", fake_update)
    monkeypatch.setattr(
        wp_client,
        "get_item_detail",
        lambda cfg, scope, wp_id: {
            "id": 101,
            "title": "Quạt hút 600mm Bản Mới",
            "status": "publish",
            "url": "https://shop.example.com/san-pham/quat-hut-moi/",
            "modified": "2026-10-05T10:00:00",
            "modified_gmt": "2026-10-05T03:00:00",
            "type": "product",
            "content": "<p>Nội dung mới</p>",
            "short_description": "<p>Ngắn mới</p>",
            "regular_price": "2600000",
            "sale_price": "2300000",
            "categories": [{"id": 12, "name": "Quạt công nghiệp"}],
            "tags": [{"id": 31, "name": "quạt hút"}, {"id": 32, "name": "chính hãng"}],
            "images": [],
        },
    )

    refreshed = sync.update_remote_item(
        "shop",
        "product",
        101,
        title="Quạt hút 600mm Bản Mới",
        status="publish",
        content="<p>Nội dung mới</p>",
        short_description="<p>Ngắn mới</p>",
        regular_price="2.600.000 đ",
        sale_price="2.300.000",
        category_names=["Quạt công nghiệp"],
        tag_names=["quạt hút", "chính hãng"],
    )

    assert sent["scope"] == "product"
    assert sent["fields"] == {
        "name": "Quạt hút 600mm Bản Mới",
        "status": "publish",
        "description": "<p>Nội dung mới</p>",
        "short_description": "<p>Ngắn mới</p>",
        "regular_price": "2600000",
        "sale_price": "2300000",
        "categories": [{"id": 12}],
        "tags": [{"id": 31}, {"id": 32}],
    }
    assert refreshed.title == "Quạt hút 600mm Bản Mới"
    assert refreshed.regular_price == "2600000"
    assert refreshed.local_post_id == ids["product_local"]

    db = mem_db()
    h = db.get(PostHistory, ids["product_local"])
    assert h.title == "Quạt hút 600mm Bản Mới"
    assert h.status == "published"
    assert h.wp_post_url == "https://shop.example.com/san-pham/quat-hut-moi/"
    db.close()


def test_update_remote_item_post_payload_and_optional_taxonomy(env, monkeypatch):
    mem_db, ids = env
    sent = {}

    monkeypatch.setattr(wp_client, "fetch_categories", lambda cfg, scope: [{"id": 5, "name": "Tin tức", "parent": 0}])
    monkeypatch.setattr(wp_client, "ensure_tags", lambda cfg, scope, names: [8])

    def fake_update(cfg, scope, wp_id, fields):
        sent["scope"] = scope
        sent["fields"] = fields
        return {"id": 202, "title": fields["title"], "status": fields["status"], "url": "https://shop.example.com/b/202", "type": "post"}

    monkeypatch.setattr(wp_client, "update_item", fake_update)
    monkeypatch.setattr(
        wp_client,
        "get_item_detail",
        lambda cfg, scope, wp_id: {
            "id": 202,
            "title": "Tin bảo trì mới",
            "status": "draft",
            "url": "https://shop.example.com/b/202",
            "modified": "",
            "modified_gmt": "",
            "type": "post",
            "content": "<p>Updated</p>",
            "short_description": "Excerpt",
            "regular_price": "",
            "sale_price": "",
            "categories": [{"id": 5, "name": "Tin tức"}],
            "tags": [{"id": 8, "name": "seo"}],
            "images": [],
        },
    )

    detail = sync.update_remote_item(
        "shop",
        "post",
        202,
        title="Tin bảo trì mới",
        status="draft",
        content="<p>Updated</p>",
        short_description="Excerpt",
        category_names=["Tin tức"],
        tag_names=["seo"],
    )
    assert sent["scope"] == "post"
    assert sent["fields"] == {
        "title": "Tin bảo trì mới",
        "status": "draft",
        "content": "<p>Updated</p>",
        "excerpt": "Excerpt",
        "categories": [5],
        "tags": [8],
    }
    assert detail.status == "draft"

    # Không truyền category_names / tag_names thì không gửi 2 khóa đó
    sync.update_remote_item("shop", "post", 202, title="Tin bảo trì mới", status="draft", content="<p>Updated</p>")
    assert "categories" not in sent["fields"] and "tags" not in sent["fields"]

    db = mem_db()
    h = db.get(PostHistory, ids["post_local"])
    assert h.title == "Tin bảo trì mới" and h.status == "draft"
    db.close()

    with pytest.raises(ServiceError, match="Tiêu đề"):
        sync.update_remote_item("shop", "post", 202, title="   ", status="draft", content="<p>x</p>")


# ── services.sync.trash_remote_item ──────────────────────────────────────────

def test_trash_remote_item_requires_confirm_trashes_and_syncs_local(env, monkeypatch):
    mem_db, ids = env
    trashed = []
    monkeypatch.setattr(
        wp_client,
        "trash_item",
        lambda cfg, scope, wp_id: trashed.append((scope, str(wp_id))) or {"id": int(wp_id), "status": "trash"},
    )

    with pytest.raises(ServiceError, match="xác nhận"):
        sync.trash_remote_item("shop", "product", 101, confirm=False)
    assert trashed == []

    msg = sync.trash_remote_item("shop", "product", 101, confirm=True)
    assert trashed == [("product", "101")]
    assert "thùng rác" in msg and "#101" in msg
    # Không có emoji
    assert not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", msg)

    db = mem_db()
    assert db.get(PostHistory, ids["product_local"]).status == "trashed"
    db.close()

    # Bài không có trong PostHistory cục bộ vẫn xóa thùng rác bình thường
    msg2 = sync.trash_remote_item("shop", "post", 999, confirm=True)
    assert trashed[-1] == ("post", "999")
    assert "#999" in msg2
