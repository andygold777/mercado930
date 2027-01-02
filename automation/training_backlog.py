#!/usr/bin/env python3
"""Training backlog manager for old Coach Zuri live streams -> /curso/ playlists.

Manages automation/state/training_backlog.json so the daily volume pipeline can
pick 2-3 self-contained teaching moments per day, rotate across modules M1-M5,
avoid any clip already published in multiclip_published.json or zuri_clip_history.json,
and mark items published once uploaded to YouTube.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import multiclip_publish as mp

DEFAULT_BACKLOG_PATH = HERE / "state" / "training_backlog.json"
VALID_HOOK_TYPES: tuple[str, ...] = ("question", "mistake", "countdown", "contradiction")

MODULE_CODE_TO_ID: dict[str, str] = {
    "M1": "modulo-1-mentalidad-riesgo",
    "M2": "modulo-2-apertura-930",
    "M3": "modulo-3-confirmacion-entradas",
    "M4": "modulo-4-cuando-no-operar",
    "M5": "modulo-5-operaciones-en-vivo",
}
MODULE_ID_TO_CODE: dict[str, str] = {v: k for k, v in MODULE_CODE_TO_ID.items()}
MODULE_PLAYLIST_IDS: dict[str, str] = {
    "master": "PLULjsBPg-tnk",
    "modulo-1-mentalidad-riesgo": "PLZpI85f-Kiwk",
    "modulo-2-apertura-930": "PLahW5Lg_3BiE",
    "modulo-3-confirmacion-entradas": "PLNKfXS8AxPsc",
    "modulo-4-cuando-no-operar": "PLYBJqeyi3dzM",
    "modulo-5-operaciones-en-vivo": "PLI76Ux885gXw",
}

_FORBIDDEN_RE = re.compile(
    r"\b(garantiz\w*|dinero\s+f[aá]cil|hazte\s+rico|millonario|100%\s*(?:ganad|win)|"
    r"gremio|guild|quest|raid|en\s+bio)\b",
    re.IGNORECASE,
)


def normalize_module_id(module: str | None) -> str | None:
    """Normalize M1..M5 or modulo-1-.. to canonical training_library.json module id."""
    if not module:
        return None
    raw = str(module).strip()
    upper = raw.upper()
    if upper in MODULE_CODE_TO_ID:
        return MODULE_CODE_TO_ID[upper]
    low = raw.lower()
    if low in MODULE_ID_TO_CODE:
        return low
    return None


def load_backlog(path: Path | None = None) -> dict[str, Any]:
    p = Path(path or DEFAULT_BACKLOG_PATH)
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise RuntimeError(f"Invalid training backlog JSON: {p}")
    return data


def save_backlog(data: dict[str, Any], path: Path | None = None) -> Path:
    p = Path(path or DEFAULT_BACKLOG_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = dt.datetime.now(mp.AST_TZ).isoformat()
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p


def validate_backlog(path: Path | None = None, *, min_items: int = 30) -> list[str]:
    """Validate training_backlog.json schema, durations, overlaps, and compliance."""
    data = load_backlog(path)
    items = data.get("items") or []
    issues: list[str] = []
    if len(items) < min_items:
        issues.append(f"Need at least {min_items} items, found {len(items)}")

    seen_ids: set[str] = set()
    by_video: dict[str, list[tuple[float, float, str]]] = {}
    for idx, it in enumerate(items):
        iid = str(it.get("id") or f"idx_{idx}")
        if iid in seen_ids:
            issues.append(f"Duplicate item id: {iid}")
        seen_ids.add(iid)

        vid = str(it.get("video_id") or "").strip()
        if not vid:
            issues.append(f"{iid}: missing video_id")
        st = float(it.get("start_s", -1))
        en = float(it.get("end_s", -1))
        dur = en - st
        if st < 0 or dur < 35.0 or dur > 55.0:
            issues.append(f"{iid}: invalid duration {dur:.1f}s ({st}-{en})")

        mod = str(it.get("module") or "").upper()
        mod_id = str(it.get("module_id") or "")
        if mod not in MODULE_CODE_TO_ID or MODULE_CODE_TO_ID[mod] != mod_id:
            issues.append(f"{iid}: inconsistent module={mod!r} module_id={mod_id!r}")

        ht = str(it.get("hook_type") or "").strip().lower()
        if ht not in VALID_HOOK_TYPES:
            issues.append(f"{iid}: invalid hook_type {ht!r} (expected one of {VALID_HOOK_TYPES})")
        for field in ("topic", "proposed_hook", "lesson_summary_es"):
            txt = str(it.get(field) or "").strip()
            if not txt:
                issues.append(f"{iid}: missing {field}")
            elif _FORBIDDEN_RE.search(txt):
                issues.append(f"{iid}: forbidden hype/RPG/bio phrase in {field}: {txt!r}")

        for prev_st, prev_en, prev_id in by_video.get(vid, []):
            if min(en, prev_en) - max(st, prev_st) > mp.MOMENT_OVERLAP_TOLERANCE_S:
                issues.append(f"{iid} overlaps {prev_id} on {vid} ({st}-{en} vs {prev_st}-{prev_en})")
        by_video.setdefault(vid, []).append((st, en, iid))

    return issues


def select_next_training_clips(
    count: int = 2,
    *,
    backlog_path: Path | None = None,
    state_path: Path | None = None,
    clip_history_path: Path | None = None,
    prefer_modules: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Select up to count pending training clips, balancing modules and skipping used moments."""
    if count <= 0:
        return []
    data = load_backlog(backlog_path)
    items = data.get("items") or []

    # Count already-published modules to prioritize under-represented modules first
    mod_published_counts: dict[str, int] = {m: 0 for m in MODULE_CODE_TO_ID}
    for it in items:
        if str(it.get("status") or "") == "published":
            m = str(it.get("module") or "").upper()
            if m in mod_published_counts:
                mod_published_counts[m] += 1

    eligible: list[dict[str, Any]] = []
    for it in items:
        if str(it.get("status") or "pending") != "pending":
            continue
        vid = str(it.get("video_id") or "").strip()
        st = float(it.get("start_s", 0.0))
        en = float(it.get("end_s", 0.0))
        used, _ = mp.is_clip_already_published(vid, st, en, state_path=state_path)
        if not used:
            eligible.append(it)

    if prefer_modules:
        pref_set = {m.upper() for m in prefer_modules}
        eligible.sort(
            key=lambda x: (
                0 if str(x.get("module") or "").upper() in pref_set else 1,
                mod_published_counts.get(str(x.get("module") or "").upper(), 99),
                str(x.get("id") or ""),
            )
        )
    else:
        eligible.sort(
            key=lambda x: (
                mod_published_counts.get(str(x.get("module") or "").upper(), 99),
                str(x.get("id") or ""),
            )
        )

    picked: list[dict[str, Any]] = []
    used_mods: set[str] = set()
    used_vids: set[str] = set()
    # First pass: maximize module & source-video diversity
    for it in eligible:
        if len(picked) >= count:
            break
        m = str(it.get("module") or "").upper()
        v = str(it.get("video_id") or "")
        if m not in used_mods and v not in used_vids:
            picked.append(it)
            used_mods.add(m)
            used_vids.add(v)
    # Second pass: fill remaining if needed
    for it in eligible:
        if len(picked) >= count:
            break
        if it not in picked:
            picked.append(it)
    return picked


