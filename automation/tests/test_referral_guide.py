from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bot"))
sys.path.insert(0, str(ROOT / "automation"))

import multiclip_publish as mp
import referral_guide as rg
import welcome_funnel as wf


@pytest.fixture
def tg(tmp_path, monkeypatch):
    db = tmp_path / "referral_test.sqlite"
    monkeypatch.setenv("TG_EVENTS_DB_PATH", str(db))
    state = {"db": db, "calls": [], "messages": [], "docs": [], "members": set(), "admin": True, "fail_doc": False}

    def api(method, payload, token=None):
        state["calls"].append((method, payload))
        if method == "getMe":
            return {"ok": True, "result": {"id": 1}}
        if method == "getChatMember":
            uid = payload["user_id"]
            if uid == 1:
                if state["admin"]:
                    return {"ok": True, "result": {"status": "administrator", "can_invite_users": True}}
                return {"ok": True, "result": {"status": "member"}}
            return {"ok": True, "result": {"status": "member" if uid in state["members"] else "left"}}
        if method == "createChatInviteLink":
            return {"ok": True, "result": {"invite_link": "https://t.me/+test_" + payload["name"], "name": payload["name"]}}
        if method == "sendMessage":
            state["messages"].append(payload)
        return {"ok": True, "result": True}

    def doc(chat_id, token=None):
        if state["fail_doc"]:
            raise RuntimeError("temporary failure")
        assert rg.PDF_PATH.read_bytes().startswith(b"%PDF")
        state["docs"].append(chat_id)
        return {"ok": True}

    monkeypatch.setattr(wf, "telegram_api", api)
    monkeypatch.setattr(rg, "send_document", doc)
    return state


def msg(uid, text):
    return {"message": {"chat": {"id": uid, "type": "private"}, "from": {"id": uid, "is_bot": False}, "text": text}}


def join(uid, link=None, *, old="left", new="member", bot=False, chat_id=rg.CHANNEL_ID):
    user = {"id": uid, "is_bot": bot}
    change = {
        "chat": {"id": chat_id, "type": "channel"},
        "from": user,
        "old_chat_member": {"status": old, "user": user},
        "new_chat_member": {"status": new, "user": user},
    }
    if link:
        change["invite_link"] = {"invite_link": link}
    return {"chat_member": change}


def rows(tg, sql):
    with sqlite3.connect(tg["db"]) as c:
        return c.execute(sql).fetchall()


def test_start_button_and_reusable_personal_link(tg):
    wf.handle_update(msg(100, "/start"), token="test")
    assert len(tg["messages"]) == 1
    buttons = [b for row in tg["messages"][0]["reply_markup"]["inline_keyboard"] for b in row]
    assert any(b.get("callback_data") == rg.GUIDE_CALLBACK for b in buttons)

    wf.handle_update({"callback_query": {
        "id": "cb1", "data": rg.GUIDE_CALLBACK, "from": {"id": 100},
        "message": {"chat": {"id": 100, "type": "private"}},
    }}, token="test")
    wf.handle_update(msg(100, "/guia"), token="test")
    wf.handle_update(msg(101, "/start guia"), token="test")
    created = [p for m, p in tg["calls"] if m == "createChatInviteLink"]
    assert created == [
        {"chat_id": "@mercado930", "name": "ref_100"},
        {"chat_id": "@mercado930", "name": "ref_101"},
    ]
    assert len(tg["messages"]) == 4
    assert not tg["docs"]


def test_join_unlocks_pdf_once_and_status(tg):
    wf.handle_update(msg(100, "/guia"), token="test")
    link = rg.get_link(100)["invite_link"]
    wf.handle_update(msg(100, "/mireferido"), token="test")
    assert "invitadas: 0" in tg["messages"][-1]["text"]
    assert not tg["docs"]

    wf.handle_update(join(200, link), token="test")
    assert tg["docs"] == [100]
    wf.handle_update(join(200, link), token="test")
    wf.handle_update(join(200, old="member", new="left"), token="test")
    wf.handle_update(join(200, link), token="test")
    wf.handle_update(join(201, link), token="test")
    assert tg["docs"] == [100]
    assert rows(tg, "SELECT joined_user_id, referrer_user_id, source FROM referrals ORDER BY joined_user_id") == [
        (200, 100, "invite_link"), (201, 100, "invite_link")
    ]
    wf.handle_update(msg(100, "/mireferido"), token="test")
    assert "invitadas: 2" in tg["messages"][-1]["text"]
    # The invited person can participate in the same way.
    wf.handle_update(msg(200, "/guia"), token="test")
    assert rg.get_link(200)["invite_link"]


