from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import community_comments as cc


def test_curated_channels_count_and_shape() -> None:
    assert 10 <= len(cc.CURATED_CHANNELS) <= 15
    ids = [c["channel_id"] for c in cc.CURATED_CHANNELS]
    assert len(ids) == len(set(ids))
    for c in cc.CURATED_CHANNELS:
        assert c["channel_id"].startswith("UC")
        assert c["subscribers"] >= 100_000


def test_validate_comment_blocks_links_promo_and_promises() -> None:
    assert cc.validate_comment_text(
        "Buen análisis sobre volatilidad en índices. Esperar el cierre completo de la vela antes de entrar y fijar el riesgo máximo de antemano evita muchísimas trampas."
    ) == []
    assert "contains_link_or_handle" in cc.validate_comment_text(
        "Muy buen video, visita https://ejemplo.com para más reglas de trading y análisis diario."
    )
    assert "contains_self_promotion" in cc.validate_comment_text(
        "Excelente video, suscríbete a mi canal para ver más clips de trading cada mañana."
    )
    assert "contains_profit_promise_or_rpg" in cc.validate_comment_text(
        "Con esta técnica tienes ganancias garantizadas y cero riesgo en la apertura de mercado."
    )


def test_select_eligible_enforces_daily_cap_cooldown_and_recency() -> None:
    now = dt.datetime(2027, 1, 1, 18, 0, tzinfo=dt.timezone.utc)
    videos = [
        {"video_id": "v1", "channel_id": "UC_A", "title": "Crisis 2027", "published_at": "2027-01-01T17:45:00+00:00"},
        {"video_id": "v2", "channel_id": "UC_B", "title": "Prop firms", "published_at": "2027-01-01T17:50:00+00:00"},
        {"video_id": "v3", "channel_id": "UC_C", "title": "Wall Street hoy", "published_at": "2027-01-01T17:40:00+00:00"},
        {"video_id": "v4", "channel_id": "UC_D", "title": "Bitcoin hoy", "published_at": "2027-01-01T17:55:00+00:00"},
        {"video_id": "v_old", "channel_id": "UC_E", "title": "Viejo", "published_at": "2027-01-01T15:00:00+00:00"},
    ]
    ledger = {
        "days": {},
        "channel_last_commented": {
            "UC_B": "2026-12-30T12:00:00+00:00",  # within 7-day cooldown -> skip
        },
        "commented_videos": {},
    }
    picked = cc.select_eligible_videos(videos, ledger, now=now, max_age_minutes=35, max_per_day=3)
    assert [v["video_id"] for v in picked] == ["v4", "v1", "v3"]


def test_kill_switch_blocks_execution(tmp_path: Path) -> None:
    ledger_p = tmp_path / "ledger.json"
    cc.save_ledger({"kill_switch": True, "days": {}, "channel_last_commented": {}, "commented_videos": {}}, ledger_p)
    res = cc.run_cycle(dry_run=True, ledger_path=ledger_p)
    assert res["status"] == "kill_switch_active"
    assert res["actions"] == []


def test_generate_value_comment_is_unique_and_compliant() -> None:
    used: set[str] = set()
    vids = [
        {"video_id": "a1", "title": "¿Aguantarías una caída del 70%?", "description": "Análisis de caídas y riesgo"},
        {"video_id": "a2", "title": "Wall Street se tira a la piscina", "description": "Bolsa y apertura"},
        {"video_id": "a3", "title": "Después de esto ya no confío en las PROP FIRMS", "description": "Futuros y fondeo"},
    ]
    comments = []
    for v in vids:
        txt, key = cc.generate_value_comment(v, used_hashes=used)
        assert cc.validate_comment_text(txt) == []
        h = cc.text_hash(txt)
        assert h not in used
        used.add(h)
        comments.append(txt)
    assert len(set(comments)) == 3


def test_offtopic_geopolitics_video_is_skipped() -> None:
    assert cc.is_trading_or_markets_video({"title": "Wall Street se tira a la piscina en la bolsa", "description": ""}) is True
    assert cc.is_trading_or_markets_video({"title": "Armesilla alerta sobre el plan de Trump en La Habana", "description": ""}) is False