def mark_backlog_item_published(
    *,
    backlog_id: str | None = None,
    video_id: str | None = None,
    start_s: float | None = None,
    end_s: float | None = None,
    youtube_video_id: str,
    backlog_path: Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any] | None:
    """Idempotently mark a training backlog item as published."""
    p = Path(backlog_path or DEFAULT_BACKLOG_PATH)
    if not p.exists():
        return None
    data = load_backlog(p)
    matched: dict[str, Any] | None = None
    for it in data.get("items") or []:
        if backlog_id and str(it.get("id") or "") == str(backlog_id):
            matched = it
            break
        if (
            video_id
            and start_s is not None
            and end_s is not None
            and str(it.get("video_id") or "") == str(video_id)
            and min(float(end_s), float(it.get("end_s", 0.0)))
            - max(float(start_s), float(it.get("start_s", 0.0)))
            > mp.MOMENT_OVERLAP_TOLERANCE_S
        ):
            matched = it
            break
    if matched is None:
        return None
    matched["status"] = "published"
    matched["published_youtube_id"] = str(youtube_video_id)
    matched["published_at"] = (now or dt.datetime.now(mp.AST_TZ)).isoformat()
    save_backlog(data, p)
    return matched


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Coach Zuri training backlog CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_next = sub.add_parser("next", help="Pick next pending training clips")
    p_next.add_argument("--count", type=int, default=2)
    p_next.add_argument("--backlog", type=Path, default=DEFAULT_BACKLOG_PATH)

    p_val = sub.add_parser("validate", help="Validate training_backlog.json")
    p_val.add_argument("--backlog", type=Path, default=DEFAULT_BACKLOG_PATH)

    p_stat = sub.add_parser("status", help="Show counts per module and status")
    p_stat.add_argument("--backlog", type=Path, default=DEFAULT_BACKLOG_PATH)

    args = parser.parse_args(argv)
    if args.cmd == "validate":
        issues = validate_backlog(args.backlog)
        if issues:
            for iss in issues:
                print(f"ERROR: {iss}", file=sys.stderr)
            return 1
        data = load_backlog(args.backlog)
        print(f"OK: {len(data['items'])} training backlog items valid.")
        return 0
    if args.cmd == "status":
        data = load_backlog(args.backlog)
        by_mod: dict[str, dict[str, int]] = {}
        for it in data["items"]:
            m = str(it.get("module") or "?")
            st = str(it.get("status") or "pending")
            by_mod.setdefault(m, {"pending": 0, "published": 0})
            by_mod[m][st] = by_mod[m].get(st, 0) + 1
        print(json.dumps({"total": len(data["items"]), "by_module": by_mod}, indent=2))
        return 0
    if args.cmd == "next":
        picks = select_next_training_clips(count=args.count, backlog_path=args.backlog)
        print(json.dumps(picks, ensure_ascii=False, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
