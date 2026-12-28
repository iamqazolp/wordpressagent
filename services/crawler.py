"""
services/crawler.py — Điều phối luồng Crawl Web A -> Xào lại nội dung AI -> Lưu kho / Đăng / Hẹn giờ lên Web B.

Hỗ trợ 2 nguồn đầu vào:
  1. Quét URL từ bất kỳ website nào (1 URL danh mục hoặc nhiều dòng URL sản phẩm).
  2. Lấy trực tiếp danh sách sản phẩm từ 1 website WordPress đã kết nối trong app.

Không import UI / Gradio.
"""
from __future__ import annotations

import logging
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from core import crawler as core_crawler
from core.timeutil import now_vn
from core.crawler import (
    CrawledProductDetail,
    CrawledProductSummary,
    CrawlerError,
    DiscoveryResult,
    adjust_price,
    format_price_vnd,
)
from services import generation, posts as post_service, publishing, sites as site_service
from services import sync as sync_service
from services import taxonomy as taxonomy_service
from services import templates as template_service
from services.errors import ServiceError

logger = logging.getLogger(__name__)

Progress = Callable[[float, str], None]

REWRITE_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "rewrite_product.txt"
REWRITE_TEMPLATE_CHOICE = "(Mặc định — Xào lại sản phẩm SEO)"

# Xào lại chỉ dựa vào đúng 1 trang nguồn: cắt ở 3000 ký tự như bài tham khảo sẽ mất thông số ở cuối trang.
SOURCE_REFERENCE_MAX_CHARS = 12000

SOURCE_URL_MODE = "URL website bất kỳ"
OUTPUT_SAVE = "save"
OUTPUT_PUBLISH = "publish"
OUTPUT_SCHEDULE = "schedule"

PRICE_KEEP = "keep"
PRICE_PERCENT = "percent"
PRICE_CLEAR = "clear"


@dataclass(frozen=True)
class CrawlBatchRow:
    """Kết quả xử lý của 1 (sản phẩm, website đích) trong lô crawl & xào bài."""
    product_name: str
    source_url: str
    site_name: str
    status: str           # 'saved' | 'published' | 'scheduled' | 'error'
    detail: str
    post_url: str = "-"
    post_id: int | None = None
    image_count: int = 0


@dataclass
class CrawlBatchOutcome:
    rows: list[CrawlBatchRow] = field(default_factory=list)
    saved_post_ids: list[int] = field(default_factory=list)
    total_products: int = 0
    succeeded_products: int = 0
    failed_products: int = 0
    failed_schedules: int = 0      # bài đã lưu Kho nhưng chưa đặt được lịch


def list_site_names() -> list[str]:
    return site_service.list_site_names()


def list_template_choices() -> list[str]:
    """Danh sách mẫu prompt cho tab Crawl & Xào bài (ưu tiên mẫu Xào lại mặc định)."""
    return [REWRITE_TEMPLATE_CHOICE, template_service.DEFAULT_CHOICE] + template_service.list_template_names()


def _load_rewrite_template() -> str:
    try:
        return REWRITE_PROMPT_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""


def _resolve_template(template_choice: str | None) -> tuple[str | None, str | None]:
    """
    Trả (template_name_for_service, template_content_override).
    Khi chọn REWRITE_TEMPLATE_CHOICE, dùng prompts/rewrite_product.txt.
    """
    if not template_choice or template_choice == REWRITE_TEMPLATE_CHOICE:
        content = _load_rewrite_template()
        return (None, content) if content else (None, None)
    return (template_choice, None)


