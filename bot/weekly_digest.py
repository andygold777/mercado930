#!/usr/bin/env python3
"""Sunday executive click digest for Mercado 930.

Stdlib-only. Reads the click-tracker SQLite DB for the trailing 7 days and,
when present, the latest hook-optimizer weights. Never invents metrics.
Sends a short Spanish report through Telegram only when TG_DIGEST_CHAT_ID
is set, so owner stats never leak to a public channel by accident.

Usage:
  python3 bot/weekly_digest.py --dry-run
  MERCADO930_BOT_TOKEN=... TG_DIGEST_CHAT_ID=... python3 bot/weekly_digest.py
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import click_tracker as ct  # noqa: E402
DEFAULT_DB = Path("/var/lib/mercado930/clicks.db")
FALLBACK_DBS = (
    Path("/var/lib/mercado930/clicks.sqlite"),
    REPO / "bot" / "cache" / "clicks.sqlite",
)
DEFAULT_WEIGHTS = REPO / "automation" / "state" / "v9_history.json"
DEFAULT_PERFORMANCE_HISTORY = REPO / "automation" / "state" / "performance_history.json"
TOKEN_ENV = "MERCADO930_BOT_TOKEN"
CHAT_ENV = "TG_DIGEST_CHAT_ID"
API_ROOT = "https://api.telegram.org"
LOOKBACK_DAYS = 7
MAX_LINES = 8
MIN_LINES = 5
PREFERRED_SLUGS = ("calc_es", "calc_en", "vg", "cm", "tg")
BANNED = ("guild", "quest", "raid", "gremio", "en bio", "mazmorra", "hechicero")
DISCLAIMER = "Solo educativo."


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def bot_token() -> str:
    return _env(TOKEN_ENV) or _env("TELEGRAM_BOT_TOKEN")


def digest_chat_id() -> str:
    return _env(CHAT_ENV)


def resolve_db_path(override: str | Path | None = None) -> Path:
    if override:
        return Path(override)
    env = _env("CLICK_DB_PATH")
    if env:
        return Path(env)
    if DEFAULT_DB.exists():
        return DEFAULT_DB
    for candidate in FALLBACK_DBS:
        if candidate.exists():
            return candidate
    return DEFAULT_DB


def resolve_weights_path(override: str | Path | None = None) -> Path:
    if override:
        return Path(override)
    env = _env("HOOK_WEIGHTS_PATH") or _env("HOOK_OPTIMIZER_STATE")
    if env:
        return Path(env)
    return DEFAULT_WEIGHTS


def resolve_performance_history_path(override: str | Path | None = None) -> Path:
    if override:
        return Path(override)
    env = _env("PERFORMANCE_HISTORY_PATH")
    if env:
        return Path(env)
    return DEFAULT_PERFORMANCE_HISTORY


def load_outlier_summary(path: str | Path | None = None) -> dict[str, Any]:
    """Read performance_history.json outlier summary if >=3 scored Shorts exist."""
    target = resolve_performance_history_path(path)
    empty: dict[str, Any] = {"available": False, "path": str(target)}
    if not target.exists():
        return empty
    try:
        auto_dir = str(REPO / "automation")
        if auto_dir not in sys.path:
            sys.path.insert(0, auto_dir)
        import outlier_feedback as _of
        summary = _of.summarize_outliers(target)
        summary["path"] = str(target)
        return summary
    except Exception:
        return empty


def _parse_ts(value: str) -> datetime | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def _count(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        label = str(row.get(key) or "").strip() or "(none)"
        counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def load_recent_clicks(
    db_path: str | Path,
    days: int = LOOKBACK_DAYS,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Return (rows, status). status is ok, missing, empty, or unreadable."""
    path = Path(db_path)
    if not path.exists():
        return [], "missing"
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=max(1, int(days)))
    try:
        conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return [], "unreadable"
    conn.row_factory = sqlite3.Row
    try:
        try:
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(clicks)").fetchall()}
            if not cols:
                return [], "unreadable"
            wanted = [
                c for c in (
                    "id", "ts", "slug", "src", "hook_id", "video_id",
                    "utm_source", "utm_medium", "utm_campaign", "utm_content",
                    "user_agent", "ip_hash", "is_bot", "bot_reason",
                )
                if c in cols
            ]
            raw_rows = conn.execute(
                f"SELECT {', '.join(wanted)} FROM clicks ORDER BY id ASC"
            ).fetchall()
        except sqlite3.Error:
            return [], "unreadable"
    finally:
        conn.close()
    rows: list[dict[str, Any]] = []
    for row in raw_rows:
        item = dict(row)
        stamp = _parse_ts(str(item.get("ts") or ""))
        if stamp is None or stamp < cutoff:
            continue
        rows.append(item)
    if not raw_rows:
        return [], "empty"
    return rows, "ok"


