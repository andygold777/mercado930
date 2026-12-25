#!/usr/bin/env python3
"""Weekly hook auto-optimizer for Mercado 930 Shorts.

Reads uploaded Short records + hook_id metadata from automation/state/v9_history.json
(restored in CI via actions/cache), optionally fetches YouTube statistics, writes
normalized hook_weights back into the ledger, and sends a Spanish Sunday
summary to Telegram. When click data is present, weights blend views with
tracked conversions and the digest includes the top click hook.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_LEDGER = HERE / "state" / "v9_history.json"
YT_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"

VIEW_W = 1.0
LIKE_W = 8.0
COMMENT_W = 15.0
CLICK_W = 25.0
VIEW_BLEND = 0.40
CLICK_BLEND = 0.60
UPLOADED_CAP = 80
CLICK_LOOKBACK_DAYS = 7
TRACKER_TIMEOUT_S = 4


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def load_history(path: Path | None = None) -> dict[str, Any]:
    target = Path(path or DEFAULT_LEDGER)
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def save_history(ledger: dict[str, Any], path: Path | None = None) -> Path:
    target = Path(path or DEFAULT_LEDGER)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


def extract_uploaded_shorts(ledger: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect uploaded Short records from several ledger shapes."""
    records: list[dict[str, Any]] = []
    for key in ("uploaded_shorts", "shorts", "uploads", "posted_short_records"):
        raw = ledger.get(key)
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    records.append(dict(item))
        elif isinstance(raw, dict):
            for item in raw.values():
                if isinstance(item, dict):
                    records.append(dict(item))
                elif isinstance(item, list):
                    for nested in item:
                        if isinstance(nested, dict):
                            records.append(dict(nested))
    # Fallback: pair used_hooks with any parallel youtube id list.
    if not records:
        hooks = ledger.get("used_hooks") or []
        yt_ids = ledger.get("youtube_ids") or ledger.get("uploaded_youtube_ids") or []
        if isinstance(hooks, list):
            for idx, hook in enumerate(hooks):
                rec: dict[str, Any] = {"hook_id": hook}
                if isinstance(yt_ids, list) and idx < len(yt_ids):
                    rec["youtube_id"] = yt_ids[idx]
                records.append(rec)
    cleaned: list[dict[str, Any]] = []
    for rec in records:
        hook_id = str(rec.get("hook_id") or rec.get("hook") or "").strip()
        if not hook_id:
            continue
        youtube_id = str(
            rec.get("youtube_id") or rec.get("yt_id") or rec.get("video_id") or rec.get("id") or ""
        ).strip()
        cleaned.append({
            "hook_id": hook_id,
            "youtube_id": youtube_id,
            "lang": rec.get("lang") or "",
            "date": rec.get("date") or rec.get("posted_at") or "",
            "views": rec.get("views") or rec.get("viewCount"),
            "likes": rec.get("likes") or rec.get("likeCount"),
            "comments": rec.get("comments") or rec.get("commentCount"),
            "format_used": rec.get("format_used") or rec.get("format") or "",
            "zuri_clip_id": rec.get("zuri_clip_id") or rec.get("clip_id") or rec.get("utm_clip_id") or "",
            "andres_shirt": rec.get("andres_shirt") or rec.get("shirt") or rec.get("utm_shirt_key") or "",
            "utm_content": rec.get("utm_content") or "",
            "slot": rec.get("slot") or "",
        })
    return cleaned


