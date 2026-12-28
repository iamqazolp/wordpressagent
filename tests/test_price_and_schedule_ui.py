"""Giá hiển thị dễ đọc nhưng lưu đúng số, và thẻ "Lịch đang chọn" ở tab Hẹn đăng."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from core.wp_client import _clean_price
from services import schedules as sched_svc
from ui import tab_create, tab_history, tab_remote, tab_scheduler
from ui.common import format_price_input, parse_price_input


@pytest.mark.parametrize("raw, clean", [
    ("1250000", "1250000"),
    ("1250000.00", "1250000"),      # WooCommerce trả phần thập phân: trước đây thành 125000000
    ("1250000.0", "1250000"),
    ("1.250.000,00", "1250000"),
    ("1,250,000.00", "1250000"),
    ("1.250.000₫", "1250000"),
    ("1,250,000 VND", "1250000"),
    ("1.250", "1250"),
    ("19.99", "19.99"),
    ("", ""),
    ("Liên hệ", ""),
])
def test_clean_price_never_multiplies(raw, clean):
    assert _clean_price(raw) == clean


@pytest.mark.parametrize("raw, shown, sent", [
    ("4500000", "4.500.000", "4500000"),
    ("4500000.00", "4.500.000", "4500000"),
    ("990", "990", "990"),
    ("19.99", "19.99", "19.99"),
    ("", "", ""),
    (None, "", ""),
])
def test_price_input_round_trip(raw, shown, sent):
    assert format_price_input(raw) == shown
    assert parse_price_input(shown) == sent


def test_saving_forms_sends_plain_digits():
    with patch.object(tab_history.post_service, "save_post_edits") as save:
        tab_history._call_save_post(1, "T", "", "4.500.000", "3.890.000", "<p>x</p>", None)
    assert save.call_args.args[3:5] == ("4500000", "3890000")

    detail = SimpleNamespace(id=9)
    with patch.object(tab_remote.sync_service, "update_remote_item", side_effect=RuntimeError("stop")) as upd:
        tab_remote.on_save_remote_item("A", "product", detail, "T", "publish", "4.500.000", "", "", "", "", "")
    assert upd.call_args.kwargs["regular_price"] == "4500000"
    assert upd.call_args.kwargs["sale_price"] == ""

    with patch.object(tab_create.publishing_service, "save_drafts", side_effect=RuntimeError("stop")) as drafts:
        tab_create.save_draft_articles_ui({"A": {}}, None, "Sản phẩm", "4.500.000", "3.890.000")
    assert drafts.call_args.args[3:5] == ("4500000", "3890000")


def _job(job_id, status="pending", name="Đèn <b>A</b>"):
    return sched_svc.JobRow(job_id, name, "Shop A", "-", "05/01/2027 08:00", sched_svc.STATUS_LABELS[status], "-", "-")


def test_selected_job_card_and_buttons():
    jobs = [_job(1), _job(2, "completed")]
    with patch.object(tab_scheduler.sched_svc, "list_jobs", return_value=jobs):
        jid, card, cancel, delete, confirm = tab_scheduler.selection_updates("1")
        assert jid == "1" and "05/01/2027 08:00" in card and "<b>A</b>" not in card
        assert cancel["interactive"] is True and delete["interactive"] is True
        # Đổi dòng luôn đóng câu hỏi xác nhận của lịch trước đó, tránh xóa nhầm
        assert confirm["visible"] is False
        # Lịch đã chạy xong: xóa được, không hủy được
        _, _, cancel, delete, _ = tab_scheduler.selection_updates("2")
        assert cancel["interactive"] is False and delete["interactive"] is True
        # Lịch vừa bị xóa: bỏ chọn
        jid, card, cancel, delete, _ = tab_scheduler.selection_updates("99")
        assert jid == "" and "Chưa chọn lịch nào" in card
        assert cancel["interactive"] is False and delete["interactive"] is False
