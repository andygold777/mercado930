"""v12 Higgsfield B-roll library (16 clips) and daily hook/risk/outro rotation."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import v9_highlights as v9
import v12_mrbeast_cut as v12

HF_DIR = Path(__file__).resolve().parent.parent / "assets" / "broll_higgsfield"

EXPECTED_HF_CLIPS = (
    "hf_ny_open_wallstreet.mp4",
    "hf_trader_charts_focus.mp4",
    "hf_watch_930_discipline.mp4",
    "hf_candlestick_momentum.mp4",
    "hf_nyse_manhattan_dawn.mp4",
    "hf_market_pulse_breakout.mp4",
    "hf_risk_discipline_desk.mp4",
    "hf_dual_screen_orderflow.mp4",
    "hf_nyse_atrium_gold.mp4",
    "hf_rain_penthouse_skyline.mp4",
    "hf_precision_chronometer_gears.mp4",
    "hf_liquidity_wave_obsidian.mp4",
    "hf_morning_desk_sunlight.mp4",
    "hf_morning_coffee_journal.mp4",
    "hf_bright_glass_trading_loft.mp4",
    "hf_ny_morning_blue_sky.mp4",
)


def _pool_from_names(names: tuple[str, ...] | list[str]) -> list[Path]:
    return [Path(f"/tmp/{name}") for name in names]


def test_sixteen_higgsfield_clips_exist_and_are_listed() -> None:
    on_disk = sorted(p.name for p in HF_DIR.glob("hf_*.mp4") if p.stat().st_size > 10_000)
    assert on_disk == sorted(EXPECTED_HF_CLIPS)
    listed = v9.list_higgsfield_brolls()
    listed_names = [p.name for p in listed]
    assert len(listed_names) == 16
    assert set(listed_names) == set(EXPECTED_HF_CLIPS)
    for name in EXPECTED_HF_CLIPS:
        path = HF_DIR / name
        assert path.exists(), f"missing {name}"
        assert path.stat().st_size > 10_000


def test_pick_v12_brolls_prioritizes_morning_open_clips_for_hook() -> None:
    pool = v9.list_higgsfield_brolls()
    morning = set(v12.V12_HOOK_MORNING_BROLLS)
    for day in range(1, 15):
        hook, risk, outro = v12.pick_v12_brolls(pool, f"2026-12-{day:02d}|Or3PKqruydQ|es|v12")
        assert hook.name in morning, f"hook {hook.name} is not a morning/open clip"
        assert {hook.name, risk.name, outro.name} <= set(EXPECTED_HF_CLIPS)


def test_hook_risk_outro_are_always_three_distinct_clips() -> None:
    pool = v9.list_higgsfield_brolls()
    assert len(pool) >= 3
    for day in range(1, 21):
        hook, risk, outro = v12.pick_v12_brolls(pool, f"seed-day-{day}")
        names = [hook.name, risk.name, outro.name]
        assert len(set(names)) == 3, f"expected 3 distinct clips, got {names}"


def test_daily_seeds_rotate_across_the_full_sixteen_clip_pool() -> None:
    pool = v9.list_higgsfield_brolls()
    seen: set[str] = set()
    hooks: set[str] = set()
    for day in range(1, 32):
        hook, risk, outro = v12.pick_v12_brolls(pool, f"2026-12-{day:02d}|daily|v12")
        seen.update((hook.name, risk.name, outro.name))
        hooks.add(hook.name)
    assert len(hooks) >= 3, f"hook rotation too narrow: {sorted(hooks)}"
    assert len(seen) >= 8, f"daily rotation used too few of the 16-clip pool: {sorted(seen)}"
    assert seen <= set(EXPECTED_HF_CLIPS)


def test_shared_ledger_prevents_consecutive_day_repeats() -> None:
    pool = v9.list_higgsfield_brolls()
    ledger = v9.load_ledger(Path("/nonexistent/v12-broll-ledger.json"))
    prev_hook = None
    prev_beats: set[str] = set()
    for day in range(1, 12):
        hook, risk, outro = v12.pick_v12_brolls(
            pool, f"2026-12-{day:02d}|ledger|v12", ledger=ledger,
        )
        names = {hook.name, risk.name, outro.name}
        assert len(names) == 3
        if prev_hook is not None:
            assert hook.name != prev_hook, f"hook repeated on consecutive day {day}: {hook.name}"
            assert risk.name not in prev_beats
            assert outro.name not in prev_beats
        prev_hook = hook.name
        prev_beats = {risk.name, outro.name}
        ledger = v9.record_run_in_ledger(
            ledger,
            video_id="Or3PKqruydQ",
            segments=[(10.0, 40.0, "spx_pairing")],
            hook_id="v12_mrbeast_tension_hook",
            hook_visual=hook.name,
            broll_names=[risk.name, outro.name],
        )


def test_graceful_fallback_on_smaller_pools() -> None:
    one = _pool_from_names(["hf_ny_open_wallstreet.mp4"])
    hook, risk, outro = v12.pick_v12_brolls(one, "small-1")
    assert hook.name == risk.name == outro.name == "hf_ny_open_wallstreet.mp4"

    two = _pool_from_names(["hf_morning_desk_sunlight.mp4", "hf_candlestick_momentum.mp4"])
    hook, risk, outro = v12.pick_v12_brolls(two, "small-2")
    assert hook.name == "hf_morning_desk_sunlight.mp4"
    assert {hook.name, risk.name, outro.name} <= {p.name for p in two}
    assert risk.name != hook.name
    assert outro.name != risk.name

    three = _pool_from_names([
        "hf_trader_charts_focus.mp4",
        "hf_watch_930_discipline.mp4",
        "hf_candlestick_momentum.mp4",
    ])
    hook, risk, outro = v12.pick_v12_brolls(three, "small-3")
    names = [hook.name, risk.name, outro.name]
    assert len(set(names)) == 3
    # No morning/open clip in this pool, so hook falls back to the full pool.
    assert hook.name in {p.name for p in three}


def test_bright_morning_grade_stays_crisp_not_crushed() -> None:
    bright = v12._broll_zoom_bg_filter(3.0, src=Path("hf_morning_desk_sunlight.mp4"))
    dark = v12._broll_zoom_bg_filter(3.0, src=Path("hf_candlestick_momentum.mp4"))
    assert "brightness=0.02" in bright
    assert "brightness=-0.02" not in bright
    assert v12.BRIGHT_BROLL_GRADE in bright
    assert "brightness=-0.02" in dark
    assert v12.is_bright_morning_broll("hf_ny_morning_blue_sky.mp4")
    assert v12.is_bright_morning_broll("hf_bright_glass_trading_loft.mp4")
    assert not v12.is_bright_morning_broll("hf_nyse_manhattan_dawn.mp4")
