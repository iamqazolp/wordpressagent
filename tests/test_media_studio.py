from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from db import crud
from services import images as images_service
from services import media_studio
from services.errors import ServiceError
from services.media_studio import (
    RESIZE_PRESETS,
    STUDIO_DIR,
    EditParams,
    EditResult,
    RemoteMediaItem,
    batch_replace_wp_media,
    build_wp_plugin_zip,
    check_wp_replace_plugin,
    download_wp_media,
    edit_image,
    edit_image_batch,
    get_upscale_engine_name,
    is_ai_upscaler_ready,
    is_rembg_ready,
    list_wp_media,
    lookup_wp_media_by_url,
    make_detail_comparison,
    replace_all_post_images,
    replace_post_image,
    replace_wp_media_in_place,
    restore_wp_media_backup,
)


def _seed_site(mem_db, name="ShopDemo", watermark_path=""):
    db = mem_db()
    try:
        site = crud.create_site(
            db,
            name=name,
            url="https://shopdemo.test",
            client_key="ck_demo",
            client_secret="cs_demo",
            wp_user="admin",
            wp_app_password="secret",
            watermark_path=watermark_path,
            watermark_position="bottom-right",
            watermark_opacity=0.7,
        )
        return site.id
    finally:
        db.close()


def _create_img(path: Path, size=(120, 90), fmt="JPEG") -> Path:
    im = Image.new("RGB", size, (100, 140, 200))
    im.save(path, format=fmt)
    return path


def test_contract_exports():
    assert isinstance(STUDIO_DIR, Path)
    assert isinstance(RESIZE_PRESETS, dict)
    assert isinstance(get_upscale_engine_name(), str)
    assert isinstance(is_rembg_ready(), bool)
    assert isinstance(is_ai_upscaler_ready(), bool)
    p = EditParams()
    assert p.resize_preset == "keep"
    assert p.fit_mode == "contain_pad"
    assert p.pad_color == "white"
    assert p.ai_mode == "off"
    assert p.sharpness == 0.0
    assert p.output_format == "keep"
    assert p.quality == 82


def test_edit_image_and_batch_with_watermark(tmp_path, mem_db):
    logo = tmp_path / "logo.png"
    Image.new("RGBA", (40, 20), (255, 0, 0, 220)).save(logo, format="PNG")
    _seed_site(mem_db, name="ShopWM", watermark_path=str(logo))

    img1 = _create_img(tmp_path / "a.jpg", (200, 150), "JPEG")
    img2 = _create_img(tmp_path / "b.png", (180, 120), "PNG")

    res = edit_image(
        str(img1),
        EditParams(resize_preset="800x800", watermark_site="ShopWM", sharpness=0.5),
    )
    assert isinstance(res, EditResult)
    assert res.success and (res.new_width, res.new_height) == (800, 800)
    assert Path(res.output_path).suffix == ".jpg"

    batch = edit_image_batch([str(img1), str(img2)], EditParams(ai_mode="upscale_2x"))
    assert len(batch) == 2
    assert all(r.success for r in batch)
    assert (batch[0].new_width, batch[0].new_height) == (400, 300)
    assert (batch[1].new_width, batch[1].new_height) == (360, 240)
    expected_engine = "Real-ESRGAN AI" if is_ai_upscaler_ready() else "Tiêu chuẩn"
    assert batch[0].upscale_engine == expected_engine
    assert Path(batch[0].output_path).suffix == ".jpg"
    assert Path(batch[1].output_path).suffix == ".png"


def test_make_detail_comparison_service(tmp_path, monkeypatch):
    monkeypatch.setattr(media_studio, "STUDIO_DIR", tmp_path / "studio")
    orig = _create_img(tmp_path / "orig.jpg", (160, 120), "JPEG")
    edited = _create_img(tmp_path / "edited.jpg", (640, 480), "JPEG")

    c1, c2 = make_detail_comparison(orig, edited, crop_size=240)
    assert Path(c1).is_file() and Path(c2).is_file()
    with Image.open(c1) as im1, Image.open(c2) as im2:
        assert im1.size == (640, 480)
        assert im2.size == (640, 480)

    with pytest.raises(ServiceError):
        make_detail_comparison(tmp_path / "missing.jpg", edited)


