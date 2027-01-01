from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import multiclip_engine as me
import viral_trends as vt


def test_rank_x_posts_sorts_by_engagement() -> None:
    payload = {
        "data": [
            {
                "id": "111",
                "author_id": "u1",
                "text": "Low engagement post about trading discipline on SPX open.",
                "public_metrics": {"like_count": 2, "retweet_count": 0, "impression_count": 100},
            },
            {
                "id": "222",
                "author_id": "u2",
                "text": "Your trading strategy isn't the problem — FOMO is killing your account.",
                "public_metrics": {"like_count": 41, "retweet_count": 5, "impression_count": 5729},
            },
        ],
        "includes": {
            "users": [
                {"id": "u1", "username": "SmallTrader"},
                {"id": "u2", "username": "RealJGBanks"},
            ]
        },
    }
    ranked = vt.rank_x_posts(payload, limit=5)
    assert len(ranked) == 2
    assert ranked[0].author_handle == "@RealJGBanks"
    assert ranked[0].score > ranked[1].score
    assert ranked[0].url == "https://x.com/i/status/222"


def test_build_and_validate_reaction_card() -> None:
    card = vt.build_reaction_card(
        source_platform="X",
        author_handle="RealJGBanks",
        claim_es="Tu estrategia no es el problema: el FOMO destruye tu cuenta.",
    )
    assert card["author_handle"] == "@RealJGBanks"
    assert "@RealJGBanks" in card["credit_line"]
    assert vt.validate_reaction_card(card) == []


def test_edit_plan_accepts_reaction_mode_and_validates_card() -> None:
    base_clip = {
        "rank": 1,
        "video_id": "Or3PKqruydQ",
        "start_s": 2800.0,
        "end_s": 2845.0,
        "render_mode": "reaction",
        "blazer_id": "blazer_04_black_slate",
        "top_panel": "spx_1m",
        "bottom_panel": "nas_1m",
        "hook_type": "reaction",
        "hook_es": "¿El FOMO destruye tu cuenta? Mira la regla de Zuri",
        "lesson_es": "Espera el cierre de vela antes de entrar para cortar el FOMO",
        "apply_tomorrow_es": "A las 9:30 espera el cierre de vela antes de ejecutar.",
        "reaction_card": {
            "source_platform": "X",
            "author_handle": "@RealJGBanks",
            "claim_es": "Tu estrategia no es el problema: el FOMO destruye tu cuenta.",
            "credit_line": "Post viral en X · @RealJGBanks",
        },
        "captions_es": [
            {"start_s": 0.0, "end_s": 4.0, "text": "Recuerda que esperamos el cierre de la vela."}
        ],
    }
    plan = {"schema_version": "1.0", "batch_id": "test-react", "language": "es", "clips": [base_clip]}
    assert me.validate_edit_plan(plan) == []

    # Missing reaction_card on render_mode="reaction" must fail validation
    bad_clip = dict(base_clip)
    bad_clip.pop("reaction_card")
    bad_plan = {"schema_version": "1.0", "batch_id": "test-react-bad", "language": "es", "clips": [bad_clip]}
    errs = me.validate_edit_plan(bad_plan)
    assert any("reaction_card" in e for e in errs)