def summarize_clicks(
    db_path: str | Path | None = None,
    days: int = LOOKBACK_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    path = resolve_db_path(db_path)
    raw_rows, status = load_recent_clicks(path, days=days, now=now)
    rows = ct.annotate_bot_clicks(raw_rows)
    human_rows = [r for r in rows if not r.get("is_bot")]
    bot_rows = [r for r in rows if r.get("is_bot")]
    by_slug = _count(rows, "slug")
    human_by_slug = _count(human_rows, "slug")
    bot_by_slug = _count(bot_rows, "slug")
    by_src = _count(rows, "src")
    top_src = ""
    top_src_count = 0
    ranked_src = [(src, n) for src, n in by_src.items() if src != "(none)"]
    if ranked_src:
        top_src, top_src_count = ranked_src[0]
    elif by_src:
        top_src, top_src_count = next(iter(by_src.items()))
    available = status in {"ok", "empty"}
    return {
        "ok": True,
        "available": available,
        "status": status,
        "days": int(days),
        "total": len(rows),
        "human_total": len(human_rows),
        "bot_total": len(bot_rows),
        "by_slug": by_slug,
        "human_by_slug": human_by_slug,
        "bot_by_slug": bot_by_slug,
        "by_src": by_src,
        "top_src": top_src,
        "top_src_count": int(top_src_count),
        "db_path": str(path),
    }


def load_hook_weights(path: str | Path | None = None) -> dict[str, Any]:
    """Read optimizer weights if the file exists. Never invent scores."""
    target = resolve_weights_path(path)
    empty = {
        "available": False,
        "path": str(target),
        "weights": {},
        "top_hook": "",
        "top_weight": None,
        "updated_at": "",
    }
    if not target.exists():
        return empty
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return empty
    if not isinstance(data, dict):
        return empty
    raw = data.get("hook_weights")
    if not isinstance(raw, dict) or not raw:
        return empty
    weights: dict[str, float] = {}
    for key, value in raw.items():
        hook = str(key or "").strip()
        if not hook:
            continue
        try:
            weights[hook] = float(value)
        except (TypeError, ValueError):
            continue
    if not weights:
        return empty
    top_hook, top_weight = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    return {
        "available": True,
        "path": str(target),
        "weights": weights,
        "top_hook": top_hook,
        "top_weight": float(top_weight),
        "updated_at": str(data.get("hook_optimizer_updated_at") or ""),
    }


def _slug_breakdown(by_slug: dict[str, int]) -> str:
    if not by_slug:
        return ""
    ordered: list[str] = []
    seen: set[str] = set()
    for slug in PREFERRED_SLUGS:
        if slug in by_slug:
            ordered.append(f"{slug} {by_slug[slug]}")
            seen.add(slug)
    for slug, count in by_slug.items():
        if slug not in seen:
            ordered.append(f"{slug} {count}")
    return ", ".join(ordered)


def _assert_clean(text: str) -> None:
    low = (text or "").lower()
    for bad in BANNED:
        if bad in low:
            raise ValueError(f"banned copy in weekly digest: {bad}")
    if "garantiz" in low and "no garantiza" not in low and "sin garantía" not in low:
        raise ValueError("profit-guarantee wording is not allowed")
    lines = [line for line in text.splitlines() if line.strip()]
    if not (MIN_LINES <= len(lines) <= MAX_LINES):
        raise ValueError(f"digest must stay between {MIN_LINES} and {MAX_LINES} lines")
    if not text.endswith(DISCLAIMER):
        raise ValueError("digest must close with the educational disclaimer")


def format_digest(
    click_report: dict[str, Any],
    hook_report: dict[str, Any] | None = None,
    outlier_report: dict[str, Any] | None = None,
    metrics_report: dict[str, Any] | None = None,
) -> str:
    days = int(click_report.get("days") or LOOKBACK_DAYS)
    status = str(click_report.get("status") or "")
    lines = [
        "Hola. Te dejo el resumen de Mercado 930.",
        f"Ventana: últimos {days} días.",
    ]
    if status == "missing":
        lines.append("No encontré la base de clics, así que no hay cifras que reportar.")
        lines.append("Cuando el rastreador vuelva a escribir, el próximo domingo sale el conteo real.")
    elif status == "unreadable":
        lines.append("La base de clics no se pudo leer. No publico números inventados.")
        lines.append("Revisa el archivo SQLite y los permisos del servicio.")
    elif int(click_report.get("total") or 0) == 0:
        lines.append("Clics totales: 0.")
        lines.append("No hay clics registrados en esta ventana.")
    else:
        total = int(click_report.get("total") or 0)
        human_total = int(click_report.get("human_total") if click_report.get("human_total") is not None else total)
        bot_total = int(click_report.get("bot_total") or 0)
        if bot_total > 0:
            lines.append(f"Clics totales: {total} (humanos: {human_total}, bots: {bot_total}).")
            slug_map = click_report.get("human_by_slug") or click_report.get("by_slug") or {}
        else:
            lines.append(f"Clics totales: {total}.")
            slug_map = click_report.get("by_slug") or {}
        breakdown = _slug_breakdown(slug_map)
        if breakdown:
            lines.append(f"Por enlace: {breakdown}.")
        top_src = str(click_report.get("top_src") or "").strip()
        top_n = int(click_report.get("top_src_count") or 0)
        if top_src and top_src != "(none)":
            lines.append(f"Fuente con más clics: {top_src} ({top_n}).")
        elif top_src == "(none)" and top_n:
            lines.append(f"Fuente con más clics: sin fuente ({top_n}).")
    hooks = hook_report or {}
    if hooks.get("available") and hooks.get("top_hook"):
        weight = hooks.get("top_weight")
        if isinstance(weight, (int, float)):
            lines.append(f"Hook con más peso ahora: {hooks['top_hook']} ({float(weight):.2f}).")
        else:
            lines.append(f"Hook con más peso ahora: {hooks['top_hook']}.")
    outliers = outlier_report or {}
    if outliers.get("available"):
        try:
            auto_dir = str(REPO / "automation")
            if auto_dir not in sys.path:
                sys.path.insert(0, auto_dir)
            import outlier_feedback as _of
            outlier_line = _of.format_outlier_digest_line(outliers)
            if outlier_line:
                lines.append(outlier_line)
        except Exception:
            pass
    if isinstance(metrics_report, dict):
        parts: list[str] = []
        yt = metrics_report.get("youtube") or {}
        if yt.get("available"):
            yt_n = len(yt.get("videos") or [])
            yt_v = int(yt.get("total_views") or 0)
            parts.append(f"YouTube: {yt_n} videos, {yt_v} vistas")
        tg = metrics_report.get("telegram") or {}
        if tg.get("available"):
            parts.append(f"Bot Telegram: {int(tg.get('total') or 0)} eventos")
        if parts:
            lines.append(" · ".join(parts) + ".")
    lines.append(DISCLAIMER)
    # Keep the report inside 5–8 lines even if optional clauses pile up.
    if len(lines) > MAX_LINES:
        head = lines[: MAX_LINES - 1]
        lines = head + [DISCLAIMER]
    while len(lines) < MIN_LINES:
        lines.insert(-1, "Sigo solo con lo que está registrado.")
    text = "\n".join(lines)
    _assert_clean(text)
    return text


def send_telegram(text: str, chat_id: str, token: str) -> dict[str, Any]:
    body = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{API_ROOT}/bot{token}/sendMessage",
        data=body,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram digest failed: {payload}")
    return payload


def run_digest(
    *,
    db_path: str | Path | None = None,
    weights_path: str | Path | None = None,
    performance_path: str | Path | None = None,
    days: int = LOOKBACK_DAYS,
    dry_run: bool = False,
    now: datetime | None = None,
    send: bool | None = None,
) -> dict[str, Any]:
    clicks = summarize_clicks(db_path=db_path, days=days, now=now)
    hooks = load_hook_weights(weights_path)
    outliers = load_outlier_summary(performance_path)
    metrics_res: dict[str, Any] | None = None
    try:
        auto_dir = str(REPO / "automation")
        if auto_dir not in sys.path:
            sys.path.insert(0, auto_dir)
        import weekly_metrics as wm  # noqa: E402
        want_write_metrics = (
            (not bool(dry_run))
            and (True if send is None else bool(send))
            and bool(digest_chat_id())
            and bool(bot_token())
        )
        metrics_res = wm.run_weekly_metrics(
            days=days,
            perf_path=performance_path,
            db_path=db_path,
            dry_run=not want_write_metrics,
            now=now,
            fetch_rss=(performance_path is None),
        )
    except Exception:
        metrics_res = None
    text = format_digest(clicks, hooks, outliers, metrics_report=metrics_res)
    report: dict[str, Any] = {
        "ok": True,
        "dry_run": bool(dry_run),
        "text": text,
        "clicks": clicks,
        "hooks": {
            "available": bool(hooks.get("available")),
            "top_hook": hooks.get("top_hook") or "",
            "path": hooks.get("path") or "",
        },
        "outliers": outliers,
        "metrics": {
            "available": bool(metrics_res),
            "youtube": (metrics_res or {}).get("youtube") or {},
            "telegram": (metrics_res or {}).get("telegram") or {},
        },
        "chat_id_configured": bool(digest_chat_id()),
        "telegram": "skipped",
    }
    if dry_run:
        report["status"] = "dry_run"
        report["telegram"] = "dry_run"
        return report
    chat_id = digest_chat_id()
    token = bot_token()
    want_send = True if send is None else bool(send)
    if not want_send:
        report["status"] = "ok"
        report["telegram"] = "skipped"
        report["skip_reason"] = "send disabled"
        return report
    if not chat_id:
        report["status"] = "ok"
        report["telegram"] = "skipped"
        report["skip_reason"] = (
            "TG_DIGEST_CHAT_ID no está configurado. "
            "El resumen no se envió, para no publicar estadísticas internas en un canal público."
        )
        return report
    if not token:
        report["status"] = "ok"
        report["telegram"] = "skipped"
        report["skip_reason"] = "MERCADO930_BOT_TOKEN no está configurado. El resumen no se envió."
        return report
    send_telegram(text, chat_id, token)
    report["status"] = "sent"
    report["telegram"] = "sent"
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mercado 930 Sunday executive click digest")
    parser.add_argument("--dry-run", action="store_true", help="Print the Spanish digest and send nothing")
    parser.add_argument("--db", default=None, help="SQLite click DB (or CLICK_DB_PATH)")
    parser.add_argument("--weights", default=None, help="Hook optimizer state/weights JSON")
    parser.add_argument("--performance-history", default=None, help="Shorts performance_history.json path")
    parser.add_argument("--days", type=int, default=LOOKBACK_DAYS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_digest(
            db_path=args.db,
            weights_path=args.weights,
            performance_path=args.performance_history,
            days=args.days,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(f"weekly digest failed: {exc}", file=sys.stderr)
        return 1
    print(report["text"])
    if report.get("skip_reason"):
        print(report["skip_reason"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
