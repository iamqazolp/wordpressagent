"""Chống chạy trùng khi bấm đúp nút đăng, và lưu form trước khi đẩy bài lên WordPress."""
from types import SimpleNamespace

import gradio as gr
import pytest

from services.errors import ServiceError
from ui import common, tab_history


@pytest.fixture(autouse=True)
def _clean_guard(monkeypatch):
    monkeypatch.setattr(common, "_busy", {})
    monkeypatch.setattr(common, "_finished", {})


def _req(session: str):
    return SimpleNamespace(session_hash=session)


def test_second_click_is_rejected_while_running_and_right_after(monkeypatch):
    clock = {"t": 100.0}
    monkeypatch.setattr(common.time, "monotonic", lambda: clock["t"])
    begin = common.begin_exclusive("publish", "Đang đăng...", "msg")
    end = common.end_exclusive("publish", "Đăng")

    msg, btn = begin(_req("s1"))
    assert msg == "msg" and btn["interactive"] is False and btn["value"] == "Đang đăng..."
    with pytest.raises(gr.Error):
        begin(_req("s1"))

    assert end(_req("s1"))["interactive"] is True
    with pytest.raises(gr.Error):       # cú bấm muộn ngay khi nút vừa mở lại
        begin(_req("s1"))
    clock["t"] += common._COOLDOWN_SECONDS + 0.1
    begin(_req("s1"))                   # chủ động đăng lại thì vẫn được


def test_guard_is_per_session_and_per_action():
    common.begin_exclusive("publish", "x")(_req("s1"))
    common.begin_exclusive("publish", "x")(_req("s2"))
    common.begin_exclusive("crawl", "x")(_req("s1"))


def test_stale_flag_expires(monkeypatch):
    clock = {"t": 0.0}
    monkeypatch.setattr(common.time, "monotonic", lambda: clock["t"])
    assert common.try_begin("publish", _req("s1"))
    clock["t"] += common._BUSY_TTL_SECONDS + 1
    assert common.try_begin("publish", _req("s1"))


_FORM = ("Tiêu đề mới", "ngắn", "100", "", "<p>mới</p>", None, None, "slug", "sku", "")


def test_push_saves_form_first(monkeypatch):
    order = []
    monkeypatch.setattr(tab_history, "_call_save_post", lambda pid, title, *a, **k: order.append(("save", pid, title)))
    monkeypatch.setattr(tab_history, "on_push_history_post", lambda choice, force, *f: order.append(("push", force)) or ("ok",) * 7)
    res = tab_history.on_save_and_push_history_post(False, "## Bài viết #12: **X**", "#12 - X (Shop) [Đã đăng]", *_FORM)
    assert order == [("save", 12, "Tiêu đề mới"), ("push", False)] and len(res) == 7


def test_push_stops_when_save_fails_or_form_not_loaded(monkeypatch):
    pushed = []
    monkeypatch.setattr(tab_history, "on_push_history_post", lambda *a: pushed.append(a))

    def boom(*_a, **_k):
        raise ServiceError("Tiêu đề trống")

    monkeypatch.setattr(tab_history, "_call_save_post", boom)
    res = tab_history.on_save_and_push_history_post(False, "## Bài viết #12: **X**", "#12 - X", *_FORM)
    assert "Tiêu đề trống" in res[0] and len(res) == 7
    # Form còn hiện bài #11 trong khi đã chọn #12: không được ghi nội dung #11 đè lên #12
    res = tab_history.on_save_and_push_history_post(False, "## Bài viết #11: **Y**", "#12 - X", *_FORM)
    assert "đang được tải" in res[0] and not pushed