def test_replace_post_image_and_replace_all_post_images(tmp_path, mem_db, monkeypatch):
    post_imgs_dir = tmp_path / "post_images"
    monkeypatch.setattr(images_service, "POST_IMAGES_DIR", post_imgs_dir)

    site_id = _seed_site(mem_db, name="ShopRepo")
    img1 = _create_img(tmp_path / "p1.jpg", (120, 90), "JPEG")
    img2 = _create_img(tmp_path / "p2.jpg", (120, 90), "JPEG")
    edited1 = _create_img(tmp_path / "p1_ai.jpg", (240, 180), "JPEG")
    edited2 = _create_img(tmp_path / "p2_ai.jpg", (240, 180), "JPEG")

    db = mem_db()
    try:
        post = crud.create_post_history(
            db,
            site_id=site_id,
            product_name="Quat cong nghiep",
            title="Quat cong nghiep",
            image_paths_json=json.dumps([str(img1), str(img2)]),
        )
        post_id = post.id
    finally:
        db.close()

    # Thay 1 anh tai vi tri 0
    updated_list = replace_post_image(post_id, 0, str(edited1))
    assert len(updated_list) == 2
    assert Path(updated_list[0]).is_file()
    assert Path(updated_list[0]).is_relative_to(post_imgs_dir)
    assert updated_list[1] == str(img2)

    # Kiem tra DB da luu dung
    db = mem_db()
    try:
        reloaded = crud.get_post_history_by_id(db, post_id)
        assert json.loads(reloaded.image_paths_json) == updated_list
    finally:
        db.close()

    # Thay toan bo anh bai viet
    all_updated = replace_all_post_images(post_id, [str(edited1), str(edited2)])
    assert len(all_updated) == 2
    assert all(Path(p).is_relative_to(post_imgs_dir) and Path(p).is_file() for p in all_updated)

    # Bao loi ro rang khi sai vi tri / sai ID / thieu file
    with pytest.raises(ServiceError):
        replace_post_image(post_id, 5, str(edited1))
    with pytest.raises(ServiceError):
        replace_post_image(999999, 0, str(edited1))
    with pytest.raises(ServiceError):
        replace_post_image(post_id, 0, str(tmp_path / "nope.jpg"))


def test_wp_media_service_operations(tmp_path, mem_db, monkeypatch):
    _seed_site(mem_db, name="ShopDemo")

    monkeypatch.setattr(
        media_studio.wp_media,
        "list_media",
        lambda cfg, search="", page=1, per_page=20: (
            [
                {
                    "id": 11,
                    "title": "Anh 1",
                    "url": "https://shopdemo.test/wp-content/uploads/2026/02/a.jpg",
                    "filename": "a.jpg",
                    "mime_type": "image/jpeg",
                    "width": 800,
                    "height": 600,
                    "file_size": 45000,
                    "date": "2026-02-01",
                }
            ],
            1,
        ),
    )
    items, total = list_wp_media("ShopDemo", search="Anh")
    assert total == 1
    assert isinstance(items[0], RemoteMediaItem)
    assert items[0].id == 11 and items[0].filename == "a.jpg"

    monkeypatch.setattr(
        media_studio.wp_media,
        "find_media_by_url",
        lambda cfg, url: {
            "id": 12,
            "title": "Anh 2",
            "url": url,
            "filename": "b.png",
            "mime_type": "image/png",
            "width": 500,
            "height": 500,
            "file_size": 30000,
            "date": "2026-02-02",
        },
    )
    found = lookup_wp_media_by_url("ShopDemo", "https://shopdemo.test/wp-content/uploads/b.png")
    assert found.id == 12 and found.filename == "b.png"

    monkeypatch.setattr(
        media_studio.wp_media,
        "check_replace_plugin_health",
        lambda cfg: {"installed": True, "version": "1.0.0", "message": "Sẵn sàng"},
    )
    health = check_wp_replace_plugin("ShopDemo")
    assert health["installed"] is True

    monkeypatch.setattr(
        media_studio.wp_media,
        "restore_media_backup",
        lambda cfg, mid: {"ok": True, "id": mid, "url": "https://shopdemo.test/b.png"},
    )
    restored = restore_wp_media_backup("ShopDemo", 12)
    assert restored["ok"] is True

    with pytest.raises(ServiceError):
        list_wp_media("KhongTonTai")