def youtube_oauth_ready() -> bool:
    return all(_env(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def refresh_youtube_token() -> str:
    data = urllib.parse.urlencode({
        "client_id": _env("YT_CLIENT_ID"),
        "client_secret": _env("YT_CLIENT_SECRET"),
        "refresh_token": _env("YT_REFRESH_TOKEN"),
        "grant_type": "refresh_token",
    }).encode("utf-8")
    req = urllib.request.Request(YT_TOKEN_URL, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"YouTube token refresh failed: {payload}")
    return str(token)


def fetch_youtube_statistics(video_ids: list[str], token: str | None = None) -> dict[str, dict[str, int]]:
    ids = [vid for vid in video_ids if vid]
    if not ids:
        return {}
    access = token or refresh_youtube_token()
    out: dict[str, dict[str, int]] = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        query = urllib.parse.urlencode({"part": "statistics", "id": ",".join(chunk)})
        req = urllib.request.Request(
            f"{YT_VIDEOS_URL}?{query}",
            headers={"Authorization": f"Bearer {access}"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        for item in payload.get("items") or []:
            stats = item.get("statistics") or {}
            vid = str(item.get("id") or "")
            if not vid:
                continue
            out[vid] = {
                "viewCount": int(stats.get("viewCount") or 0),
                "likeCount": int(stats.get("likeCount") or 0),
                "commentCount": int(stats.get("commentCount") or 0),
            }
    return out


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def score_metrics(views: int, likes: int, comments: int) -> float:
    return (views * VIEW_W) + (likes * LIKE_W) + (comments * COMMENT_W)


def _normalize_weights(averages: dict[str, float]) -> dict[str, float]:
    if not averages:
        return {}
    mass = sum(averages.values())
    if mass <= 0:
        equal = 1.0 / len(averages)
        return {hook: round(equal, 6) for hook in sorted(averages)}
    weights = {hook: averages[hook] / mass for hook in averages}
    rounded = {hook: round(weight, 6) for hook, weight in weights.items()}
    drift = round(1.0 - sum(rounded.values()), 6)
    if rounded:
        top = max(rounded, key=lambda h: (rounded[h], h))
        rounded[top] = round(rounded[top] + drift, 6)
    return dict(sorted(rounded.items(), key=lambda kv: (-kv[1], kv[0])))


def compute_hook_weights(
    records: list[dict[str, Any]],
    click_counts: dict[str, int] | None = None,
) -> dict[str, float]:
    """Normalized per-hook weights that sum to 1.0 (or equal share if no metrics).

    When click_counts is present, blend YouTube engagement with real tracked clicks.
    """
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for rec in records:
        hook_id = str(rec.get("hook_id") or "").strip()
        if not hook_id:
            continue
        views = _as_int(rec.get("views") if rec.get("views") is not None else rec.get("viewCount"))
        likes = _as_int(rec.get("likes") if rec.get("likes") is not None else rec.get("likeCount"))
        comments = _as_int(rec.get("comments") if rec.get("comments") is not None else rec.get("commentCount"))
        totals[hook_id] = totals.get(hook_id, 0.0) + score_metrics(views, likes, comments)
        counts[hook_id] = counts.get(hook_id, 0) + 1
    clicks = {str(k): _as_int(v) for k, v in (click_counts or {}).items() if str(k).strip()}
    for hook_id in clicks:
        totals.setdefault(hook_id, 0.0)
        counts.setdefault(hook_id, 1)
    if not totals:
        return {}
    # Average score per upload so a hook posted more often is not auto-favoured.
    averages = {hook: (totals[hook] / max(1, counts[hook])) for hook in totals}
    view_weights = _normalize_weights(averages)
    click_mass = sum(clicks.values())
    if click_mass <= 0:
        return view_weights
    click_avg = {hook: float(clicks.get(hook, 0)) * CLICK_W for hook in totals}
    click_weights = _normalize_weights(click_avg)
    blended = {
        hook: (VIEW_BLEND * view_weights.get(hook, 0.0)) + (CLICK_BLEND * click_weights.get(hook, 0.0))
        for hook in totals
    }
    return _normalize_weights(blended)


def load_click_report(click_db: str | Path | None = None, days: int = CLICK_LOOKBACK_DAYS) -> dict[str, Any]:
    """Load click stats when a DB path is configured and the file exists."""
    try:
        import click_stats as cs
    except ImportError:
        sys.path.insert(0, str(HERE))
        import click_stats as cs  # type: ignore
    path = click_db or _env("CLICK_DB_PATH") or None
    return cs.summarize_clicks(db_path=path, days=days)


def fetch_tracker_stats(days: int = CLICK_LOOKBACK_DAYS, timeout: int = TRACKER_TIMEOUT_S) -> dict[str, Any]:
    """GET /stats from MERCADO930_TRACKER_URL. Offline trackers return an empty fallback."""
    base = _env("MERCADO930_TRACKER_URL") or _env("CLICK_TRACKER_PUBLIC_URL")
    empty = {
        "ok": False,
        "available": False,
        "total": 0,
        "by_utm_content": {},
        "by_hook_id": {},
        "source": "fallback",
    }
    if not base:
        return empty
    url = base.rstrip("/") + "/stats?" + urllib.parse.urlencode({"days": str(int(days))})
    token = _env("CLICK_STATS_TOKEN")
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
        url += "&" + urllib.parse.urlencode({"token": token})
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return empty
    if not isinstance(payload, dict) or not payload.get("ok"):
        return empty
    payload["available"] = True
    payload["source"] = "tracker"
    return payload


def parse_utm_content(value: str) -> dict[str, str]:
    raw = str(value or "").strip()
    parts = raw.split("__")
    if len(parts) >= 3:
        return {"format": parts[0], "clip_id": parts[1], "shirt": parts[2], "utm_content": raw}
    return {"format": "", "clip_id": "", "shirt": "", "utm_content": raw}


def attribution_counts(by_utm_content: dict[str, Any] | None) -> dict[str, dict[str, int]]:
    formats: dict[str, int] = {}
    clips: dict[str, int] = {}
    shirts: dict[str, int] = {}
    for key, n in (by_utm_content or {}).items():
        if not key or key == "(none)":
            continue
        parsed = parse_utm_content(str(key))
        count = _as_int(n)
        if parsed["format"]:
            formats[parsed["format"]] = formats.get(parsed["format"], 0) + count
        if parsed["clip_id"]:
            clips[parsed["clip_id"]] = clips.get(parsed["clip_id"], 0) + count
        if parsed["shirt"]:
            shirts[parsed["shirt"]] = shirts.get(parsed["shirt"], 0) + count
    return {"format": formats, "clip": clips, "shirt": shirts}


def compute_priority_weights(
    records: list[dict[str, Any]],
    click_counts: dict[str, int] | None = None,
) -> dict[str, float]:
    """Blend YouTube engagement with attributed clicks. Empty input stays empty."""
    return compute_hook_weights(records, click_counts=click_counts)


def apply_statistics(records: list[dict[str, Any]], stats: dict[str, dict[str, int]]) -> list[dict[str, Any]]:
    out = []
    for rec in records:
        item = dict(rec)
        yt = stats.get(str(item.get("youtube_id") or ""))
        if yt:
            item["views"] = yt.get("viewCount", 0)
            item["likes"] = yt.get("likeCount", 0)
            item["comments"] = yt.get("commentCount", 0)
            item["viewCount"] = item["views"]
            item["likeCount"] = item["likes"]
            item["commentCount"] = item["comments"]
        out.append(item)
    return out


def build_sunday_summary(
    weights: dict[str, float],
    records: list[dict[str, Any]],
    click_report: dict[str, Any] | None = None,
) -> str:
    ranked = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))
    best = ranked[0][0] if ranked else "sin datos"
    worst = ranked[-1][0] if ranked else "sin datos"
    best_w = ranked[0][1] if ranked else 0.0
    lines = [
        "Resumen semanal Mercado 930",
        f"Shorts leídos: {len(records)} · hooks: {len(weights)}",
        f"Mejor hook: {best} ({best_w:.2f})",
        f"Hook más flojo: {worst}",
        "Solo educativo.",
    ]
    report = click_report or {}
    total_clicks = int(report.get("total") or 0)
    if report.get("available") and total_clicks > 0:
        top_click = str(report.get("top_hook_id") or "sin datos")
        lines = [
            "Resumen semanal Mercado 930",
            f"Shorts leídos: {len(records)} · hooks: {len(weights)}",
            f"Mejor hook: {best} ({best_w:.2f})",
            f"Hook con más clics: {top_click}",
            f"Clics rastreados: {total_clicks}",
            f"Hook más flojo: {worst}",
            "Solo educativo.",
        ]
        return "\n".join(lines)
    if len(lines) != 5:
        raise RuntimeError("Sunday summary must stay at 5 lines")
    return "\n".join(lines)


def telegram_ready() -> bool:
    return bool(_env("MERCADO930_BOT_TOKEN") and _env("TIKTOK_DELIVERY_CHAT_ID"))


def send_telegram_summary(text: str) -> dict[str, Any]:
    token = _env("MERCADO930_BOT_TOKEN")
    chat = _env("TIKTOK_DELIVERY_CHAT_ID")
    body = urllib.parse.urlencode({
        "chat_id": chat,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=body,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram summary failed: {payload}")
    return payload


def record_uploaded_short(
    meta: dict[str, Any] | None,
    *,
    lang: str = "es",
    ledger_path: Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Append one uploaded Short record so the Sunday optimizer has hook_id + youtube_id."""
    meta = meta or {}
    target = Path(ledger_path or DEFAULT_LEDGER)
    ledger = load_history(target)
    records = list(ledger.get("uploaded_shorts") or [])
    hook_id = str(meta.get("hook_id") or "").strip()
    if not hook_id:
        used = ledger.get("used_hooks") or []
        if isinstance(used, list) and used:
            hook_id = str(used[-1])
    stamp = (now or dt.datetime.now(dt.timezone.utc)).date().isoformat()
    records.append({
        "date": stamp,
        "lang": "en" if lang == "en" else "es",
        "hook_id": hook_id or "unknown",
        "youtube_id": str(meta.get("youtube_id") or meta.get("id") or ""),
        "channel": "@andrewtradesdaily" if lang == "en" else "@mercado930",
        "format_used": str(meta.get("format_used") or ""),
        "zuri_clip_id": str(meta.get("zuri_clip_id") or meta.get("utm_clip_id") or ""),
        "andres_shirt": str(meta.get("andres_shirt") or meta.get("utm_shirt_key") or ""),
        "utm_content": str(meta.get("utm_content") or ""),
        "slot": str(meta.get("slot") or ""),
    })
    ledger["uploaded_shorts"] = records[-UPLOADED_CAP:]
    save_history(ledger, target)
    return ledger


def run_optimizer(
    *,
    ledger_path: Path | None = None,
    dry_run: bool = False,
    fetch_stats: bool | None = None,
    send_telegram: bool | None = None,
    click_db: str | Path | None = None,
) -> dict[str, Any]:
    target = Path(ledger_path or DEFAULT_LEDGER)
    ledger = load_history(target)
    records = extract_uploaded_shorts(ledger)
    stats: dict[str, dict[str, int]] = {}
    want_stats = youtube_oauth_ready() if fetch_stats is None else bool(fetch_stats)
    if want_stats:
        ids = [str(r.get("youtube_id") or "") for r in records if r.get("youtube_id")]
        try:
            stats = fetch_youtube_statistics(ids)
        except Exception as exc:
            stats = {}
            ledger.setdefault("hook_optimizer_errors", [])
            if isinstance(ledger["hook_optimizer_errors"], list):
                ledger["hook_optimizer_errors"] = (ledger["hook_optimizer_errors"] + [str(exc)])[-5:]
    records = apply_statistics(records, stats)
    click_report = load_click_report(click_db)
    tracker_report = fetch_tracker_stats()
    if tracker_report.get("available") and int(tracker_report.get("total") or 0) > 0:
        click_report = dict(click_report)
        click_report["available"] = True
        click_report["total"] = int(tracker_report.get("total") or click_report.get("total") or 0)
        if tracker_report.get("by_hook_id"):
            click_report["by_hook_id"] = dict(tracker_report.get("by_hook_id") or {})
        click_report["by_utm_content"] = dict(tracker_report.get("by_utm_content") or {})
        click_report["tracker_source"] = "tracker"
    elif not click_report.get("available"):
        click_report = dict(click_report)
        click_report["tracker_source"] = tracker_report.get("source") or "fallback"
        click_report.setdefault("by_utm_content", {})
    click_counts = {}
    if click_report.get("available") and int(click_report.get("total") or 0) > 0:
        click_counts = {
            str(hook): int(n)
            for hook, n in (click_report.get("by_hook_id") or {}).items()
            if hook and hook != "(none)"
        }
    weights = compute_hook_weights(records, click_counts=click_counts or None)
    attributed = attribution_counts(click_report.get("by_utm_content") or {})
    format_records = []
    clip_records = []
    shirt_records = []
    for rec in records:
        fmt = str(rec.get("format_used") or rec.get("format") or "").strip()
        clip = str(rec.get("zuri_clip_id") or rec.get("clip_id") or rec.get("utm_clip_id") or "").strip()
        shirt = str(rec.get("andres_shirt") or rec.get("shirt") or rec.get("utm_shirt_key") or "").strip()
        if fmt:
            format_records.append({**rec, "hook_id": fmt})
        if clip:
            clip_records.append({**rec, "hook_id": clip})
        if shirt:
            shirt_records.append({**rec, "hook_id": shirt})
    format_weights = compute_priority_weights(format_records, click_counts=attributed.get("format") or None)
    clip_weights = compute_priority_weights(clip_records, click_counts=attributed.get("clip") or None)
    shirt_weights = compute_priority_weights(shirt_records, click_counts=attributed.get("shirt") or None)
    if not format_weights and attributed.get("format"):
        format_weights = compute_priority_weights(
            [{"hook_id": k, "views": 0, "likes": 0, "comments": 0} for k in attributed["format"]],
            click_counts=attributed["format"],
        )
    if not clip_weights and attributed.get("clip"):
        clip_weights = compute_priority_weights(
            [{"hook_id": k, "views": 0, "likes": 0, "comments": 0} for k in attributed["clip"]],
            click_counts=attributed["clip"],
        )
    if not shirt_weights and attributed.get("shirt"):
        shirt_weights = compute_priority_weights(
            [{"hook_id": k, "views": 0, "likes": 0, "comments": 0} for k in attributed["shirt"]],
            click_counts=attributed["shirt"],
        )
    summary = build_sunday_summary(weights, records, click_report=click_report)
    report = {
        "records": len(records),
        "stats_fetched": len(stats),
        "hook_weights": weights,
        "format_weights": format_weights,
        "clip_weights": clip_weights,
        "shirt_weights": shirt_weights,
        "by_utm_content": dict(click_report.get("by_utm_content") or {}),
        "tracker_source": click_report.get("tracker_source") or ("local_db" if click_report.get("available") else "fallback"),
        "summary": summary,
        "dry_run": bool(dry_run),
        "youtube_oauth": youtube_oauth_ready(),
        "telegram_ready": telegram_ready(),
        "click_total": int(click_report.get("total") or 0),
        "click_db": click_report.get("db_path") or "",
        "top_click_hook": click_report.get("top_hook_id") or "",
    }
    if dry_run:
        report["status"] = "dry_run"
        return report
    ledger["hook_weights"] = weights
    ledger["format_weights"] = format_weights
    ledger["clip_weights"] = clip_weights
    ledger["shirt_weights"] = shirt_weights
    ledger["hook_optimizer_updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    if records:
        ledger["uploaded_shorts"] = records[-UPLOADED_CAP:]
    save_history(ledger, target)
    want_tg = telegram_ready() if send_telegram is None else bool(send_telegram)
    if want_tg:
        try:
            send_telegram_summary(summary)
            report["telegram"] = "sent"
        except Exception as exc:
            report["telegram"] = f"error: {exc}"
    else:
        report["telegram"] = "skipped"
    report["status"] = "ok"
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Weekly Mercado 930 hook optimizer")
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-youtube", action="store_true")
    parser.add_argument("--no-telegram", action="store_true")
    parser.add_argument("--click-db", default=None, help="SQLite click DB (or CLICK_DB_PATH)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = run_optimizer(
        ledger_path=Path(args.ledger),
        dry_run=args.dry_run,
        fetch_stats=False if args.no_youtube else None,
        send_telegram=False if args.no_telegram or args.dry_run else None,
        click_db=args.click_db,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(report["summary"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
