"""
core/crawler.py
Bộ quét danh sách sản phẩm và bóc tách nội dung chi tiết từ một website bất kỳ (Web A).

Kiến trúc 3 tầng ưu tiên:
  1. WooCommerce Public Store API (/wp-json/wc/store/v1/products) — nhanh, chuẩn giá/ảnh/mô tả.
  2. JSON-LD (schema.org ItemList / Product) + OpenGraph metadata.
  3. HTML Heuristic Parser (hỗ trợ WooCommerce, Flatsome, Haravan, Sapo, Shopify và shop HTML phổ biến).

Thuần core: không import ui/, services/, db/ hay gradio.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_fixed

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 12
IMAGE_TIMEOUT = 15
MAX_IMAGE_BYTES = 15 * 1024 * 1024

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}

JSON_HEADERS = {
    **HEADERS,
    "Accept": "application/json, text/plain, */*",
}

_NOISE_TAGS = [
    "script", "style", "nav", "header", "footer", "aside", "form", "iframe",
    "noscript", "svg", "button",
    "div[class*='banner']", "div[class*='popup']", "div[class*='cookie']",
    "div[id*='comment']", "div[class*='related']", "section[class*='related']",
    "div[class*='upsell']", "section[class*='upsell']",
    "div[class*='sidebar']", "div[class*='breadcrumb']",
]

_PRODUCT_CARD_SELECTORS = [
    "li.product",
    ".products .product",
    ".product-small",
    ".product-item",
    ".product-box",
    ".product-card",
    ".item-product",
    ".product-grid-item",
    ".box-product",
    ".prod-item",
    "[itemtype*='schema.org/Product']",
    "article.product",
]

# Chỉ so trên đường dẫn ảnh (không so tên miền). Các ngoại lệ tránh loại nhầm ảnh sản phẩm thật:
# "silicone" chứa "icon", "flagship" chứa "flag", "cap-dien-1x16" chứa "1x1".
_BAD_IMAGE_PATTERNS = re.compile(
    r"(logo|(?<!sil)icon|sprite|avatar|gravatar|badge|(?<![a-z])flags?(?![a-z])|payment|"
    r"(?<![a-z])(?:visa|momo|bct|loading|tracking)(?![a-z])|mastercard|zalopay|vnpay|bocongthuong|dmca|"
    r"placeholder|spinner|(?:blank|1x1|pixel)\.(?:gif|png))",
    re.IGNORECASE,
)
_BAD_IMAGE_HOSTS = re.compile(r"(facebook\.com/tr|doubleclick\.)", re.IGNORECASE)

# So trọn đoạn đường dẫn để không bỏ sót sản phẩm như "/cartridge-loc-nuoc" vì trùng chữ "/cart".
_SKIP_LINK_PATTERNS = re.compile(
    r"(add-to-cart=|^(?:javascript|mailto|tel):|^#|"
    r"/(?:cart|checkout|gio-hang|thanh-toan|tai-khoan|my-account|wp-login|dang-nhap|wishlist)(?:\.\w+)?(?:[/?#]|$))",
    re.IGNORECASE,
)


class CrawlerError(Exception):
    """Lỗi có thể hiển thị trực tiếp cho người dùng (kèm nguyên nhân và gợi ý)."""


@dataclass
class CrawledProductDetail:
    title: str
    url: str
    description_text: str
    specs_text: str = ""
    short_description: str = ""
    regular_price: str = ""
    sale_price: str = ""
    sku: str = ""
    image_urls: list[str] = field(default_factory=list)
    source_kind: str = "html"

    def combined_reference_text(self) -> str:
        """Gom tiêu đề, SKU, mô tả ngắn, thông số và nội dung để đưa cho AI viết lại."""
        parts: list[str] = []
        if self.title:
            parts.append(f"Tên sản phẩm gốc: {self.title}")
        if self.sku:
            parts.append(f"Mã sản phẩm (SKU): {self.sku}")
        if self.regular_price or self.sale_price:
            p_line = f"Giá gốc: {format_price_vnd(self.regular_price)}" if self.regular_price else ""
            if self.sale_price:
                p_line = f"{p_line} | Giá khuyến mại: {format_price_vnd(self.sale_price)}".strip(" |")
            parts.append(p_line)
        if self.short_description:
            parts.append(f"Mô tả ngắn:\n{self.short_description}")
        if self.specs_text:
            parts.append(f"Thông số kỹ thuật:\n{self.specs_text}")
        if self.description_text:
            parts.append(f"Nội dung chi tiết:\n{self.description_text}")
        return "\n\n".join(p for p in parts if p.strip())


@dataclass
class CrawledProductSummary:
    title: str
    url: str
    regular_price: str = ""
    sale_price: str = ""
    image_url: str = ""
    image_count: int = 0
    source_kind: str = "html"
    remote_id: int | None = None
    remote_site: str = ""
    prefetched_detail: CrawledProductDetail | None = None


@dataclass
class DiscoveryResult:
    items: list[CrawledProductSummary]
    source_label: str
    pages_scanned: int = 1
    warnings: list[str] = field(default_factory=list)


# ── Price utilities ──────────────────────────────────────────────────────────

def normalize_price(raw: Any, minor_unit: int = 0) -> str:
    """Chuẩn hóa giá về chuỗi số nguyên VND (vd '1.250.000₫' -> '1250000', 'Liên hệ' -> '')."""
    if raw is None:
        return ""
    if isinstance(raw, (int, float)):
        val = float(raw)
        if minor_unit > 0:
            val = val / (10 ** minor_unit)
        val_int = int(round(val))
        return str(val_int) if val_int > 0 else ""

    text = str(raw).strip()
    if not text:
        return ""
    # Nếu là chuỗi số thuần từ Woo Store API có minor_unit > 0
    if minor_unit > 0 and re.fullmatch(r"\d+", text):
        val = int(text) / (10 ** minor_unit)
        val_int = int(round(val))
        return str(val_int) if val_int > 0 else ""

    # Tách khoảng giá dạng "1.200.000 - 1.500.000" -> lấy số đầu tiên
    if re.search(r"\d\s*[-–—~]\s*\d", text):
        text = re.split(r"[-–—~]", text, maxsplit=1)[0].strip()

    # Loại đơn vị tiền tệ và ký tự thừa
    cleaned = re.sub(r"[^\d.,]", "", text)
    if not cleaned:
        return ""

    # Xử lý phần thập phân .00 / ,00 ở cuối (vd "1250000.00")
    if re.search(r"[.,]\d{2}$", cleaned) and len(re.sub(r"[^\d]", "", cleaned)) >= 5:
        sep_idx = len(cleaned) - 3
        before = cleaned[:sep_idx]
        # Chỉ coi là thập phân nếu trước đó không có cùng dấu phân cách hàng nghìn lặp lại kiểu 1.200.00
        if cleaned[sep_idx] not in before:
            cleaned = before

    digits = re.sub(r"[^\d]", "", cleaned)
    if not digits:
        return ""
    val_int = int(digits)
    return str(val_int) if val_int > 0 else ""


def format_price_vnd(price_str: str | None) -> str:
    """Định dạng '1250000' -> '1.250.000₫'; rỗng -> '-'."""
    norm = normalize_price(price_str)
    if not norm:
        return "-"
    return f"{int(norm):,}".replace(",", ".") + "₫"


def adjust_price(
    price_str: str | None,
    mode: str = "keep",
    percent: float = 0.0,
    round_step: int = 1000,
) -> str:
    """Điều chỉnh giá theo quy tắc: keep | percent | clear."""
    mode = (mode or "keep").strip().lower()
    if mode == "clear":
        return ""
    norm = normalize_price(price_str)
    if not norm:
        return ""
    if mode != "percent":
        return norm
    try:
        base = int(norm)
        pct = float(percent or 0.0)
    except (TypeError, ValueError):
        return norm
    adjusted = base * (1.0 + pct / 100.0)
    if adjusted <= 0:
        return ""
    step = int(round_step or 0)
    if step > 1 and adjusted >= step:
        adjusted = round(adjusted / step) * step
    return str(max(1, int(round(adjusted))))


# ── HTTP helpers ─────────────────────────────────────────────────────────────

def _validate_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        raise CrawlerError("Vui lòng nhập URL hợp lệ.")
    if not re.match(r"^https?://", u, re.IGNORECASE):
        u = "https://" + u
    parsed = urlparse(u)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or "." not in parsed.netloc:
        raise CrawlerError(f"URL không hợp lệ: {url}")
    return u


def _canonical_url(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", parsed.query, ""))


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500 or exc.response.status_code == 429
    return isinstance(exc, (httpx.TimeoutException, httpx.TransportError))


@retry(
    stop=stop_after_attempt(2),
    wait=wait_fixed(1),
    retry=retry_if_exception(_is_retryable),
    reraise=True,
)
def _http_get(url: str, *, headers: dict[str, str] | None = None, timeout: int = REQUEST_TIMEOUT) -> httpx.Response:
    resp = httpx.get(url, headers=headers or HEADERS, timeout=timeout, follow_redirects=True)
    resp.raise_for_status()
    return resp


def _friendly_http_error(url: str, exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (403, 503):
            return (
                f"Website chặn truy cập tự động (HTTP {code}, thường do Cloudflare hoặc tường lửa). "
                f"Thử dán trực tiếp link từng sản phẩm hoặc kiểm tra lại URL."
            )
        if code == 404:
            return f"Không tìm thấy trang (HTTP 404): {url}"
        if code == 429:
            return "Website nguồn giới hạn tốc độ truy cập (HTTP 429). Hãy thử lại sau vài giây."
        return f"Website trả về lỗi HTTP {code}."
    if isinstance(exc, httpx.TimeoutException):
        return f"Hết thời gian kết nối tới {urlparse(url).netloc} (quá {REQUEST_TIMEOUT}s)."
    if isinstance(exc, httpx.ConnectError):
        return f"Không thể kết nối tới {urlparse(url).netloc}. Kiểm tra lại tên miền hoặc mạng."
    return str(exc)


def parse_input_urls(raw_input: str) -> list[str]:
    """Tách danh sách URL từ ô nhập (hỗ trợ 1 URL danh mục hoặc nhiều dòng URL sản phẩm)."""
    urls: list[str] = []
    seen: set[str] = set()
    for line in (raw_input or "").splitlines():
        token = line.strip()
        if not token or token.startswith("#"):
            continue
        # Hỗ trợ dán chuỗi phân cách bằng khoảng trắng hoặc dấu phẩy nếu người dùng dán nhiều link cùng 1 dòng
        parts = re.split(r"[\s,;]+", token) if token.count("http") > 1 else [token]
        for p in parts:
            p = p.strip()
            if not p:
                continue
            u = _validate_url(p)
            canon = _canonical_url(u)
            if canon not in seen:
                seen.add(canon)
                urls.append(u)
    return urls


# ── JSON-LD & HTML Parsing Helpers ───────────────────────────────────────────

def _extract_json_ld_objects(soup: BeautifulSoup) -> list[dict]:
    objects: list[dict] = []

    def _walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                _walk(item)
        elif isinstance(node, dict):
            if "@graph" in node and isinstance(node["@graph"], list):
                _walk(node["@graph"])
            objects.append(node)

    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text() or ""
        raw = raw.strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        _walk(parsed)
    return objects


def _schema_types(obj: dict) -> set[str]:
    t = obj.get("@type")
    if isinstance(t, str):
        return {t.lower()}
    if isinstance(t, list):
        return {str(x).lower() for x in t}
    return set()


def _extract_images_from_ld(img_field: Any, base_url: str) -> list[str]:
    urls: list[str] = []
    if isinstance(img_field, str):
        urls.append(urljoin(base_url, img_field.strip()))
    elif isinstance(img_field, dict):
        u = img_field.get("url") or img_field.get("contentUrl") or ""
        if isinstance(u, str) and u.strip():
            urls.append(urljoin(base_url, u.strip()))
    elif isinstance(img_field, list):
        for item in img_field:
            urls.extend(_extract_images_from_ld(item, base_url))
    return urls


def _extract_prices_from_ld_offers(offers: Any) -> tuple[str, str]:
    """Trả (regular_price, sale_price) từ JSON-LD offers."""
    if not offers:
        return "", ""
    if isinstance(offers, list):
        for off in offers:
            reg, sale = _extract_prices_from_ld_offers(off)
            if reg or sale:
                return reg, sale
        return "", ""
    if not isinstance(offers, dict):
        return "", ""
    price = normalize_price(offers.get("price") or offers.get("lowPrice"))
    high = normalize_price(offers.get("highPrice"))
    if high and price and int(high) > int(price):
        return high, price
    return price, ""


def _pick_best_img_src(img_tag, base_url: str) -> str:
    """Lấy URL ảnh độ phân giải cao nhất từ thẻ <img> (hỗ trợ lazy-load & srcset)."""
    if img_tag is None:
        return ""
    for attr in ("data-large_image", "data-zoom-image", "data-full-src", "data-original", "data-lazy-src", "data-src"):
        val = (img_tag.get(attr) or "").strip()
        if val and not val.startswith("data:"):
            return urljoin(base_url, val)
    srcset = (img_tag.get("data-srcset") or img_tag.get("srcset") or "").strip()
    if srcset:
        best_url = ""
        best_w = -1
        for part in srcset.split(","):
            tokens = part.strip().split()
            if not tokens:
                continue
            cand = tokens[0]
            if cand.startswith("data:"):
                continue
            w = 0
            if len(tokens) > 1 and tokens[1].endswith("w"):
                try:
                    w = int(tokens[1][:-1])
                except ValueError:
                    w = 0
            if w >= best_w:
                best_w = w
                best_url = cand
        if best_url:
            return urljoin(base_url, best_url)
    src = (img_tag.get("src") or "").strip()
    if src and not src.startswith("data:"):
        return urljoin(base_url, src)
    return ""


def _is_usable_image_url(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    low = url.lower()
    if low.endswith(".svg") or ".svg?" in low:
        return False
    if _BAD_IMAGE_HOSTS.search(low):
        return False
    parsed = urlparse(low)
    return not _BAD_IMAGE_PATTERNS.search(f"{parsed.path}?{parsed.query}")


def _clean_html_to_text(html_fragment: str) -> str:
    if not html_fragment:
        return ""
    soup = BeautifulSoup(html_fragment, "lxml")
    for sel in _NOISE_TAGS:
        for t in soup.select(sel):
            t.decompose()
    lines: list[str] = []
    seen: set[str] = set()
    for el in soup.find_all(["p", "h1", "h2", "h3", "h4", "li"]):
        # Bỏ qua <li> nếu bên trong đã có <p> con để không bị lặp đoạn
        if el.name == "li" and el.find("p") is not None:
            continue
        txt = el.get_text(" ", strip=True)
        if txt and len(txt) > 8 and txt not in seen:
            seen.add(txt)
            lines.append(txt)
    if not lines:
        return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    return "\n\n".join(lines)


def _extract_tables_and_dl(root) -> str:
    if root is None:
        return ""
    blocks: list[str] = []
    for table in root.find_all("table"):
        rows = []
        for tr in table.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all(["th", "td"])]
            cells = [c for c in cells if c]
            if cells:
                rows.append(" | ".join(cells))
        if rows:
            blocks.append("\n".join(rows))
    for dl in root.find_all("dl"):
        rows = []
        for dt, dd in zip(dl.find_all("dt"), dl.find_all("dd")):
            k = dt.get_text(" ", strip=True)
            v = dd.get_text(" ", strip=True)
            if k and v:
                rows.append(f"{k}: {v}")
        if rows:
            blocks.append("\n".join(rows))
    return "\n\n".join(blocks)


# ── Tier 1: WooCommerce Public Store API ─────────────────────────────────────

def _wc_store_item_to_summary(item: dict, origin: str) -> CrawledProductSummary | None:
    url = (item.get("permalink") or "").strip()
    title = BeautifulSoup(str(item.get("name") or ""), "lxml").get_text(" ", strip=True)
    if not title or not url:
        return None

    prices = item.get("prices") or {}
    minor_unit = int(prices.get("currency_minor_unit") or 0)
    reg_raw = prices.get("regular_price") or prices.get("price")
    sale_raw = prices.get("sale_price")
    regular_price = normalize_price(reg_raw, minor_unit=minor_unit)
    sale_price = normalize_price(sale_raw, minor_unit=minor_unit)
    if sale_price and regular_price and sale_price == regular_price:
        sale_price = ""

    raw_images = item.get("images") or []
    img_urls: list[str] = []
    for im in raw_images:
        src = (im.get("src") or "").strip() if isinstance(im, dict) else ""
        if src:
            full = urljoin(origin, src)
            if _is_usable_image_url(full) and full not in img_urls:
                img_urls.append(full)

    desc_html = str(item.get("description") or "")
    short_html = str(item.get("short_description") or "")
    desc_soup = BeautifulSoup(desc_html, "lxml") if desc_html else None
    specs = _extract_tables_and_dl(desc_soup)
    # Bổ sung attributes từ WooCommerce Store API vào specs
    attr_lines = []
    for attr in item.get("attributes") or []:
        aname = str(attr.get("name") or "").strip()
        terms = [str(t.get("name") or "").strip() for t in (attr.get("terms") or []) if isinstance(t, dict)]
        terms = [t for t in terms if t]
        if aname and terms:
            attr_lines.append(f"{aname}: {', '.join(terms)}")
    if attr_lines:
        specs = ("\n".join(attr_lines) + ("\n\n" + specs if specs else "")).strip()

    detail = CrawledProductDetail(
        title=title,
        url=url,
        description_text=_clean_html_to_text(desc_html),
        specs_text=specs,
        short_description=_clean_html_to_text(short_html),
        regular_price=regular_price,
        sale_price=sale_price,
        sku=str(item.get("sku") or "").strip(),
        image_urls=img_urls,
        source_kind="woo_api",
    )

    return CrawledProductSummary(
        title=title,
        url=url,
        regular_price=regular_price,
        sale_price=sale_price,
        image_url=img_urls[0] if img_urls else "",
        image_count=len(img_urls),
        source_kind="woo_api",
        prefetched_detail=detail,
    )


def _try_discover_woocommerce_store_api(url: str, max_pages: int, max_items: int) -> DiscoveryResult | None:
    """Thử gọi WooCommerce Store API công khai (/wp-json/wc/store/v1/products)."""
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    api_base = f"{origin}/wp-json/wc/store/v1/products"
    segments = [s for s in parsed.path.strip("/").split("/") if s]
    # Bỏ phân trang /page/2 khỏi slug cuối
    if len(segments) >= 2 and segments[-2] == "page" and segments[-1].isdigit():
        segments = segments[:-2]
    last_slug = segments[-1] if segments else ""

    is_shop_root = (
        not segments
        or last_slug.lower() in ("shop", "store", "cua-hang", "san-pham", "products")
    )

    params_base: dict[str, Any] = {"per_page": min(24, max_items)}
    try:
        if not is_shop_root and last_slug:
            # 1) Thử khớp slug danh mục trước
            cat_resp = httpx.get(
                f"{api_base}/categories",
                params={"slug": last_slug},
                headers=JSON_HEADERS,
                timeout=6,
                follow_redirects=True,
            )
            if cat_resp.status_code == 200 and "json" in cat_resp.headers.get("content-type", "").lower():
                cats = cat_resp.json()
                if isinstance(cats, list) and cats and isinstance(cats[0], dict) and cats[0].get("id"):
                    params_base["category"] = cats[0]["id"]
                else:
                    # 2) Thử khớp 1 sản phẩm đơn lẻ
                    prod_resp = httpx.get(
                        api_base,
                        params={"slug": last_slug},
                        headers=JSON_HEADERS,
                        timeout=6,
                        follow_redirects=True,
                    )
                    if prod_resp.status_code == 200 and "json" in prod_resp.headers.get("content-type", "").lower():
                        prods = prod_resp.json()
                        if isinstance(prods, list) and prods:
                            items = [
                                s for p in prods
                                if isinstance(p, dict) and (s := _wc_store_item_to_summary(p, origin)) is not None
                            ]
                            if items:
                                return DiscoveryResult(items=items, source_label="WooCommerce Store API", pages_scanned=1)
                    # URL có slug cụ thể nhưng không khớp danh mục hay SP nào trên Store API -> nhường cho HTML parser
                    return None
            else:
                return None

        items: list[CrawledProductSummary] = []
        seen: set[str] = set()
        pages_scanned = 0
        for page in range(1, max(1, max_pages) + 1):
            resp = httpx.get(
                api_base,
                params={**params_base, "page": page},
                headers=JSON_HEADERS,
                timeout=8,
                follow_redirects=True,
            )
            if resp.status_code != 200 or "json" not in resp.headers.get("content-type", "").lower():
                if page == 1:
                    return None
                break
            data = resp.json()
            if not isinstance(data, list) or not data:
                break
            pages_scanned = page
            for raw_item in data:
                if not isinstance(raw_item, dict):
                    continue
                summary = _wc_store_item_to_summary(raw_item, origin)
                if not summary:
                    continue
                canon = _canonical_url(summary.url)
                if canon not in seen:
                    seen.add(canon)
                    items.append(summary)
                if len(items) >= max_items:
                    break
            if len(items) >= max_items or len(data) < params_base["per_page"]:
                break

        if items:
            return DiscoveryResult(items=items, source_label="WooCommerce Store API", pages_scanned=pages_scanned)
    except Exception as e:
        logger.debug(f"WooCommerce Store API không khả dụng cho {url}: {e}")
    return None


# ── Tier 2 & 3: HTML Listing + JSON-LD Discovery ─────────────────────────────

def _extract_card_prices(card) -> tuple[str, str]:
    """Bóc (regular_price, sale_price) từ một thẻ sản phẩm trên trang danh mục."""
    del_el = card.find("del") or card.select_one(".old-price, .compare-price, .price-old, .regular-price")
    ins_el = card.find("ins") or card.select_one(".special-price, .sale-price, .price-new")
    reg = normalize_price(del_el.get_text(" ", strip=True)) if del_el else ""
    sale = normalize_price(ins_el.get_text(" ", strip=True)) if ins_el else ""
    if reg or sale:
        if sale and not reg:
            return sale, ""
        if reg and sale and reg == sale:
            return reg, ""
        return reg, sale

    price_el = card.select_one(
        ".price, .woocommerce-Price-amount, .product-price, [itemprop='price'], .money, .gia"
    )
    if price_el:
        raw = price_el.get("content") or price_el.get_text(" ", strip=True)
        return normalize_price(raw), ""
    return "", ""


def _parse_listing_page(soup: BeautifulSoup, page_url: str) -> tuple[list[CrawledProductSummary], str]:
    """Trích danh sách sản phẩm từ 1 trang HTML danh mục. Trả (items, source_label)."""
    page_host = urlparse(page_url).netloc.lower()
    items: list[CrawledProductSummary] = []
    seen: set[str] = set()

    # 1) Thử JSON-LD ItemList trước
    ld_objects = _extract_json_ld_objects(soup)
    for obj in ld_objects:
        types = _schema_types(obj)
        if "itemlist" in types or "collectionpage" in types:
            elements = obj.get("itemListElement") or (obj.get("mainEntity") or {}).get("itemListElement") or []
            if isinstance(elements, list):
                for el in elements:
                    if not isinstance(el, dict):
                        continue
                    item_obj = el.get("item") if isinstance(el.get("item"), dict) else el
                    raw_u = item_obj.get("url") or el.get("url") or ""
                    title = str(item_obj.get("name") or el.get("name") or "").strip()
                    if not raw_u or not title:
                        continue
                    full_u = urljoin(page_url, str(raw_u))
                    if _SKIP_LINK_PATTERNS.search(full_u):
                        continue
                    canon = _canonical_url(full_u)
                    if canon == _canonical_url(page_url) or canon in seen:
                        continue
                    reg, sale = _extract_prices_from_ld_offers(item_obj.get("offers"))
                    imgs = _extract_images_from_ld(item_obj.get("image"), page_url)
                    seen.add(canon)
                    items.append(
                        CrawledProductSummary(
                            title=title,
                            url=full_u,
                            regular_price=reg,
                            sale_price=sale,
                            image_url=imgs[0] if imgs else "",
                            image_count=len(imgs),
                            source_kind="json_ld",
                        )
                    )
    if items:
        return items, "JSON-LD (Schema.org)"

    # 2) Quét theo product cards phổ biến
    work_soup = BeautifulSoup(str(soup), "lxml")
    for sel in ("header", "footer", "nav", "aside", "div[class*='sidebar']", "div[class*='menu']"):
        for tag in work_soup.select(sel):
            tag.decompose()

    cards = []
    for selector in _PRODUCT_CARD_SELECTORS:
        found = work_soup.select(selector)
        if len(found) >= 2:
            cards = found
            break
        if found and not cards:
            cards = found

    for card in cards:
        # Tìm link sản phẩm chính trong card
        link_el = (
            card.select_one("h2 a[href], h3 a[href], h4 a[href], .product-title a[href], .woocommerce-loop-product__link[href], .product-name a[href], a.title[href]")
            or card.find("a", href=True)
        )
        if not link_el:
            continue
        href = (link_el.get("href") or "").strip()
        if not href or _SKIP_LINK_PATTERNS.search(href):
            continue
        full_url = urljoin(page_url, href)
        parsed_u = urlparse(full_url)
        if parsed_u.scheme not in ("http", "https") or parsed_u.netloc.lower() != page_host:
            continue
        canon = _canonical_url(full_url)
        if canon == _canonical_url(page_url) or canon in seen:
            continue

        title_el = card.select_one("h2, h3, h4, .woocommerce-loop-product__title, .product-title, .product-name, .name, .title")
        title = (title_el.get_text(" ", strip=True) if title_el else "") or (link_el.get("title") or "").strip() or link_el.get_text(" ", strip=True)
        title = re.sub(r"\s+", " ", title).strip()
        if not title or len(title) < 2:
            continue

        reg, sale = _extract_card_prices(card)
        img_tag = card.find("img")
        img_u = _pick_best_img_src(img_tag, page_url)
        if not _is_usable_image_url(img_u):
            img_u = ""

        seen.add(canon)
        items.append(
            CrawledProductSummary(
                title=title,
                url=full_url,
                regular_price=reg,
                sale_price=sale,
                image_url=img_u,
                image_count=1 if img_u else 0,
                source_kind="html",
            )
        )

    return items, "HTML danh mục"


def _find_next_page_url(soup: BeautifulSoup, current_url: str) -> str | None:
    link = (
        soup.find("link", rel="next")
        or soup.select_one("a[rel='next'][href], a.next.page-numbers[href], .pagination a.next[href], li.next a[href]")
    )
    if link and link.get("href"):
        nxt = urljoin(current_url, str(link.get("href")).strip())
        if _canonical_url(nxt) != _canonical_url(current_url):
            return nxt
    return None


def _discover_from_html_pages(url: str, max_pages: int, max_items: int) -> DiscoveryResult:
    items: list[CrawledProductSummary] = []
    seen: set[str] = set()
    warnings: list[str] = []
    current_url: str | None = url
    pages_scanned = 0
    source_label = "HTML danh mục"

    for page_idx in range(1, max(1, max_pages) + 1):
        if not current_url:
            break
        try:
            resp = _http_get(current_url)
        except Exception as exc:
            if page_idx == 1:
                raise CrawlerError(_friendly_http_error(current_url, exc)) from exc
            warnings.append(f"Dừng ở trang {page_idx}: {_friendly_http_error(current_url, exc)}")
            break

        pages_scanned = page_idx
        soup = BeautifulSoup(resp.text, "lxml")

        # Nếu ở trang 1 mà chính URL đó là trang CHI TIẾT 1 sản phẩm (có JSON-LD @type=Product và không có ItemList)
        page_items, label = _parse_listing_page(soup, str(resp.url))
        if page_idx == 1 and not page_items:
            detail = _parse_product_detail_soup(soup, str(resp.url))
            if detail and detail.title:
                return DiscoveryResult(
                    items=[
                        CrawledProductSummary(
                            title=detail.title,
                            url=detail.url,
                            regular_price=detail.regular_price,
                            sale_price=detail.sale_price,
                            image_url=detail.image_urls[0] if detail.image_urls else "",
                            image_count=len(detail.image_urls),
                            source_kind=detail.source_kind,
                            prefetched_detail=detail,
                        )
                    ],
                    source_label="Trang sản phẩm đơn",
                    pages_scanned=1,
                )
            break

        if page_idx == 1:
            source_label = label
        added_this_page = 0
        for item in page_items:
            canon = _canonical_url(item.url)
            if canon not in seen:
                seen.add(canon)
                items.append(item)
                added_this_page += 1
            if len(items) >= max_items:
                break

        if len(items) >= max_items or added_this_page == 0:
            break
        current_url = _find_next_page_url(soup, str(resp.url))

    return DiscoveryResult(
        items=items,
        source_label=source_label,
        pages_scanned=pages_scanned,
        warnings=warnings,
    )


def discover_products(raw_input: str, max_pages: int = 1, max_items: int = 80) -> DiscoveryResult:
    """
    Quét danh sách sản phẩm từ ô nhập URL (1 link danh mục hoặc nhiều dòng link sản phẩm).
    """
    urls = parse_input_urls(raw_input)
    if not urls:
        raise CrawlerError("Vui lòng dán ít nhất 1 URL danh mục hoặc danh sách link sản phẩm từ Web A.")

    max_pages = max(1, min(int(max_pages or 1), 5))
    max_items = max(1, min(int(max_items or 80), 200))

    # Trường hợp người dùng dán nhiều link sản phẩm trực tiếp
    if len(urls) > 1:
        urls = urls[:max_items]
        items: list[CrawledProductSummary] = []
        warnings: list[str] = []

        def _peek(u: str) -> tuple[CrawledProductSummary | None, str | None]:
            try:
                detail = extract_product_detail(u)
                return (
                    CrawledProductSummary(
                        title=detail.title,
                        url=detail.url,
                        regular_price=detail.regular_price,
                        sale_price=detail.sale_price,
                        image_url=detail.image_urls[0] if detail.image_urls else "",
                        image_count=len(detail.image_urls),
                        source_kind=detail.source_kind,
                        prefetched_detail=detail,
                    ),
                    None,
                )
            except Exception as exc:
                slug = urlparse(u).path.strip("/").split("/")[-1].replace("-", " ").strip() or u
                return (
                    CrawledProductSummary(title=slug.capitalize(), url=u, source_kind="direct_url"),
                    f"Chưa đọc trước được {u}: {exc}",
                )

        with ThreadPoolExecutor(max_workers=min(5, len(urls))) as ex:
            for summary, warn in ex.map(_peek, urls):
                if summary:
                    items.append(summary)
                if warn:
                    warnings.append(warn)
        return DiscoveryResult(
            items=items,
            source_label="Danh sách URL sản phẩm",
            pages_scanned=len(urls),
            warnings=warnings,
        )

    # Trường hợp 1 URL duy nhất: thử WooCommerce Store API -> HTML + JSON-LD
    target_url = urls[0]
    woo_res = _try_discover_woocommerce_store_api(target_url, max_pages=max_pages, max_items=max_items)
    if woo_res and woo_res.items:
        return woo_res

    html_res = _discover_from_html_pages(target_url, max_pages=max_pages, max_items=max_items)
    if not html_res.items:
        raise CrawlerError(
            "Không tìm thấy sản phẩm nào trên trang này. "
            "Có thể trang tải danh sách bằng JavaScript động — hãy thử dán trực tiếp danh sách URL từng sản phẩm (mỗi dòng 1 link)."
        )
    return html_res


# ── Deep Product Detail Extraction ───────────────────────────────────────────

def _parse_product_detail_soup(soup: BeautifulSoup, page_url: str) -> CrawledProductDetail:
    title = ""
    description_text = ""
    specs_text = ""
    short_description = ""
    regular_price = ""
    sale_price = ""
    sku = ""
    image_urls: list[str] = []
    source_kind = "html"

    def _add_img(u: str) -> None:
        if u and _is_usable_image_url(u) and u not in image_urls:
            image_urls.append(u)

    # 1) JSON-LD @type: Product
    for obj in _extract_json_ld_objects(soup):
        if "product" in _schema_types(obj):
            source_kind = "json_ld"
            title = str(obj.get("name") or "").strip() or title
            sku = str(obj.get("sku") or obj.get("mpn") or "").strip() or sku
            ld_desc = str(obj.get("description") or "").strip()
            if ld_desc:
                short_description = short_description or _clean_html_to_text(ld_desc)
            reg, sale = _extract_prices_from_ld_offers(obj.get("offers"))
            regular_price = regular_price or reg
            sale_price = sale_price or sale
            for im in _extract_images_from_ld(obj.get("image"), page_url):
                _add_img(im)
            break

    # 2) OpenGraph / Meta tags
    def _meta(prop: str, attr: str = "property") -> str:
        tag = soup.find("meta", attrs={attr: prop})
        return str(tag.get("content") or "").strip() if tag else ""

    if not title:
        h1 = soup.select_one("h1.product_title, h1.title-product, h1.product-name, h1")
        title = (h1.get_text(" ", strip=True) if h1 else "") or _meta("og:title") or (soup.title.get_text(" ", strip=True) if soup.title else "")
        title = re.sub(r"\s+", " ", title).strip()

    og_img = _meta("og:image")
    if og_img:
        _add_img(urljoin(page_url, og_img))

    if not regular_price:
        meta_price = normalize_price(_meta("product:price:amount") or _meta("og:price:amount"))
        if meta_price:
            regular_price = meta_price

    # 3) DOM price extraction (ưu tiên khu vực summary sản phẩm để không nhầm giá SP liên quan)
    summary_area = (
        soup.select_one(".summary, .product-info, .product-detail-info, .product-essential, .details-pro")
        or soup
    )
    dom_reg, dom_sale = _extract_card_prices(summary_area)
    if dom_reg and dom_sale:
        regular_price, sale_price = dom_reg, dom_sale
    elif dom_reg and not regular_price:
        regular_price = dom_reg

    if not short_description:
        sd_el = soup.select_one(
            ".woocommerce-product-details__short-description, .product-short-description, "
            ".short-description, .product-summary-desc"
        )
        if sd_el:
            short_description = _clean_html_to_text(str(sd_el))

    # 4) Gallery images
    gallery_selectors = [
        ".woocommerce-product-gallery a[href]",
        ".woocommerce-product-gallery img",
        ".product-gallery img",
        ".product-images img",
        ".product-slider img",
        ".details-product img",
        "[data-fancybox='gallery']",
        "figure.woocommerce-product-gallery__wrapper img",
    ]
    for sel in gallery_selectors:
        for el in soup.select(sel):
            if el.name == "a":
                href = (el.get("href") or "").strip()
                if re.search(r"\.(jpe?g|png|webp)(\?|$)", href, re.I):
                    _add_img(urljoin(page_url, href))
            else:
                _add_img(_pick_best_img_src(el, page_url))

    # 5) Main description + specs table
    desc_soup = BeautifulSoup(str(soup), "lxml")
    for sel in _NOISE_TAGS:
        for tag in desc_soup.select(sel):
            tag.decompose()

    desc_root = (
        desc_soup.select_one(
            "#tab-description, .woocommerce-Tabs-panel--description, .product-description, "
            ".product-content, .rte, .entry-content, article, main"
        )
        or desc_soup.body
    )

    if desc_root is not None:
        specs_text = _extract_tables_and_dl(desc_root)
        # Bổ sung bảng thông số riêng của WooCommerce (#tab-additional_information)
        add_info = desc_soup.select_one("#tab-additional_information, .woocommerce-product-attributes, .product-specs, .specifications")
        if add_info is not None:
            extra_specs = _extract_tables_and_dl(add_info)
            if extra_specs and extra_specs not in specs_text:
                specs_text = (extra_specs + ("\n\n" + specs_text if specs_text else "")).strip()

        lines: list[str] = []
        seen_lines: set[str] = set()
        for el in desc_root.find_all(["p", "h2", "h3", "h4", "li"]):
            if el.name == "li" and el.find("p") is not None:
                continue
            txt = el.get_text(" ", strip=True)
            if txt and len(txt) > 15 and txt not in seen_lines:
                seen_lines.add(txt)
                lines.append(txt)
        description_text = "\n\n".join(lines)
        description_text = re.sub(r"\n{3,}", "\n\n", description_text).strip()

        # Bổ sung ảnh trong nội dung nếu gallery chưa đủ
        if len(image_urls) < 3:
            for img in desc_root.find_all("img"):
                _add_img(_pick_best_img_src(img, page_url))

    if not description_text and short_description:
        description_text = short_description

    return CrawledProductDetail(
        title=title,
        url=page_url,
        description_text=description_text,
        specs_text=specs_text,
        short_description=short_description,
        regular_price=regular_price,
        sale_price=sale_price,
        sku=sku,
        image_urls=image_urls,
        source_kind=source_kind,
    )


def extract_product_detail(url: str) -> CrawledProductDetail:
    """Tải và bóc tách chi tiết 1 trang sản phẩm từ Web A."""
    valid_url = _validate_url(url)
    try:
        resp = _http_get(valid_url)
    except Exception as exc:
        raise CrawlerError(_friendly_http_error(valid_url, exc)) from exc

    soup = BeautifulSoup(resp.text, "lxml")
    detail = _parse_product_detail_soup(soup, str(resp.url))
    if not detail.title:
        raise CrawlerError(f"Không đọc được tiêu đề sản phẩm từ {valid_url}.")
    return detail


# ── Image Downloading ────────────────────────────────────────────────────────

def download_product_images(
    image_urls: list[str],
    dest_dir: str | Path,
    *,
    referer: str = "",
    max_images: int = 5,
    min_dim: int = 120,
) -> list[str]:
    """
    Tải ảnh sản phẩm từ Web A về thư mục đích, kiểm tra ảnh hợp lệ và lọc icon quá nhỏ.
    Trả danh sách đường dẫn file cục bộ.
    """
    if not image_urls or max_images <= 0:
        return []

    target_dir = Path(dest_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[str] = []
    seen_hashes: set[str] = set()

    req_headers = {
        **HEADERS,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    if referer:
        req_headers["Referer"] = referer

    for idx, img_url in enumerate(image_urls):
        if len(saved_paths) >= max_images:
            break
        if not _is_usable_image_url(img_url):
            continue
        try:
            resp = httpx.get(img_url, headers=req_headers, timeout=IMAGE_TIMEOUT, follow_redirects=True)
            resp.raise_for_status()
            data = resp.content
            if not data or len(data) > MAX_IMAGE_BYTES:
                continue
            digest = hashlib.sha1(data).hexdigest()[:12]
            if digest in seen_hashes:
                continue

            with Image.open(io.BytesIO(data)) as im:
                im.load()
                w, h = im.size
                if min(w, h) < min_dim:
                    continue
                fmt = (im.format or "JPEG").upper()
                ext_map = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}
                ext = ext_map.get(fmt, ".jpg")
                out_path = target_dir / f"crawled_{idx + 1:02d}_{digest}{ext}"
                if fmt in ext_map:
                    out_path.write_bytes(data)
                else:
                    im.convert("RGB").save(out_path, format="JPEG", quality=92)
            seen_hashes.add(digest)
            saved_paths.append(str(out_path))
        except Exception as exc:
            logger.debug(f"Bỏ qua ảnh lỗi {img_url}: {exc}")
            continue

    return saved_paths
