"""Tests for Web A -> AI Rewrite -> Web B crawler (core/crawler.py, services/crawler.py, ui/tab_crawler.py)."""
from __future__ import annotations

import io
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import gradio as gr
import httpx
import pandas as pd
from PIL import Image
import pytest

from core import crawler as core_crawler
from core.crawler import (
    CrawledProductDetail,
    CrawledProductSummary,
    CrawlerError,
    DiscoveryResult,
    adjust_price,
    format_price_vnd,
    normalize_price,
    parse_input_urls,
)
from core.timeutil import now_vn
from services import crawler as crawler_service
from services.errors import ServiceError
from ui import main_ui, tab_crawler


_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u27BF"
    "]",
    flags=re.UNICODE,
)


def _fake_resp(url: str, *, text: str = "", json_data=None, content: bytes = b"", status_code: int = 200, content_type: str = "text/html"):
    req = httpx.Request("GET", url)
    if json_data is not None:
        return httpx.Response(
            status_code,
            request=req,
            content=json.dumps(json_data).encode("utf-8"),
            headers={"content-type": "application/json"},
        )
    if content:
        return httpx.Response(status_code, request=req, content=content, headers={"content-type": content_type})
    return httpx.Response(status_code, request=req, text=text, headers={"content-type": content_type})


