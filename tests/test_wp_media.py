from __future__ import annotations

import pytest
import requests

from core import wp_media


SITE_CFG = {
    "url": "https://shop.example.com",
    "wp_user": "admin",
    "wp_app_password": "app-password-123",
    "client_key": "ck_1",
    "client_secret": "cs_1",
}


class FakeResp:
    def __init__(self, status_code=200, json_data=None, headers=None, content=b"", text=""):
        self.status_code = status_code
        self._json = json_data
        self.headers = headers or {}
        self.content = content
        self.text = text

    def json(self):
        if isinstance(self._json, Exception):
            raise self._json
        return self._json

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self.content), chunk_size):
            yield self.content[i : i + chunk_size]

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}", response=self)


def test_list_media_parses_items_and_total(monkeypatch):
    seen = {}

    def fake_get(url, auth=None, params=None, timeout=None):
        seen["url"] = url
        seen["params"] = params
        seen["auth"] = auth
        return FakeResp(
            200,
            json_data=[
                {
                    "id": 101,
                    "title": {"rendered": "May bom &amp; Loc"},
                    "source_url": "https://shop.example.com/wp-content/uploads/2026/01/may-bom.jpg",
                    "mime_type": "image/jpeg",
                    "date": "2026-01-15T10:00:00",
                    "media_details": {"width": 1200, "height": 900, "filesize": 123456},
                }
            ],
            headers={"X-WP-Total": "42"},
        )

    monkeypatch.setattr(wp_media.requests, "get", fake_get)
    items, total = wp_media.list_media(SITE_CFG, search="may bom", page=2, per_page=10)
    assert total == 42
    assert len(items) == 1
    assert items[0]["id"] == 101
    assert items[0]["title"] == "May bom & Loc"
    assert items[0]["filename"] == "may-bom.jpg"
    assert items[0]["width"] == 1200 and items[0]["height"] == 900
    assert items[0]["file_size"] == 123456
    assert seen["url"] == "https://shop.example.com/wp-json/wp/v2/media"
    assert seen["params"]["media_type"] == "image"
    assert seen["params"]["search"] == "may bom"
    assert seen["params"]["page"] == 2
    assert seen["params"]["per_page"] == 10


def test_list_media_out_of_range_page_returns_empty(monkeypatch):
    monkeypatch.setattr(wp_media.requests, "get", lambda *a, **k: FakeResp(400))
    items, total = wp_media.list_media(SITE_CFG, page=99)
    assert items == []
    assert total == 0


def test_find_media_by_url_handles_exact_scaled_and_thumbnail(monkeypatch):
    wp_items = [
        {
            "id": 55,
            "title": {"rendered": "May bom"},
            "source_url": "https://shop.example.com/wp-content/uploads/2026/02/may-bom-nuoc-scaled.jpg",
            "mime_type": "image/jpeg",
            "date": "2026-02-01T08:00:00",
            "media_details": {
                "width": 2560,
                "height": 1920,
                "filesize": 500000,
                "sizes": {
                    "medium": {
                        "source_url": "https://shop.example.com/wp-content/uploads/2026/02/may-bom-nuoc-300x225.jpg"
                    }
                },
            },
        }
    ]
    seen_searches = []

    def fake_get(url, params=None, **kw):
        seen_searches.append(params.get("search"))
        return FakeResp(200, json_data=wp_items)

    monkeypatch.setattr(wp_media.requests, "get", fake_get)

    # Exact URL
    m1 = wp_media.find_media_by_url(
        SITE_CFG,
        "https://shop.example.com/wp-content/uploads/2026/02/may-bom-nuoc-scaled.jpg",
    )
    assert m1 is not None and m1["id"] == 55

    # Thumbnail URL (-300x225)
    m2 = wp_media.find_media_by_url(
        SITE_CFG,
        "https://shop.example.com/wp-content/uploads/2026/02/may-bom-nuoc-300x225.jpg",
    )
    assert m2 is not None and m2["id"] == 55
    assert "may-bom-nuoc" in seen_searches

    # Unscaled base filename URL
    m3 = wp_media.find_media_by_url(
        SITE_CFG,
        "https://shop.example.com/wp-content/uploads/2026/02/may-bom-nuoc.jpg",
    )
    assert m3 is not None and m3["id"] == 55


def test_find_media_by_url_not_found(monkeypatch):
    monkeypatch.setattr(wp_media.requests, "get", lambda *a, **k: FakeResp(200, json_data=[]))
    assert wp_media.find_media_by_url(SITE_CFG, "https://shop.example.com/wp-content/uploads/missing.jpg") is None
    assert wp_media.find_media_by_url(SITE_CFG, "") is None


def test_download_media_keeps_filename_and_enforces_size_cap(tmp_path, monkeypatch):
    payload = b"\xff\xd8\xff\xe0" + b"A" * 512
    monkeypatch.setattr(
        wp_media.requests,
        "get",
        lambda *a, **k: FakeResp(200, content=payload, headers={"Content-Length": str(len(payload))}),
    )
    out = wp_media.download_media(
        SITE_CFG,
        "https://shop.example.com/wp-content/uploads/2026/02/san-pham.jpg",
        tmp_path,
    )
    assert out == tmp_path / "san-pham.jpg"
    assert out.read_bytes() == payload

    # Exceeds cap
    with pytest.raises(ValueError, match="quá lớn"):
        wp_media.download_media(
            SITE_CFG,
            "https://shop.example.com/wp-content/uploads/2026/02/big.jpg",
            tmp_path,
            max_bytes=100,
        )
    assert not (tmp_path / "big.jpg").exists()

    # Invalid URL
    with pytest.raises(ValueError):
        wp_media.download_media(SITE_CFG, "ftp://bad/file.jpg", tmp_path)