def test_replace_wp_media_preserves_extension_and_verifies_url(tmp_path, mem_db, monkeypatch):
    _seed_site(mem_db, name="ShopDemo")

    # Edited file is .webp, but original WordPress URL is .jpg -> must auto-convert to .jpg before upload!
    edited_webp = _create_img(tmp_path / "edited.webp", (200, 200), "WEBP")
    uploaded_exts = []

    def fake_replace(cfg, media_id, file_path):
        p = Path(file_path)
        uploaded_exts.append(p.suffix.lower())
        assert p.is_file()
        with Image.open(p) as im:
            assert im.format == "JPEG"
        return {
            "ok": True,
            "id": media_id,
            "url": "https://shopdemo.test/wp-content/uploads/2026/02/product.jpg",
        }

    monkeypatch.setattr(media_studio.wp_media, "replace_media_in_place", fake_replace)

    res = replace_wp_media_in_place(
        site_name="ShopDemo",
        media_id=99,
        edited_file_path=str(edited_webp),
        original_url="https://shopdemo.test/wp-content/uploads/2026/02/product.jpg?ver=2",
    )
    assert res["ok"] is True
    assert res["url_preserved"] is True
    assert uploaded_exts == [".jpg"]

    # Neu WP tra ve URL khac -> PHAI raise ServiceError
    monkeypatch.setattr(
        media_studio.wp_media,
        "replace_media_in_place",
        lambda cfg, mid, path: {
            "ok": True,
            "id": mid,
            "url": "https://shopdemo.test/wp-content/uploads/2026/02/product-1.jpg",
        },
    )
    with pytest.raises(ServiceError, match="URL"):
        replace_wp_media_in_place(
            site_name="ShopDemo",
            media_id=99,
            edited_file_path=str(edited_webp),
            original_url="https://shopdemo.test/wp-content/uploads/2026/02/product.jpg",
        )


def test_batch_replace_wp_media_isolates_errors(tmp_path, mem_db, monkeypatch):
    _seed_site(mem_db, name="ShopDemo")

    good_file = _create_img(tmp_path / "ok.jpg", (100, 100), "JPEG")

    def fake_download(cfg, url, dest_dir):
        if "bad" in url:
            raise RuntimeError("404 not found")
        return good_file

    monkeypatch.setattr(media_studio.wp_media, "download_media", fake_download)
    monkeypatch.setattr(
        media_studio.wp_media,
        "replace_media_in_place",
        lambda cfg, mid, path: {"ok": True, "id": mid, "url": "https://shopdemo.test/wp-content/uploads/ok.jpg"},
    )

    items = [
        RemoteMediaItem(1, "OK", "https://shopdemo.test/wp-content/uploads/ok.jpg", "ok.jpg", "image/jpeg", 100, 100, 1000, ""),
        RemoteMediaItem(2, "Bad", "https://shopdemo.test/wp-content/uploads/bad.jpg", "bad.jpg", "image/jpeg", 100, 100, 1000, ""),
    ]
    results = batch_replace_wp_media("ShopDemo", items, EditParams(ai_mode="upscale_2x"))
    assert len(results) == 2
    assert results[0]["success"] is True and results[0]["width"] == 200 and results[0]["url_preserved"] is True
    assert results[1]["success"] is False and "404" in results[1]["message"]


def test_build_wp_plugin_zip():
    zip_path = Path(build_wp_plugin_zip())
    assert zip_path.is_file()
    assert zip_path.name == "wpa-media-replace.zip"
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert "wpa-media-replace/wpa-media-replace.php" in names
        assert "wpa-media-replace/README.txt" in names


def test_zero_emojis_in_backend_media_modules():
    root = Path(__file__).resolve().parent.parent
    emoji_re = re.compile(
        "["
        "\U0001F300-\U0001FAFF"
        "\U00002600-\U000027BF"
        "\U00002300-\U000023FF"
        "]"
    )
    for rel in (
        "core/ai_upscaler.py",
        "core/image_enhancer.py",
        "core/wp_media.py",
        "services/media_studio.py",
        "wp-plugin/wpa-media-replace/wpa-media-replace.php",
    ):
        text = (root / rel).read_text(encoding="utf-8")
        found = emoji_re.findall(text)
        assert not found, f"{rel} chua emoji: {found}"