def _make_jpeg_bytes(size=(240, 240), color=(30, 100, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


# ── 1. Price & URL utilities ────────────────────────────────────────────────

def test_price_normalization_formatting_and_adjustment():
    assert normalize_price("1.250.000₫") == "1250000"
    assert normalize_price("2,500,000 VNĐ") == "2500000"
    assert normalize_price("1250000.00") == "1250000"
    assert normalize_price("1.200.000 - 1.500.000đ") == "1200000"
    assert normalize_price("Liên hệ") == ""
    assert normalize_price("125000000", minor_unit=2) == "1250000"
    assert format_price_vnd("1250000") == "1.250.000₫"
    assert format_price_vnd("") == "-"

    assert adjust_price("1000000", "keep") == "1000000"
    assert adjust_price("1000000", "clear") == ""
    assert adjust_price("1000000", "percent", 10, 1000) == "1100000"
    assert adjust_price("1234000", "percent", 10, 10000) == "1360000"
    assert adjust_price("1000000", "percent", -15, 1000) == "850000"


def test_parse_input_urls_deduplicates_and_auto_prepends_https():
    urls = parse_input_urls(
        "weba.vn/danh-muc/den/\n"
        "https://weba.vn/danh-muc/den\n"
        "# comment\n"
        "https://weba.vn/sp/den-chum-1"
    )
    assert urls == ["https://weba.vn/danh-muc/den/", "https://weba.vn/sp/den-chum-1"]


# ── 2. Tier 1: WooCommerce Store API discovery ──────────────────────────────

def test_discover_woocommerce_store_api_category_slug():
    cat_payload = [{"id": 14, "slug": "den-led", "name": "Đèn LED"}]
    prod_payload = [
        {
            "id": 99,
            "name": "Đèn LED Âm Trần 12W",
            "permalink": "https://weba.test/san-pham/den-led-12w/",
            "sku": "DL-12W",
            "prices": {"regular_price": "180000", "sale_price": "150000", "currency_minor_unit": 0},
            "images": [{"src": "https://weba.test/wp-content/uploads/den1.jpg"}],
            "description": "<p>Đèn LED tiết kiệm điện cho trần thạch cao.</p><table><tr><th>Công suất</th><td>12W</td></tr></table>",
            "short_description": "<p>Ánh sáng trắng 6500K</p>",
            "attributes": [{"name": "Ánh sáng", "terms": [{"name": "Trắng"}, {"name": "Vàng"}]}],
        }
    ]

    def fake_get(url, params=None, **kwargs):
        if url.endswith("/categories"):
            return _fake_resp(url, json_data=cat_payload)
        assert params.get("category") == 14
        return _fake_resp(url, json_data=prod_payload)

    with patch.object(core_crawler.httpx, "get", side_effect=fake_get):
        res = core_crawler.discover_products("https://weba.test/danh-muc/den-led/", max_pages=1)

    assert res.source_label == "WooCommerce Store API"
    assert len(res.items) == 1
    item = res.items[0]
    assert item.title == "Đèn LED Âm Trần 12W"
    assert item.regular_price == "180000"
    assert item.sale_price == "150000"
    assert item.prefetched_detail is not None
    assert "Công suất | 12W" in item.prefetched_detail.specs_text
    assert "Ánh sáng: Trắng, Vàng" in item.prefetched_detail.specs_text


# ── 3. Tier 2 & 3: HTML Listing, Pagination & Detail Extraction ─────────────

def test_discover_html_category_with_pagination_and_detail_extraction():
    page1_html = """
    <html><body>
      <ul class="products">
        <li class="product">
          <a href="/sp/quat-hut-400" class="woocommerce-loop-product__link">
            <img data-src="https://shopa.test/img/q400.jpg" />
            <h2 class="woocommerce-loop-product__title">Quạt hút công nghiệp 400</h2>
          </a>
          <span class="price"><del>2.500.000₫</del><ins>2.100.000₫</ins></span>
        </li>
        <li class="product">
          <a href="/sp/quat-hut-500">
            <img src="https://shopa.test/img/q500.jpg" />
            <h3>Quạt hút công nghiệp 500</h3>
          </a>
          <span class="price">3.200.000₫</span>
        </li>
      </ul>
      <a rel="next" href="/danh-muc/quat?page=2">Sau</a>
    </body></html>
    """
    page2_html = """
    <html><body>
      <ul class="products">
        <li class="product">
          <a href="/sp/quat-hut-600">
            <img src="https://shopa.test/img/q600.jpg" />
            <h3>Quạt hút công nghiệp 600</h3>
          </a>
          <span class="price">4.100.000₫</span>
        </li>
      </ul>
    </body></html>
    """

    def fake_get(url, params=None, **kwargs):
        if "/wp-json/" in url:
            return _fake_resp(url, status_code=404, text="Not Found")
        if "page=2" in url:
            return _fake_resp(url, text=page2_html)
        return _fake_resp(url, text=page1_html)

    with patch.object(core_crawler.httpx, "get", side_effect=fake_get):
        res = core_crawler.discover_products("https://shopa.test/danh-muc/quat", max_pages=2)

    assert res.pages_scanned == 2
    assert [i.title for i in res.items] == [
        "Quạt hút công nghiệp 400",
        "Quạt hút công nghiệp 500",
        "Quạt hút công nghiệp 600",
    ]
    assert res.items[0].regular_price == "2500000"
    assert res.items[0].sale_price == "2100000"


def test_extract_product_detail_json_ld_and_gallery():
    detail_html = """
    <html><head>
      <script type="application/ld+json">
      {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "Pa lăng xích điện 1 tấn",
        "sku": "PLX-1T",
        "image": ["https://shopa.test/img/main.jpg", "https://shopa.test/img/side.jpg"],
        "offers": {"@type": "Offer", "price": "8500000", "priceCurrency": "VND"}
      }
      </script>
    </head><body>
      <div class="product-description">
        <p>Pa lăng xích điện 1 tấn chuyên dùng nâng hạ hàng hóa trong nhà xưởng cơ khí nặng.</p>
        <table>
          <tr><th>Tải trọng</th><td>1000 kg</td></tr>
          <tr><th>Điện áp</th><td>380V / 3 pha</td></tr>
        </table>
      </div>
      <div class="woocommerce-product-gallery">
        <img data-large_image="https://shopa.test/img/detail3.jpg" />
        <img src="https://shopa.test/img/logo-shop.png" />
      </div>
    </body></html>
    """
    with patch.object(core_crawler.httpx, "get", return_value=_fake_resp("https://shopa.test/sp/plx-1t", text=detail_html)):
        detail = core_crawler.extract_product_detail("https://shopa.test/sp/plx-1t")

    assert detail.title == "Pa lăng xích điện 1 tấn"
    assert detail.sku == "PLX-1T"
    assert detail.regular_price == "8500000"
    assert "Tải trọng | 1000 kg" in detail.specs_text
    assert "https://shopa.test/img/detail3.jpg" in detail.image_urls
    assert all("logo" not in u for u in detail.image_urls)


def test_download_product_images_filters_tiny_icons_and_deduplicates(tmp_path):
    good_bytes = _make_jpeg_bytes((320, 320), (10, 80, 160))
    tiny_bytes = _make_jpeg_bytes((40, 40), (200, 10, 10))

    def fake_get(url, **kwargs):
        if "tiny" in url:
            return _fake_resp(url, content=tiny_bytes, content_type="image/jpeg")
        return _fake_resp(url, content=good_bytes, content_type="image/jpeg")

    with patch.object(core_crawler.httpx, "get", side_effect=fake_get):
        saved = core_crawler.download_product_images(
            [
                "https://shopa.test/tiny.jpg",
                "https://shopa.test/good1.jpg",
                "https://shopa.test/good1_dup.jpg",
            ],
            tmp_path,
            referer="https://shopa.test/sp/1",
            max_images=5,
        )

    assert len(saved) == 1
    assert Path(saved[0]).is_file()


# ── 4. Service orchestration: save, publish, schedule, error isolation ───────

def test_service_run_crawl_rewrite_batch_save_and_error_isolation(tmp_path):
    img_file = tmp_path / "img1.jpg"
    img_file.write_bytes(_make_jpeg_bytes())

    good_item = CrawledProductSummary(
        title="Đèn thả trần pha lê",
        url="https://weba.test/sp/den-tha",
        regular_price="2000000",
        prefetched_detail=CrawledProductDetail(
            title="Đèn thả trần pha lê",
            url="https://weba.test/sp/den-tha",
            description_text="Đèn pha lê cao cấp phòng khách.",
            specs_text="Công suất: 48W",
            regular_price="2000000",
            image_urls=["https://weba.test/img/1.jpg"],
        ),
    )
    bad_item = CrawledProductSummary(title="Link hỏng", url="https://weba.test/sp/404")

    def fake_fetch(summary):
        if "404" in summary.url:
            raise ServiceError("Không tìm thấy trang (HTTP 404)")
        return summary.prefetched_detail

    fake_articles = {
        "Web B": {
            "title": "Đèn Thả Trần Pha Lê Cao Cấp",
            "raw_html": "<p>Bài viết đã xào lại</p>",
            "short_description": "<table><tr><td>48W</td></tr></table>",
            "product_name": "Đèn thả trần pha lê",
        }
    }

    with (
        patch.object(crawler_service, "fetch_product_detail", side_effect=fake_fetch),
        patch.object(crawler_service.core_crawler, "download_product_images", return_value=[str(img_file)]),
        patch.object(crawler_service.generation, "generate_for_sites", return_value=fake_articles) as mock_gen,
        patch.object(crawler_service.taxonomy_service, "autofill") as mock_tax,
        patch.object(
            crawler_service.publishing,
            "save_drafts",
            return_value=SimpleNamespace(saved_count=1, image_count=1, saved=(("Web B", 42),)),
        ) as mock_save,
    ):
        outcome = crawler_service.run_crawl_rewrite_batch(
            items=[good_item, bad_item],
            target_sites=["Web B"],
            price_mode=crawler_service.PRICE_PERCENT,
            price_percent=10.0,
            price_round_step=1000,
            output_mode=crawler_service.OUTPUT_SAVE,
        )

    assert outcome.total_products == 2
    assert outcome.succeeded_products == 1
    assert outcome.failed_products == 1
    assert outcome.saved_post_ids == [42]
    assert mock_gen.called
    # Đảm bảo truyền thẳng reference_contents từ Web A (không search ngoài)
    assert mock_gen.call_args.kwargs["reference_contents"]
    assert mock_tax.called
    # Giá gốc 2.000.000 + 10% = 2.200.000
    assert mock_save.call_args.kwargs["regular_price"] == "2200000"


def test_service_run_crawl_rewrite_batch_schedule_mode():
    item = CrawledProductSummary(
        title="Quạt trần đèn",
        url="https://weba.test/sp/quat-tran",
        prefetched_detail=CrawledProductDetail(
            title="Quạt trần đèn",
            url="https://weba.test/sp/quat-tran",
            description_text="Quạt trần động cơ DC êm ái.",
            regular_price="3000000",
        ),
    )
    start_dt = now_vn().replace(microsecond=0) + timedelta(days=7)
    with (
        patch.object(crawler_service.generation, "generate_for_sites", return_value={"Web B": {"title": "T", "raw_html": "<p>x</p>"}}),
        patch.object(crawler_service.taxonomy_service, "autofill"),
        patch.object(
            crawler_service.publishing,
            "save_drafts",
            return_value=SimpleNamespace(saved_count=1, image_count=0, saved=(("Web B", 77),)),
        ),
        patch.object(
            crawler_service.post_service,
            "schedule_saved_batch",
            return_value=[SimpleNamespace(ok=True, post_id=77, product_name="Quạt trần đèn", site_name="Web B", when=start_dt, detail="")],
        ) as mock_sched,
    ):
        outcome = crawler_service.run_crawl_rewrite_batch(
            items=[item],
            target_sites=["Web B"],
            download_images=False,
            output_mode=crawler_service.OUTPUT_SCHEDULE,
            post_status="publish",
            schedule_start=start_dt,
            post_gap_minutes=45,
            site_gap_minutes=10,
        )

    assert outcome.succeeded_products == 1
    assert mock_sched.called
    assert any(r.status == "scheduled" for r in outcome.rows)


# ── 5. UI smoke, zero-emoji & interactive handlers ──────────────────────────

def test_zero_emojis_in_crawler_ui_source():
    src = Path(__file__).resolve().parent.parent / "ui" / "tab_crawler.py"
    found = _EMOJI_RE.findall(src.read_text(encoding="utf-8"))
    assert not found, f"Found emojis in ui/tab_crawler.py: {found}"


def test_build_tab_crawler_and_main_ui_smoke():
    with (
        patch.object(crawler_service, "list_site_names", return_value=["Web B"]),
        patch.object(crawler_service, "list_template_choices", return_value=[crawler_service.REWRITE_TEMPLATE_CHOICE]),
    ):
        with gr.Blocks():
            comps = tab_crawler.build_tab_crawler()
        assert "scan_btn" in comps
        assert "queue_table" in comps
        assert "run_btn" in comps
        assert "action_pill" in comps


def test_ui_handlers_discover_toggle_and_pill():
    sample_items = [
        CrawledProductSummary(title="SP 1", url="https://a.test/1", regular_price="1000000"),
        CrawledProductSummary(title="SP 2", url="https://a.test/2", regular_price="2000000"),
    ]
    with patch.object(
        crawler_service,
        "discover_products",
        return_value=DiscoveryResult(items=sample_items, source_label="HTML danh mục", pages_scanned=1),
    ):
        items, empty_upd, panel_upd, meta_html, df, insp_html, active_idx, pill = tab_crawler.handle_discover_products(
            crawler_service.SOURCE_URL_MODE,
            "https://a.test/cat",
            None,
            "",
            1,
            ["Web B"],
            crawler_service.OUTPUT_SAVE,
            "draft",
            crawler_service.PRICE_KEEP,
            0.0,
            1000,
        )

    assert len(items) == 2
    assert empty_upd["visible"] is False
    assert panel_upd["visible"] is True
    assert "HTML danh mục" in meta_html
    assert len(df) == 2
    assert "2/2 SP" in pill
    assert "SP 1" in insp_html
    assert active_idx == 0

    df_none, pill_none = tab_crawler.handle_toggle_all(items, False, ["Web B"], crawler_service.OUTPUT_PUBLISH, "publish")
    assert "0/2 SP" in pill_none
    assert "wpa-publish-pill-live" in pill_none
    assert tab_crawler._extract_selected_indices(df_none, 2) == []


# ── 6. Hồi quy: lọc nhầm ảnh/link, giữ danh sách khi quét lỗi, hẹn giờ ───────

@pytest.mark.parametrize("url, usable", [
    ("https://a.test/uploads/ong-silicone-neon.jpg", True),
    ("https://a.test/uploads/cap-dien-1x16.jpg", True),
    ("https://a.test/uploads/loa-flagship.jpg", True),
    ("https://logo-shop.test/uploads/den.jpg", True),
    ("https://a.test/assets/icon-zalo.png", False),
    ("https://a.test/favicon.png", False),
    ("https://a.test/uploads/logo.png", False),
    ("https://a.test/img/1x1.gif", False),
    ("https://www.facebook.com/tr?id=1", False),
])
def test_image_filter_keeps_real_products(url, usable):
    assert core_crawler._is_usable_image_url(url) is usable


@pytest.mark.parametrize("href, skipped", [
    ("https://a.test/cartridge-loc-nuoc/", False),
    ("https://a.test/san-pham/den#reviews", False),
    ("https://a.test/cart", True),
    ("https://a.test/gio-hang/", True),
    ("/?add-to-cart=12", True),
    ("tel:0909", True),
    ("#", True),
])
def test_link_filter_matches_whole_segments(href, skipped):
    assert bool(core_crawler._SKIP_LINK_PATTERNS.search(href)) is skipped


def test_failed_scan_keeps_previous_queue():
    with patch.object(crawler_service, "discover_products", side_effect=ServiceError("HTTP 403")):
        res = tab_crawler.handle_discover_products(
            crawler_service.SOURCE_URL_MODE, "https://a.test/loi", None, "", 1, ["Web B"],
            crawler_service.OUTPUT_SAVE, "draft", crawler_service.PRICE_KEEP, 0.0, 1000,
        )
    assert "HTTP 403" in res[3]
    assert all(r == gr.skip() for i, r in enumerate(res) if i != 3)


def test_past_schedule_is_rejected_before_calling_ai():
    item = CrawledProductSummary(title="A", url="https://a.test/a")
    with patch.object(crawler_service.generation, "generate_for_sites") as mock_gen, pytest.raises(ServiceError):
        crawler_service.run_crawl_rewrite_batch(
            [item], ["Web B"], output_mode=crawler_service.OUTPUT_SCHEDULE,
            schedule_start=now_vn() - timedelta(minutes=5),
        )
    assert not mock_gen.called


def test_inspector_never_links_unsafe_scheme():
    html = tab_crawler._render_product_inspector(CrawledProductSummary(title="A", url="javascript:alert(1)"))
    assert "href" not in html


def test_rewrite_notes_always_name_source_domain():
    notes = crawler_service._build_rewrite_notes("Bảo hành 24 tháng", "https://weba.test/sp/a", False)
    assert "weba.test" in notes and "Bảo hành 24 tháng" in notes