def test_check_replace_plugin_health(monkeypatch):
    monkeypatch.setattr(
        wp_media.requests,
        "get",
        lambda *a, **k: FakeResp(200, json_data={"ok": True, "version": "1.0.0"}),
    )
    res_ok = wp_media.check_replace_plugin_health(SITE_CFG)
    assert res_ok == {"installed": True, "version": "1.0.0", "message": "Sẵn sàng"}

    monkeypatch.setattr(wp_media.requests, "get", lambda *a, **k: FakeResp(404))
    res_404 = wp_media.check_replace_plugin_health(SITE_CFG)
    assert res_404 == {
        "installed": False,
        "version": None,
        "message": "Chưa cài plugin WPA Media Replace",
    }

    monkeypatch.setattr(wp_media.requests, "get", lambda *a, **k: FakeResp(401, json_data={"message": "Unauthorized"}))
    res_401 = wp_media.check_replace_plugin_health(SITE_CFG)
    assert res_401["installed"] is False and res_401["version"] is None

    def boom(*a, **k):
        raise requests.exceptions.ConnectionError("refused")

    monkeypatch.setattr(wp_media.requests, "get", boom)
    res_err = wp_media.check_replace_plugin_health(SITE_CFG)
    assert res_err["installed"] is False and "ConnectionError" in res_err["message"]


def test_replace_media_in_place_success_and_errors(tmp_path, monkeypatch):
    img = tmp_path / "photo.webp"
    img.write_bytes(b"RIFF....WEBP")
    captured = {}

    def fake_post(url, auth=None, files=None, timeout=None):
        captured["url"] = url
        captured["auth"] = auth
        captured["file_meta"] = (files["file"][0], files["file"][2])
        return FakeResp(
            200,
            json_data={
                "ok": True,
                "id": 77,
                "url": "https://shop.example.com/wp-content/uploads/2026/02/photo.webp",
                "backup_available": True,
            },
        )

    monkeypatch.setattr(wp_media.requests, "post", fake_post)
    res = wp_media.replace_media_in_place(SITE_CFG, 77, img)
    assert res["ok"] is True
    assert captured["url"] == "https://shop.example.com/wp-json/wpa-media/v1/replace/77"
    assert captured["file_meta"] == ("photo.webp", "image/webp")

    # Plugin not installed (404 rest_no_route)
    monkeypatch.setattr(
        wp_media.requests,
        "post",
        lambda *a, **k: FakeResp(404, json_data={"code": "rest_no_route"}),
    )
    with pytest.raises(RuntimeError, match="Chưa cài plugin"):
        wp_media.replace_media_in_place(SITE_CFG, 77, img)

    # Plugin IS installed, but attachment missing (404 wpa_not_found) -> must NOT claim missing plugin
    monkeypatch.setattr(
        wp_media.requests,
        "post",
        lambda *a, **k: FakeResp(404, json_data={"code": "wpa_not_found", "message": "Không tìm thấy ảnh"}),
    )
    with pytest.raises(RuntimeError, match="Không tìm thấy ảnh"):
        wp_media.replace_media_in_place(SITE_CFG, 77, img)

    # Missing local file
    with pytest.raises(FileNotFoundError):
        wp_media.replace_media_in_place(SITE_CFG, 77, tmp_path / "nope.jpg")


def test_urls_match_normalization():
    assert wp_media.urls_match(
        "https://shop.example.com/wp-content/uploads/2026/02/product.jpg?ver=999",
        "http://SHOP.EXAMPLE.COM/wp-content/uploads/2026/02/product.jpg",
    )
    assert wp_media.urls_match(
        "https://shop.example.com/wp-content/uploads/2026/02/m%C3%A1y-b%C6%A1m.jpg",
        "https://shop.example.com/wp-content/uploads/2026/02/máy-bơm.jpg",
    )
    assert not wp_media.urls_match(
        "https://shop.example.com/wp-content/uploads/2026/02/product.jpg",
        "https://shop.example.com/wp-content/uploads/2026/02/product-1.jpg",
    )
    assert not wp_media.urls_match(
        "https://shop.example.com/wp-content/uploads/2026/02/product.jpg",
        "https://other.example.com/wp-content/uploads/2026/02/product.jpg",
    )
    assert not wp_media.urls_match("", "https://shop.example.com/a.jpg")


def test_restore_media_backup(monkeypatch):
    seen = {}

    def fake_post(url, auth=None, timeout=None):
        seen["url"] = url
        return FakeResp(200, json_data={"ok": True, "id": 77, "url": "https://shop.example.com/a.jpg"})

    monkeypatch.setattr(wp_media.requests, "post", fake_post)
    res = wp_media.restore_media_backup(SITE_CFG, 77)
    assert res["ok"] is True
    assert seen["url"] == "https://shop.example.com/wp-json/wpa-media/v1/restore/77"

    monkeypatch.setattr(
        wp_media.requests,
        "post",
        lambda *a, **k: FakeResp(404, json_data={"code": "wpa_no_backup", "message": "Không có bản sao lưu"}),
    )
    with pytest.raises(RuntimeError, match="sao lưu"):
        wp_media.restore_media_backup(SITE_CFG, 77)
