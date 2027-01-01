"""Tests for tracker empieza/start slugs, ONE-link publishers, and Telegram 24h follow-up."""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bot"))
sys.path.insert(0, str(ROOT / "automation"))

import click_tracker as ct  # noqa: E402
import multiclip_publish as mp  # noqa: E402
import shorts_engine as se  # noqa: E402
import welcome_funnel as wf  # noqa: E402


def test_tracker_whitelists_empieza_and_start() -> None:
    assert ct.resolve_destination("empieza") == "https://andygold777.github.io/mercado930/empieza/"
    assert ct.resolve_destination("start") == "https://andygold777.github.io/mercado930/start/"
    assert "empieza" in ct.ALLOWED_SLUGS
    assert "start" in ct.ALLOWED_SLUGS


def test_publishers_lead_with_empieza_and_start() -> None:
    clip = {
        "video_id": "X8Ryr71gCeA",
        "start_s": 100.0,
        "end_s": 146.0,
        "hook_es": "ESPERA LA CONFIRMACIÓN",
        "lesson_es": "Confirma SPX con NAS100 antes de entrar",
        "apply_tomorrow_es": "Revisa ambos índices a las 9:30 NY",
    }
    meta = mp.build_multiclip_youtube_metadata(
        clip, part_idx=1, total_parts=2, publish_date=dt.date(2027, 1, 4)
    )
    assert "https://207-246-95-46.sslip.io/go/empieza?" in meta["description"]
    assert "https://andygold777.github.io/mercado930/empieza/" in meta["description"]
    assert meta["description"].count("Solo educativo.") == 1

    fc_es = se.first_comment_text("es", utm_content="test_clip")
    fc_en = se.first_comment_text("en", utm_content="test_clip")
    assert "/go/empieza" in fc_es
    assert "/go/start" in fc_en
    assert fc_es.count("Solo educativo.") == 1
    assert fc_en.count("Educational only.") == 1


def test_telegram_start_buttons_and_24h_followup_no_spam(tmp_path: Path, monkeypatch) -> None:
    db = tmp_path / "telegram_events.sqlite"
    monkeypatch.setenv("TG_EVENTS_DB_PATH", str(db))

    step1 = wf.build_step("step_1")
    assert "3 pasos" in step1["text"]
    assert step1["text"].count("Solo educativo.") == 1
    urls = [
        btn.get("url", "")
        for row in step1["reply_markup"]["inline_keyboard"]
        for btn in row
        if btn.get("url")
    ]
    assert any("/go/empieza?" in u for u in urls)
    assert any("/go/cm?" in u for u in urls)
    assert any("/go/vglive?" in u for u in urls)
    assert any("/go/calc_es?" in u for u in urls)

    pin = wf.pinned_channel_message()
    assert "/go/empieza?" in pin["text"]
    assert pin["text"].count("Solo educativo.") == 1

    t0 = dt.datetime(2027, 1, 1, 18, 0, tzinfo=dt.timezone.utc)
    assert wf.schedule_start_followup(123456, chat_type="private", now=t0, db_path=db) is True
    assert wf.schedule_start_followup(123456, chat_type="private", now=t0, db_path=db) is False
    assert wf.schedule_start_followup(-100999, chat_type="channel", now=t0, db_path=db) is False
    assert wf.schedule_start_followup(777, chat_type="group", now=t0, db_path=db) is False

    sent_payloads = []
    monkeypatch.setattr(wf, "send_payload", lambda cid, payload, token=None: sent_payloads.append((cid, payload)))
    assert wf.process_due_followups("tok", now=t0 + dt.timedelta(hours=12), db_path=db) == 0
    assert sent_payloads == []

    assert wf.process_due_followups("tok", now=t0 + dt.timedelta(hours=24, minutes=1), db_path=db) == 1
    assert len(sent_payloads) == 1
    assert sent_payloads[0][0] == 123456
    assert sent_payloads[0][1]["text"].count("Solo educativo.") == 1

    assert wf.process_due_followups("tok", now=t0 + dt.timedelta(hours=48), db_path=db) == 0
    assert len(sent_payloads) == 1
