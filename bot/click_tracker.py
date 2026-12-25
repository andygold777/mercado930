#!/usr/bin/env python3
"""Mercado 930 click-attribution tracker.

Lightweight stdlib HTTP + SQLite service. Redirects only to a fixed whitelist
so /go/<slug> cannot be used as an open redirect.

Usage:
  python3 bot/click_tracker.py
  CLICK_TRACKER_HOST=127.0.0.1 CLICK_TRACKER_PORT=8787 python3 bot/click_tracker.py

Env:
  CLICK_TRACKER_HOST   default 127.0.0.1
  CLICK_TRACKER_PORT   default 8787
  CLICK_DB_PATH        default bot/cache/clicks.sqlite
  CLICK_STATS_TOKEN    optional guard for GET /stats
  MERCADO930_TRACKER_URL  public HTTPS base (default https://207-246-95-46.sslip.io)
  CLICK_TRACKER_PUBLIC_URL  legacy alias for the same public base
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
DEFAULT_DB = HERE / "cache" / "clicks.sqlite"
DEFAULT_PUBLIC_TRACKER_URL = "https://207-246-95-46.sslip.io"

WHOP_URL = "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera"
CRUCIAL_URL = "https://dashboard.crucialmarkets.com/r/401491"
CALC_ES = "https://andygold777.github.io/mercado930/es/calculadora/"
CALC_EN = "https://andygold777.github.io/mercado930/calculator/"
TELEGRAM_URL = "https://t.me/mercado930"

# Exact slug -> destination. Query strings never choose the target.
DESTINATIONS: dict[str, str] = {
    "vg": WHOP_URL,
    "cm": CRUCIAL_URL,
    "calc_es": CALC_ES,
    "calc_en": CALC_EN,
    "tg": TELEGRAM_URL,
}

ALLOWED_SLUGS = frozenset(DESTINATIONS)


def public_tracker_url() -> str:
    """Public HTTPS tracker base. Env override wins; otherwise the sslip.io default."""
    for key in ("MERCADO930_TRACKER_URL", "CLICK_TRACKER_PUBLIC_URL"):
        value = (os.environ.get(key) or "").strip().rstrip("/")
        if value:
            return value
    return DEFAULT_PUBLIC_TRACKER_URL


def tracked_url(
    slug: str,
    src: str = "",
    hook_id: str = "",
    video_id: str = "",
    utm_medium: str = "",
    utm_content: str = "",
    utm_source: str = "",
    utm_campaign: str = "",
) -> str:
    """Public HTTPS /go/<slug> URL, or a UTM-tagged destination if tracking is disabled."""
    dest = resolve_destination(slug)
    if not dest:
        raise ValueError(f"slug is not whitelisted: {slug}")
    public = public_tracker_url()
    if public and public.lower() not in {"0", "off", "direct", "none"}:
        query = {"src": src or ""}
        if hook_id:
            query["hook"] = hook_id
        if video_id:
            query["vid"] = video_id
        if utm_source:
            query["utm_source"] = utm_source
        if utm_medium:
            query["utm_medium"] = utm_medium
        if utm_campaign:
            query["utm_campaign"] = utm_campaign
        if utm_content:
            query["utm_content"] = utm_content
        encoded = urllib.parse.urlencode({k: v for k, v in query.items() if v})
        return f"{public}/go/{slug}" + (f"?{encoded}" if encoded else "")
    medium = utm_medium or src or "direct"
    extra_map = {
        "utm_source": utm_source or "mercado930",
        "utm_medium": medium,
        "utm_campaign": utm_campaign or slug,
    }
    if utm_content:
        extra_map["utm_content"] = utm_content
    extra = urllib.parse.urlencode(extra_map)
    sep = "&" if "?" in dest else "?"
    return f"{dest}{sep}{extra}"


def tracker_host() -> str:
    return (os.environ.get("CLICK_TRACKER_HOST") or DEFAULT_HOST).strip() or DEFAULT_HOST


def tracker_port() -> int:
    raw = (os.environ.get("CLICK_TRACKER_PORT") or str(DEFAULT_PORT)).strip()
    try:
        port = int(raw)
    except ValueError:
        return DEFAULT_PORT
    return port if 1 <= port <= 65535 else DEFAULT_PORT


def resolve_db_path(override: str | Path | None = None) -> Path:
    if override:
        return Path(override)
    env = (os.environ.get("CLICK_DB_PATH") or "").strip()
    return Path(env) if env else DEFAULT_DB


def db_path(override: str | Path | None = None) -> Path:
    return resolve_db_path(override)


def stats_token() -> str:
    return (os.environ.get("CLICK_STATS_TOKEN") or "").strip()


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            slug TEXT NOT NULL,
            src TEXT NOT NULL DEFAULT '',
            hook_id TEXT NOT NULL DEFAULT '',
            video_id TEXT NOT NULL DEFAULT '',
            utm_source TEXT NOT NULL DEFAULT '',
            utm_medium TEXT NOT NULL DEFAULT '',
            utm_campaign TEXT NOT NULL DEFAULT '',
            utm_content TEXT NOT NULL DEFAULT ''
        )
        """
    )
    _migrate_click_columns(conn)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_clicks_ts ON clicks(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_clicks_slug ON clicks(slug)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_clicks_hook ON clicks(hook_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_clicks_utm_content ON clicks(utm_content)")
    conn.commit()
    return conn


def _migrate_click_columns(conn: sqlite3.Connection) -> None:
    """Idempotent ALTER TABLE for production DBs created before UTM columns."""
    existing = {str(row[1]) for row in conn.execute("PRAGMA table_info(clicks)").fetchall()}
    for column in ("utm_source", "utm_medium", "utm_campaign", "utm_content"):
        if column not in existing:
            conn.execute(f"ALTER TABLE clicks ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")


def resolve_destination(slug: str) -> str | None:
    key = (slug or "").strip().lower()
    if key not in ALLOWED_SLUGS:
        return None
    return DESTINATIONS[key]


def record_click(
    slug: str,
    src: str = "",
    hook_id: str = "",
    video_id: str = "",
    db_path: str | Path | None = None,
    utm_source: str = "",
    utm_medium: str = "",
    utm_campaign: str = "",
    utm_content: str = "",
) -> dict[str, Any]:
    """Insert one click row. Safe to call from the Telegram bot without HTTP."""
    dest = resolve_destination(slug)
    if not dest:
        raise ValueError(f"slug is not whitelisted: {slug}")
    path = resolve_db_path(db_path)
    stamp = datetime.now(timezone.utc).isoformat()
    conn = _connect(path)
    try:
        cur = conn.execute(
            """
            INSERT INTO clicks (
                ts, slug, src, hook_id, video_id,
                utm_source, utm_medium, utm_campaign, utm_content
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stamp,
                slug.strip().lower(),
                str(src or "")[:120],
                str(hook_id or "")[:120],
                str(video_id or "")[:64],
                str(utm_source or "")[:120],
                str(utm_medium or "")[:120],
                str(utm_campaign or "")[:120],
                str(utm_content or "")[:180],
            ),
        )
        conn.commit()
        row_id = int(cur.lastrowid or 0)
    finally:
        conn.close()
    return {
        "id": row_id,
        "ts": stamp,
        "slug": slug.strip().lower(),
        "src": str(src or ""),
        "hook_id": str(hook_id or ""),
        "video_id": str(video_id or ""),
        "utm_source": str(utm_source or ""),
        "utm_medium": str(utm_medium or ""),
        "utm_campaign": str(utm_campaign or ""),
        "utm_content": str(utm_content or ""),
        "destination": dest,
        "db_path": str(path),
    }


def load_clicks(path: str | Path | None = None) -> list[dict[str, Any]]:
    target = resolve_db_path(path)
    if not target.exists():
        return []
    conn = _connect(target)
    try:
        rows = conn.execute(
            """
            SELECT id, ts, slug, src, hook_id, video_id,
                   utm_source, utm_medium, utm_campaign, utm_content
            FROM clicks ORDER BY id ASC
            """
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _parse_click_ts(value: str) -> datetime | None:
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


def stats_summary(path: str | Path | None = None, days: int | None = None) -> dict[str, Any]:
    rows = load_clicks(path)
    if days is not None:
        try:
            window = max(1, int(days))
        except (TypeError, ValueError):
            window = 7
        cutoff = datetime.now(timezone.utc) - timedelta(days=window)
        filtered = []
        for row in rows:
            stamp = _parse_click_ts(str(row.get("ts") or ""))
            if stamp is None or stamp < cutoff:
                continue
            filtered.append(row)
        rows = filtered
    by_slug: dict[str, int] = {}
    by_src: dict[str, int] = {}
    by_hook: dict[str, int] = {}
    by_utm_content: dict[str, int] = {}
    by_utm_source: dict[str, int] = {}
    by_utm_medium: dict[str, int] = {}
    by_utm_campaign: dict[str, int] = {}
    for row in rows:
        slug = str(row.get("slug") or "")
        src = str(row.get("src") or "") or "(none)"
        hook = str(row.get("hook_id") or "") or "(none)"
        content = str(row.get("utm_content") or "") or "(none)"
        source = str(row.get("utm_source") or "") or "(none)"
        medium = str(row.get("utm_medium") or "") or "(none)"
        campaign = str(row.get("utm_campaign") or "") or "(none)"
        by_slug[slug] = by_slug.get(slug, 0) + 1
        by_src[src] = by_src.get(src, 0) + 1
        by_hook[hook] = by_hook.get(hook, 0) + 1
        by_utm_content[content] = by_utm_content.get(content, 0) + 1
        by_utm_source[source] = by_utm_source.get(source, 0) + 1
        by_utm_medium[medium] = by_utm_medium.get(medium, 0) + 1
        by_utm_campaign[campaign] = by_utm_campaign.get(campaign, 0) + 1
    payload = {
        "ok": True,
        "total": len(rows),
        "by_slug": dict(sorted(by_slug.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_src": dict(sorted(by_src.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_hook_id": dict(sorted(by_hook.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_utm_content": dict(sorted(by_utm_content.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_utm_source": dict(sorted(by_utm_source.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_utm_medium": dict(sorted(by_utm_medium.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_utm_campaign": dict(sorted(by_utm_campaign.items(), key=lambda kv: (-kv[1], kv[0]))),
        "whitelist": sorted(ALLOWED_SLUGS),
    }
    if days is not None:
        payload["days"] = int(days) if str(days).isdigit() else days
    return payload


def _query_map(query: str) -> dict[str, str]:
    parsed = urllib.parse.parse_qs(query or "", keep_blank_values=True)
    out: dict[str, str] = {}
    for key, values in parsed.items():
        if values:
            out[key] = str(values[0])
    return out


def _authorized_stats(handler: BaseHTTPRequestHandler, query: dict[str, str]) -> bool:
    expected = stats_token()
    if not expected:
        return True
    header = handler.headers.get("Authorization") or ""
    bearer = ""
    if header.lower().startswith("bearer "):
        bearer = header[7:].strip()
    provided = (
        query.get("token")
        or handler.headers.get("X-Click-Stats-Token")
        or bearer
        or ""
    ).strip()
    return provided == expected


class ClickTrackerHandler(BaseHTTPRequestHandler):
    db_file: Path = DEFAULT_DB

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for key, value in extra.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(code, raw, "application/json; charset=utf-8")

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path or "/"
        query = _query_map(parsed.query)

        if path == "/health":
            self._json(200, {"ok": True, "service": "mercado930-click-tracker"})
            return

        if path == "/stats":
            if not _authorized_stats(self, query):
                self._json(401, {"ok": False, "error": "unauthorized"})
                return
            days_raw = (query.get("days") or "").strip()
            days = None
            if days_raw:
                try:
                    days = int(days_raw)
                except ValueError:
                    days = 7
            self._json(200, stats_summary(self.db_file, days=days))
            return

        if path.startswith("/go/"):
            slug = urllib.parse.unquote(path[4:]).strip().strip("/")
            # Reject nested paths, schemes, and anything outside the whitelist.
            if (not slug) or ("/" in slug) or (":" in slug) or ("\\" in slug):
                self._json(404, {"ok": False, "error": "unknown destination"})
                return
            dest = resolve_destination(slug)
            if not dest:
                self._json(404, {"ok": False, "error": "unknown destination"})
                return
            try:
                record_click(
                    slug,
                    src=query.get("src") or query.get("utm_medium") or "",
                    hook_id=query.get("hook") or query.get("hook_id") or "",
                    video_id=query.get("vid") or query.get("video_id") or "",
                    db_path=self.db_file,
                    utm_source=query.get("utm_source") or "",
                    utm_medium=query.get("utm_medium") or "",
                    utm_campaign=query.get("utm_campaign") or "",
                    utm_content=query.get("utm_content") or "",
                )
            except Exception as exc:
                self._json(500, {"ok": False, "error": str(exc)})
                return
            self._send(302, b"", "text/plain; charset=utf-8", extra={"Location": dest})
            return

        self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        self._json(405, {"ok": False, "error": "method not allowed"})


def make_server(
    host: str | None = None,
    port: int | None = None,
    db_file: str | Path | None = None,
) -> ThreadingHTTPServer:
    bind_host = host if host is not None else tracker_host()
    bind_port = tracker_port() if port is None else int(port)
    target = resolve_db_path(db_file)
    _connect(target).close()

    class BoundHandler(ClickTrackerHandler):
        db_file = target

    server = ThreadingHTTPServer((bind_host, bind_port), BoundHandler)
    server.db_file = target  # type: ignore[attr-defined]
    return server


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mercado 930 click tracker")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--db", default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    host = args.host or tracker_host()
    port = tracker_port() if args.port is None else int(args.port)
    server = make_server(host=host, port=port, db_file=args.db)
    print(f"click tracker listening on http://{host}:{port} db={server.db_file}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("click tracker stopped", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