def test_invalid_joins_do_not_unlock(tg):
    wf.handle_update(msg(100, "/guia"), token="test")
    link = rg.get_link(100)["invite_link"]
    before = len(tg["messages"])
    wf.handle_update(join(100, link), token="test")
    wf.handle_update(join(300, link, bot=True), token="test")
    wf.handle_update(join(301, link, chat_id=-1001), token="test")
    wf.handle_update(join(302), token="test")  # joined publicly: no spam
    wf.handle_update(join(302, old="member", new="left"), token="test")
    wf.handle_update(join(302, link), token="test")  # returning member is not new
    wf.handle_update(join(303, link, old="member", new="administrator"), token="test")
    assert tg["docs"] == []
    assert rows(tg, "SELECT * FROM referrals") == []
    assert len(tg["messages"]) == before


def test_fallback_if_bot_cannot_create_invite(tg):
    tg["admin"] = False
    wf.handle_update(msg(100, "/guia"), token="test")
    row = rg.get_link(100)
    assert row["invite_link"] is None
    code = row["fallback_code"]
    assert f"start=ref_{code}" in tg["messages"][-1]["text"]

    tg["members"].add(401)
    wf.handle_update(msg(401, f"/start ref_{code}"), token="test")
    assert rows(tg, "SELECT * FROM referral_pending") == []

    before = len(tg["messages"])
    wf.handle_update(msg(400, f"/start ref_{code}"), token="test")
    assert len(tg["messages"]) == before + 1
    assert not tg["docs"]  # opening the bot alone does not unlock
    wf.handle_update(join(400), token="test")
    assert tg["docs"] == [100]
    assert rows(tg, "SELECT source FROM referrals") == [("bot_fallback",)]


def test_failed_delivery_retries_once(tg):
    wf.handle_update(msg(100, "/guia"), token="test")
    tg["fail_doc"] = True
    wf.handle_update(join(200, rg.get_link(100)["invite_link"]), token="test")
    assert rg.get_link(100)["delivery_status"] == "failed"
    tg["fail_doc"] = False
    assert rg.retry_pending("test") == 1
    assert rg.retry_pending("test") == 0
    assert tg["docs"] == [100]


def test_group_and_dry_run_do_not_create_links(tg):
    wf.handle_update({"message": {
        "chat": {"id": -50, "type": "group"}, "from": {"id": 100}, "text": "/guia"
    }}, token="test")
    assert "start=guia" in json.dumps(tg["messages"][-1])
    assert wf.handle_update(msg(100, "/guia"), token="test", dry_run=True)["kind"] == "guia"
    assert not [m for m, _ in tg["calls"] if m == "createChatInviteLink"]


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_polling_subscribes_to_chat_members(monkeypatch):
    captured = []

    def open_url(req, timeout=0):
        captured.append(req.full_url)
        return Response(b'{"ok":true,"result":[]}')

    monkeypatch.setattr(wf.urllib.request, "urlopen", open_url)
    wf.get_updates(None, "test", timeout=1)
    from urllib.parse import parse_qs, urlparse
    allowed = json.loads(parse_qs(urlparse(captured[0]).query)["allowed_updates"][0])
    assert "chat_member" in allowed and "message" in allowed and "callback_query" in allowed


def test_document_upload_is_multipart(monkeypatch):
    captured = []

    def open_url(req, timeout=0):
        captured.append(req)
        return Response(b'{"ok":true,"result":{"message_id":1}}')

    monkeypatch.setattr(rg.urllib.request, "urlopen", open_url)
    rg.send_document(100, token="test")
    req = captured[0]
    assert req.full_url.endswith("/sendDocument")
    assert req.get_header("Content-type").startswith("multipart/form-data")
    assert b"%PDF" in req.data
    assert rg.CAPTION.count("Solo educativo.") == 1


def test_mentions_in_pinned_message_landing_and_daily_description():
    phrase = "Guía gratis: las 5 reglas de Zuri, en el Telegram del perfil"
    pin = json.dumps(wf.pinned_channel_message(), ensure_ascii=False)
    assert "start=guia" in pin
    assert phrase in (ROOT / "site/empieza/index.html").read_text()
    clip = {"video_id": "X8Ryr71gCeA", "start_s": 100.0, "end_s": 140.0,
            "lesson_es": "Espera la confirmación", "apply_tomorrow_es": "Practica la paciencia"}
    meta = mp.build_multiclip_youtube_metadata(clip, part_idx=1, total_parts=1, publish_date=dt.date(2027, 1, 4))
    assert meta["description"].count(phrase) == 1
    assert meta["description"].count("Solo educativo.") == 1