def _strip_html(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def discover_products(
    source_mode: str,
    raw_urls: str,
    connected_site: str | None = None,
    search_query: str = "",
    max_pages: int = 1,
    max_items: int = 60,
) -> DiscoveryResult:
    """
    Quét danh sách sản phẩm từ URL bất kỳ hoặc từ 1 website đã kết nối.
    Raise ServiceError với thông điệp tiếng Việt rõ ràng nếu thất bại.
    """
    if source_mode != SOURCE_URL_MODE and connected_site:
        return discover_from_connected_site(
            connected_site,
            search=search_query,
            max_pages=max_pages,
            max_items=max_items,
        )

    try:
        return core_crawler.discover_products(raw_urls, max_pages=max_pages, max_items=max_items)
    except CrawlerError as exc:
        raise ServiceError(str(exc)) from exc
    except Exception as exc:
        logger.exception("Lỗi quét danh sách sản phẩm từ Web A")
        raise ServiceError(f"Không quét được sản phẩm từ Web A: {exc}") from exc


def discover_from_connected_site(
    site_name: str,
    *,
    search: str = "",
    max_pages: int = 1,
    max_items: int = 60,
) -> DiscoveryResult:
    """Lấy danh sách sản phẩm từ một site WordPress/WooCommerce đã kết nối sẵn trong app."""
    if not (site_name or "").strip():
        raise ServiceError("Vui lòng chọn website nguồn đã kết nối.")
    max_pages = max(1, min(int(max_pages or 1), 5))
    per_page = min(20, max_items)
    items: list[CrawledProductSummary] = []
    warnings: list[str] = []
    pages_scanned = 0

    for page in range(1, max_pages + 1):
        try:
            res = sync_service.list_remote(
                site_name,
                "product",
                status="any",
                search=(search or "").strip(),
                page=page,
                per_page=per_page,
            )
        except ServiceError:
            if page == 1:
                raise
            break
        except Exception as exc:
            if page == 1:
                raise ServiceError(f"Không lấy được sản phẩm từ {site_name}: {exc}") from exc
            warnings.append(f"Dừng ở trang {page}: {exc}")
            break

        pages_scanned = page
        if not res.items:
            break
        for it in res.items:
            items.append(
                CrawledProductSummary(
                    title=it.title,
                    url=it.url,
                    source_kind="connected_site",
                    remote_id=it.id,
                    remote_site=site_name,
                )
            )
            if len(items) >= max_items:
                break
        if len(items) >= max_items or len(res.items) < per_page:
            break

    if not items:
        raise ServiceError(f"Không tìm thấy sản phẩm nào trên website '{site_name}'.")
    return DiscoveryResult(
        items=items,
        source_label=f"Site đã nối: {site_name}",
        pages_scanned=pages_scanned,
        warnings=warnings,
    )


def fetch_product_detail(summary: CrawledProductSummary) -> CrawledProductDetail:
    """Lấy chi tiết đầy đủ cho 1 sản phẩm (tận dụng dữ liệu đã prefetch nếu có)."""
    if summary.prefetched_detail is not None:
        return summary.prefetched_detail

    if summary.source_kind == "connected_site" and summary.remote_site and summary.remote_id is not None:
        remote = sync_service.get_remote_detail(summary.remote_site, "product", summary.remote_id)
        desc_text = _strip_html(remote.content)
        short_text = _strip_html(remote.short_description)
        soup = BeautifulSoup(remote.content or "", "lxml")
        specs_text = core_crawler._extract_tables_and_dl(soup)
        img_urls = [im.url for im in remote.images if im.url]
        detail = CrawledProductDetail(
            title=remote.title or summary.title,
            url=remote.url or summary.url,
            description_text=desc_text,
            specs_text=specs_text,
            short_description=short_text,
            regular_price=core_crawler.normalize_price(remote.regular_price),
            sale_price=core_crawler.normalize_price(remote.sale_price),
            image_urls=img_urls,
            source_kind="connected_site",
        )
        summary.prefetched_detail = detail
        summary.regular_price = detail.regular_price or summary.regular_price
        summary.sale_price = detail.sale_price or summary.sale_price
        summary.image_count = len(detail.image_urls)
        if detail.image_urls and not summary.image_url:
            summary.image_url = detail.image_urls[0]
        return detail

    try:
        detail = core_crawler.extract_product_detail(summary.url)
    except CrawlerError as exc:
        raise ServiceError(str(exc)) from exc

    # Bù giá hoặc ảnh từ danh mục nếu trang chi tiết không có
    if not detail.regular_price and summary.regular_price:
        detail.regular_price = summary.regular_price
    if not detail.sale_price and summary.sale_price:
        detail.sale_price = summary.sale_price
    if not detail.image_urls and summary.image_url:
        detail.image_urls = [summary.image_url]

    summary.prefetched_detail = detail
    summary.image_count = len(detail.image_urls)
    if detail.image_urls and not summary.image_url:
        summary.image_url = detail.image_urls[0]
    return detail


def _build_rewrite_notes(user_notes: str, source_url: str, custom_template_used: bool) -> str:
    host = urlparse(source_url).netloc if source_url else ""
    directives = [
        "YÊU CẦU XÀO LẠI TỪ WEB NGUỒN:",
        "- Viết lại hoàn toàn câu chữ, cấu trúc đoạn và tiêu đề phụ để độc bản chuẩn SEO, không sao chép nguyên văn web nguồn.",
        "- Giữ chính xác toàn bộ thông số kỹ thuật, mã sản phẩm, kích thước, công suất từ dữ liệu nguồn.",
        f"- Xóa sạch tên shop, tên miền{f' ({host})' if host else ''}, hotline, Zalo và địa chỉ của website nguồn.",
    ]
    if user_notes and user_notes.strip():
        directives.append(f"- Ghi chú thêm từ người dùng: {user_notes.strip()}")
    if custom_template_used:
        return "\n".join(directives)
    # Mẫu mặc định đã có sẵn các nguyên tắc xào lại; chỉ cần bổ sung tên miền nguồn phải xóa + ghi chú của người dùng.
    return "\n".join(directives[3:])


def run_crawl_rewrite_batch(
    items: list[CrawledProductSummary],
    target_sites: list[str],
    *,
    template_choice: str = REWRITE_TEMPLATE_CHOICE,
    randomize: bool = True,
    price_mode: str = PRICE_KEEP,
    price_percent: float = 0.0,
    price_round_step: int = 1000,
    download_images: bool = True,
    max_images: int = 5,
    optimize_images: bool = True,
    apply_watermark: bool = True,
    auto_taxonomy: bool = True,
    user_notes: str = "",
    output_mode: str = OUTPUT_SAVE,
    post_status: str = "draft",
    schedule_start: datetime | None = None,
    post_gap_minutes: int = 30,
    site_gap_minutes: int = 0,
    progress: Progress | None = None,
) -> CrawlBatchOutcome:
    """
    Xử lý trọn gói từng sản phẩm đã chọn:
      1) Bóc tách chi tiết & ảnh từ Web A
      2) Điều chỉnh giá theo quy tắc
      3) AI xào lại nội dung cho từng Web B
      4) (Tùy chọn) AI gợi ý danh mục & tag cho từng Web B
      5) Lưu Kho bài / Đăng ngay / Hẹn giờ đăng rải

    Lỗi ở 1 sản phẩm không làm dừng cả lô.
    """
    if not items:
        raise ServiceError("Chưa chọn sản phẩm nào để xào bài.")
    if not target_sites:
        raise ServiceError("Vui lòng chọn ít nhất 1 website đích (Web B).")
    if output_mode == OUTPUT_SCHEDULE:
        if schedule_start is None:
            raise ServiceError("Vui lòng chọn giờ bắt đầu cho chế độ hẹn giờ đăng.")
        # Kiểm tra trước khi gọi AI: giờ đã qua thì cả lô viết xong cũng không đặt được lịch.
        if schedule_start <= now_vn():
            raise ServiceError(
                f"Giờ bắt đầu ({schedule_start:%d/%m/%Y %H:%M}) đã qua. Hãy chọn một giờ trong tương lai."
            )

    template_name, template_override = _resolve_template(template_choice)
    custom_template_used = template_override is None
    max_images = max(0, min(int(max_images or 0), 10))
    total = len(items)
    outcome = CrawlBatchOutcome(total_products=total)

    def _emit(ratio: float, desc: str) -> None:
        if progress:
            progress(min(1.0, max(0.0, ratio)), desc)

    with tempfile.TemporaryDirectory(prefix="wpa_crawl_", ignore_cleanup_errors=True) as tmp_root:
        for idx, summary in enumerate(items):
            base_ratio = idx / total
            span = 1.0 / total
            short_title = (summary.title or summary.url)[:38]
            _emit(base_ratio + span * 0.08, f"[{idx + 1}/{total}] Đang đọc chi tiết: {short_title}...")

            try:
                detail = fetch_product_detail(summary)
            except Exception as exc:
                logger.warning(f"Lỗi đọc chi tiết {summary.url}: {exc}")
                outcome.failed_products += 1
                outcome.rows.append(
                    CrawlBatchRow(
                        product_name=summary.title or summary.url,
                        source_url=summary.url,
                        site_name="-",
                        status="error",
                        detail=f"Lỗi đọc Web A: {exc}",
                    )
                )
                continue

            # 1) Tải ảnh sản phẩm từ Web A (nếu bật)
            local_images: list[str] = []
            if download_images and detail.image_urls and max_images > 0:
                _emit(base_ratio + span * 0.25, f"[{idx + 1}/{total}] Tải ảnh ({min(len(detail.image_urls), max_images)} ảnh)...")
                prod_img_dir = Path(tmp_root) / f"item_{idx + 1:03d}"
                local_images = core_crawler.download_product_images(
                    detail.image_urls,
                    prod_img_dir,
                    referer=detail.url,
                    max_images=max_images,
                )

            # 2) Tính giá theo cấu hình
            reg_price = adjust_price(detail.regular_price, price_mode, price_percent, price_round_step)
            sale_price = adjust_price(detail.sale_price, price_mode, price_percent, price_round_step)
            if sale_price and reg_price and int(sale_price) >= int(reg_price):
                sale_price = ""

            # 3) AI xào lại nội dung
            _emit(base_ratio + span * 0.48, f"[{idx + 1}/{total}] AI đang xào lại: {detail.title[:38]}...")
            ref_text = detail.combined_reference_text()
            ref_contents = (
                [{"url": detail.url, "content": ref_text, "max_chars": SOURCE_REFERENCE_MAX_CHARS}] if ref_text else []
            )
            effective_notes = _build_rewrite_notes(user_notes, detail.url, custom_template_used)

            try:
                articles = generation.generate_for_sites(
                    product_name=detail.title,
                    site_names=target_sites,
                    image_paths=local_images,
                    extra_urls=[],
                    user_notes=effective_notes,
                    randomize=randomize,
                    template_name=template_name,
                    reference_contents=ref_contents,
                    template_content_override=template_override,
                )
            except Exception as exc:
                logger.exception(f"Lỗi AI viết lại cho {detail.title}")
                outcome.failed_products += 1
                outcome.rows.append(
                    CrawlBatchRow(
                        product_name=detail.title,
                        source_url=detail.url,
                        site_name="-",
                        status="error",
                        detail=f"Lỗi AI xào bài: {exc}",
                        image_count=len(local_images),
                    )
                )
                continue

            # 4) Tự động gợi ý danh mục & tag (không làm fail lô nếu lỗi)
            if auto_taxonomy:
                _emit(base_ratio + span * 0.72, f"[{idx + 1}/{total}] Gợi ý danh mục & tag...")
                try:
                    taxonomy_service.autofill(articles, "product")
                except Exception as exc:
                    logger.warning(f"Bỏ qua lỗi tự động gợi ý danh mục cho {detail.title}: {exc}")

            # 5) Đầu ra: Lưu kho | Đăng ngay | Hẹn giờ
            try:
                if output_mode == OUTPUT_PUBLISH:
                    _emit(base_ratio + span * 0.85, f"[{idx + 1}/{total}] Đang đăng lên Web B...")
                    pub_results = publishing.publish_and_record(
                        articles=articles,
                        image_paths=local_images,
                        post_type="product",
                        post_status=post_status,
                        regular_price=reg_price,
                        sale_price=sale_price,
                        optimize_images=optimize_images,
                        remove_bg=False,
                        apply_watermark=apply_watermark,
                    )
                    any_ok = False
                    for r in pub_results:
                        s_name = r.get("site_name", "-")
                        if r.get("success"):
                            any_ok = True
                            st_lbl = "Công khai" if r.get("status") == "publish" else "Nháp WP"
                            warns = [w for w in (r.get("image_warning"), r.get("taxonomy_warning")) if w]
                            extra = f" · Cảnh báo: {'; '.join(warns)}" if warns else ""
                            outcome.rows.append(
                                CrawlBatchRow(
                                    product_name=detail.title,
                                    source_url=detail.url,
                                    site_name=s_name,
                                    status="published",
                                    detail=f"Đã đăng ({st_lbl}) · {r.get('uploaded_count', 0)} ảnh{extra}",
                                    post_url=r.get("post_url") or "-",
                                    image_count=len(local_images),
                                )
                            )
                        else:
                            outcome.rows.append(
                                CrawlBatchRow(
                                    product_name=detail.title,
                                    source_url=detail.url,
                                    site_name=s_name,
                                    status="error",
                                    detail=f"Lỗi đăng WP: {r.get('error', 'Không rõ')}",
                                    image_count=len(local_images),
                                )
                            )
                    if any_ok:
                        outcome.succeeded_products += 1
                    else:
                        outcome.failed_products += 1
                else:
                    # Lưu kho (dùng chung cho cả OUTPUT_SAVE và OUTPUT_SCHEDULE)
                    _emit(base_ratio + span * 0.88, f"[{idx + 1}/{total}] Đang lưu vào Kho bài...")
                    saved_res = publishing.save_drafts(
                        articles=articles,
                        image_paths=local_images,
                        post_type="product",
                        regular_price=reg_price,
                        sale_price=sale_price,
                    )
                    if saved_res.saved:
                        outcome.succeeded_products += 1
                        for s_name, pid in saved_res.saved:
                            outcome.saved_post_ids.append(pid)
                            if output_mode == OUTPUT_SAVE:
                                price_note = f" · Giá: {format_price_vnd(reg_price)}" if reg_price else ""
                                outcome.rows.append(
                                    CrawlBatchRow(
                                        product_name=detail.title,
                                        source_url=detail.url,
                                        site_name=s_name,
                                        status="saved",
                                        detail=f"Đã lưu Kho bài #{pid} · {saved_res.image_count} ảnh{price_note}",
                                        post_id=pid,
                                        image_count=saved_res.image_count,
                                    )
                                )
                    else:
                        outcome.failed_products += 1
                        outcome.rows.append(
                            CrawlBatchRow(
                                product_name=detail.title,
                                source_url=detail.url,
                                site_name="-",
                                status="error",
                                detail="Không lưu được bài vào Kho bài.",
                                image_count=len(local_images),
                            )
                        )
            except Exception as exc:
                logger.exception(f"Lỗi xuất bản/lưu cho {detail.title}")
                outcome.failed_products += 1
                outcome.rows.append(
                    CrawlBatchRow(
                        product_name=detail.title,
                        source_url=detail.url,
                        site_name="-",
                        status="error",
                        detail=f"Lỗi lưu/đăng: {exc}",
                        image_count=len(local_images),
                    )
                )

    # Nếu chế độ hẹn giờ: lên lịch rải cho toàn bộ bài vừa lưu trong lô
    if output_mode == OUTPUT_SCHEDULE and outcome.saved_post_ids and schedule_start is not None:
        _emit(0.95, f"Đang đặt lịch đăng rải cho {len(outcome.saved_post_ids)} bài...")
        try:
            sched_items = post_service.schedule_saved_batch(
                outcome.saved_post_ids,
                post_status,
                schedule_start,
                int(post_gap_minutes or 0),
                int(site_gap_minutes or 0),
            )
        except Exception as exc:
            # Bài đã viết xong và nằm trong Kho: báo rõ để người dùng hẹn giờ lại, không làm mất cả bảng kết quả.
            logger.exception("Lỗi đặt lịch cho lô crawl")
            outcome.failed_schedules = len(outcome.saved_post_ids)
            outcome.rows.append(
                CrawlBatchRow(
                    product_name=f"{len(outcome.saved_post_ids)} bài đã lưu Kho",
                    source_url="-",
                    site_name="-",
                    status="error",
                    detail=f"Chưa đặt được lịch: {exc}. Bài vẫn nằm trong Kho bài.",
                )
            )
            sched_items = []
        for si in sched_items:
            if not si.ok:
                outcome.failed_schedules += 1
            when_str = si.when.strftime("%d/%m %H:%M") if si.ok and si.when else si.detail
            outcome.rows.append(
                CrawlBatchRow(
                    product_name=si.product_name,
                    source_url="-",
                    site_name=si.site_name,
                    status="scheduled" if si.ok else "error",
                    detail=f"Hẹn đăng {when_str} (Kho #{si.post_id})" if si.ok else f"Lỗi hẹn giờ: {si.detail}",
                    post_id=si.post_id,
                )
            )

    _emit(1.0, "Hoàn tất!")
    return outcome
