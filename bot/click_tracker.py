#!/usr/bin/env python3
"""Mercado 930 click-attribution tracker.

Lightweight stdlib HTTP + SQLite service. Redirects only to a fixed whitelist
so /go/<slug> cannot be used as an open redirect.

Usage:
  python3 bot/click_tracker.py
  CLICK_TRACKER_HOST=127.0.0.1 CLICK_TRACKER_PORT=8787 python3 bot/click_tracker.py

Env:
  CLICK_TRACKER_HOST        default 127.0.0.1
  CLICK_TRACKER_PORT        default 8787
  CLICK_DB_PATH             default bot/cache/clicks.sqlite
  CLICK_STATS_TOKEN         optional guard for GET /stats
  CLICK_IP_SALT             optional salt for SHA-256 IP hashing
  MERCADO930_TRACKER_URL    public HTTPS base (default https://207-246-95-46.sslip.io)
  CLICK_TRACKER_PUBLIC_URL  legacy alias for the same public base
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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
DEFAULT_IP_SALT = "mercado930-click-salt-v1"
BURST_WINDOW_SECONDS = 12.0

WHOP_URL = "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera"
WHOP_LIVE_URL = "https://whop.com/vglive/?a=andreshiguera"
CRUCIAL_URL = "https://dashboard.crucialmarkets.com/r/401491"
TRADINGVIEW_URL = "https://www.tradingview.com/?share_your_love=andreshiguera7777"
CALC_ES = "https://andygold777.github.io/mercado930/es/calculadora/"
CALC_EN = "https://andygold777.github.io/mercado930/calculator/"
TELEGRAM_URL = "https://t.me/mercado930"
EMPIEZA_ES = "https://andygold777.github.io/mercado930/empieza/"
START_EN = "https://andygold777.github.io/mercado930/start/"

# Exact slug -> destination. Query strings never choose the target.
DESTINATIONS: dict[str, str] = {
    "vg": WHOP_URL,
    "vglive": WHOP_LIVE_URL,
    "cm": CRUCIAL_URL,
    "tv": TRADINGVIEW_URL,
    "calc_es": CALC_ES,
    "calc_en": CALC_EN,
    "tg": TELEGRAM_URL,
    "empieza": EMPIEZA_ES,
    "start": START_EN,
}

ALLOWED_SLUGS = frozenset(DESTINATIONS)

BOT_UA_RE = re.compile(
    r"(bot|crawler|spider|google|youtube|facebookexternalhit|twitterbot|slackbot|"
    r"whatsapp|telegrambot|preview|headless|lighthouse|ahrefs|semrush|bingpreview|"
    r"applebot|yandex|baiduspider|duckduckbot|bytespider|gptbot|claudebot|"
    r"meta-externalagent|linkpreview|embedly|discordbot|mediapartners|adsbot|"
    r"google-safety|google-read-aloud|google-inspectiontool|storebot-google|"
    r"apis-google|feedfetcher-google|linkedinbot|pinterest|playwright|puppeteer|"
    r"selenium|phantomjs|x-card|cfnetwork|mj12bot|petalbot|blexbot|dotbot|"
    r"sogou|exabot|dataforseo)",
    re.IGNORECASE,
)

X_UNFURLER_UA_RE = re.compile(
    r"Macintosh; Intel Mac OS X 10_15_7.*AppleWebKit/605\.1\.15.*Version/17\.",
    re.IGNORECASE,
)

TEST_SRC_TAGS = frozenset({
    "audit", "test", "smoke", "audit_check", "deploy_check", "https_verify", "healthcheck",
})

CLI_UA_RE = re.compile(
    r"(curl/|wget/|python-urllib|python-requests|python-httpx|aiohttp|"
    r"go-http-client|java/|libwww-perl|okhttp|axios/|node-fetch|undici|scrapy|"
    r"mercado930-)",
    re.IGNORECASE,
)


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


def ip_salt() -> str:
    return (os.environ.get("CLICK_IP_SALT") or DEFAULT_IP_SALT).strip() or DEFAULT_IP_SALT


def hash_ip(raw_ip: str | None, salt: str | None = None) -> str:
    ip = (raw_ip or "").strip()
    if not ip:
        return ""
    if "," in ip:
        ip = ip.split(",", 1)[0].strip()
    if not ip:
        return ""
    effective_salt = (salt if salt is not None else ip_salt())
    return hashlib.sha256(f"{effective_salt}:{ip}".encode("utf-8")).hexdigest()[:16]


def classify_click_single(
    *,
    user_agent: str = "",
    src: str = "",
    utm_source: str = "",
    utm_medium: str = "",
) -> tuple[bool, str]:
    """Classify a single click from UA and test/audit tags (excluding multi-row bursts)."""
    if (
        (utm_source or "").strip().lower() in TEST_SRC_TAGS
        or (utm_medium or "").strip().lower() in TEST_SRC_TAGS
        or (src or "").strip().lower() in TEST_SRC_TAGS
    ):
        return True, "test_audit"
    ua = (user_agent or "").strip()
    if ua:
        if CLI_UA_RE.search(ua):
            return True, "ua_cli"
        if BOT_UA_RE.search(ua):
            return True, "ua_bot"
    return False, ""


def annotate_bot_clicks(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copies of click rows annotated with is_bot (bool) and bot_reason (str).

    Detects:
      - Stored is_bot=1 flags
      - Test/audit UTM tags
      - Known crawler/bot and curl/python CLI user-agents
      - Sub-5s multi-slug bursts (same ip_hash when present, else same utm_content/src)
    """
    annotated: list[dict[str, Any]] = []
    parsed_times: list[datetime | None] = []
    for row in rows:
        item = dict(row)
        is_bot = bool(item.get("is_bot"))
        reason = str(item.get("bot_reason") or "").strip()
        if not is_bot:
            flagged, single_reason = classify_click_single(
                user_agent=str(item.get("user_agent") or ""),
                src=str(item.get("src") or ""),
                utm_source=str(item.get("utm_source") or ""),
                utm_medium=str(item.get("utm_medium") or ""),
            )
            if flagged:
                is_bot = True
                reason = single_reason
        elif not reason:
            reason = "flagged"
        item["is_bot"] = is_bot
        item["bot_reason"] = reason
        annotated.append(item)
        parsed_times.append(_parse_click_ts(str(item.get("ts") or "")))

    # 1) Group by ip_hash (same IP hitting >=2 distinct slugs within BURST_WINDOW_SECONDS).
    ip_groups: dict[str, list[int]] = {}
    # 2) Group by (utm_content, src) EVEN when ip_hash is present, to catch distributed
    #    publish-time crawlers (e.g. Google/YouTube safety crawlers hitting links from
    #    multiple datacenter IPs within ~12s of publish).
    ctx_groups: dict[str, list[int]] = {}
    # 3) Track known bot timestamps per slug for X/Twitter unfurler correlation.
    bot_times_by_slug: dict[str, list[datetime]] = {}

    for idx, item in enumerate(annotated):
        ts_val = parsed_times[idx]
        if ts_val is None:
            continue
        if item["is_bot"] and item["bot_reason"] in {"ua_bot", "ua_cli", "flagged"}:
            bot_times_by_slug.setdefault(str(item.get("slug") or ""), []).append(ts_val)
        iph = str(item.get("ip_hash") or "").strip()
        if iph:
            ip_groups.setdefault(iph, []).append(idx)
        content = str(item.get("utm_content") or "").strip()
        src_val = str(item.get("src") or "").strip()
        if content or src_val:
            ctx_groups.setdefault(f"{content}|{src_val}", []).append(idx)

    # Same-IP multi-slug burst within BURST_WINDOW_SECONDS
    for indices in ip_groups.values():
        if len(indices) < 2:
            continue
        indices.sort(key=lambda i: parsed_times[i] or datetime.min.replace(tzinfo=timezone.utc))
        for pos, i in enumerate(indices):
            t_i = parsed_times[i]
            if t_i is None:
                continue
            window_indices = [i]
            slugs = {str(annotated[i].get("slug") or "")}
            for j in indices[pos + 1 :]:
                t_j = parsed_times[j]
                if t_j is None:
                    continue
                if (t_j - t_i).total_seconds() <= BURST_WINDOW_SECONDS:
                    window_indices.append(j)
                    slugs.add(str(annotated[j].get("slug") or ""))
                else:
                    break
            if len(slugs) >= 2:
                for idx in window_indices:
                    if not annotated[idx]["is_bot"]:
                        annotated[idx]["is_bot"] = True
                        annotated[idx]["bot_reason"] = "burst_5s"

    # Distributed publish-time burst: >=2 hits for the same (utm_content, src) within BURST_WINDOW_SECONDS
    # (either >=2 distinct slugs or >=2 distinct IPs/crawlers firing simultaneously on publish).
    for ctx_key, indices in ctx_groups.items():
        if len(indices) < 2:
            continue
        indices.sort(key=lambda i: parsed_times[i] or datetime.min.replace(tzinfo=timezone.utc))
        for pos, i in enumerate(indices):
            t_i = parsed_times[i]
            if t_i is None:
                continue
            window_indices = [i]
            slugs = {str(annotated[i].get("slug") or "")}
            ips = {str(annotated[i].get("ip_hash") or "")}
            for j in indices[pos + 1 :]:
                t_j = parsed_times[j]
                if t_j is None:
                    continue
                if (t_j - t_i).total_seconds() <= BURST_WINDOW_SECONDS:
                    window_indices.append(j)
                    slugs.add(str(annotated[j].get("slug") or ""))
                    ips.add(str(annotated[j].get("ip_hash") or ""))
                else:
                    break
            distinct_nonempty_ips = {ip for ip in ips if ip}
            if len(slugs) >= 2 or len(distinct_nonempty_ips) >= 2 or (len(window_indices) >= 2 and not distinct_nonempty_ips):
                for idx in window_indices:
                    if not annotated[idx]["is_bot"]:
                        annotated[idx]["is_bot"] = True
                        annotated[idx]["bot_reason"] = "burst_5s"

    # X/Twitter link-card unfurler detection (Safari 17 macOS unfurler on src=x, or hit within 15s of ua_bot on same slug)
    for idx, item in enumerate(annotated):
        if item["is_bot"]:
            continue
        ts_val = parsed_times[idx]
        if ts_val is None:
            continue
        src_low = str(item.get("src") or "").strip().lower()
        utm_low = str(item.get("utm_source") or "").strip().lower()
        ua = str(item.get("user_agent") or "")
        slug_val = str(item.get("slug") or "")
        if (src_low == "x" or utm_low == "x") and X_UNFURLER_UA_RE.search(ua):
            item["is_bot"] = True
            item["bot_reason"] = "link_unfurler"
            continue
        for bot_ts in bot_times_by_slug.get(slug_val, ()):
            if abs((ts_val - bot_ts).total_seconds()) <= 15.0:
                item["is_bot"] = True
                item["bot_reason"] = "crawler_adjacent"
                break

    return annotated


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
            utm_content TEXT NOT NULL DEFAULT '',
            user_agent TEXT NOT NULL DEFAULT '',
            ip_hash TEXT NOT NULL DEFAULT '',
            is_bot INTEGER NOT NULL DEFAULT 0,
            bot_reason TEXT NOT NULL DEFAULT ''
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
    """Idempotent ALTER TABLE for production DBs created before UTM or bot columns."""
    existing = {str(row[1]) for row in conn.execute("PRAGMA table_info(clicks)").fetchall()}
    migrations = (
        ("utm_source", "TEXT NOT NULL DEFAULT ''"),
        ("utm_medium", "TEXT NOT NULL DEFAULT ''"),
        ("utm_campaign", "TEXT NOT NULL DEFAULT ''"),
        ("utm_content", "TEXT NOT NULL DEFAULT ''"),
        ("user_agent", "TEXT NOT NULL DEFAULT ''"),
        ("ip_hash", "TEXT NOT NULL DEFAULT ''"),
        ("is_bot", "INTEGER NOT NULL DEFAULT 0"),
        ("bot_reason", "TEXT NOT NULL DEFAULT ''"),
    )
    for column, ddl in migrations:
        if column not in existing:
            conn.execute(f"ALTER TABLE clicks ADD COLUMN {column} {ddl}")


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
    user_agent: str = "",
    ip_hash: str = "",
) -> dict[str, Any]:
    """Insert one click row. Safe to call from the Telegram bot without HTTP."""
    dest = resolve_destination(slug)
    if not dest:
        raise ValueError(f"slug is not whitelisted: {slug}")
    path = resolve_db_path(db_path)
    now_utc = datetime.now(timezone.utc)
    stamp = now_utc.isoformat()
    norm_slug = slug.strip().lower()
    norm_src = str(src or "")[:120]
    norm_ua = str(user_agent or "")[:240]
    norm_ip_hash = str(ip_hash or "")[:32]
    norm_utm_source = str(utm_source or "")[:120]
    norm_utm_medium = str(utm_medium or "")[:120]
    norm_utm_campaign = str(utm_campaign or "")[:120]
    norm_utm_content = str(utm_content or "")[:180]

    is_bot, bot_reason = classify_click_single(
        user_agent=norm_ua,
        src=norm_src,
        utm_source=norm_utm_source,
        utm_medium=norm_utm_medium,
    )

    conn = _connect(path)
    try:
        if not is_bot and (norm_src.lower() == "x" or norm_utm_source.lower() == "x") and X_UNFURLER_UA_RE.search(norm_ua):
            is_bot = True
            bot_reason = "link_unfurler"

        if not is_bot:
            cutoff_iso = (now_utc - timedelta(seconds=BURST_WINDOW_SECONDS)).isoformat()
            peer_ids: set[int] = set()
            burst_tag = "burst_5s"
            if norm_ip_hash:
                ip_peers = conn.execute(
                    "SELECT id FROM clicks WHERE ts >= ? AND ip_hash = ? AND slug != ?",
                    (cutoff_iso, norm_ip_hash, norm_slug),
                ).fetchall()
                for r in ip_peers:
                    peer_ids.add(int(r["id"]))
            if norm_utm_content or norm_src:
                ctx_peers = conn.execute(
                    "SELECT id FROM clicks WHERE ts >= ? AND utm_content = ? AND src = ? AND (slug != ? OR (ip_hash != '' AND ip_hash != ?))",
                    (cutoff_iso, norm_utm_content, norm_src, norm_slug, norm_ip_hash),
                ).fetchall()
                if ctx_peers:
                    burst_tag = "burst_5s"
                    for r in ctx_peers:
                        peer_ids.add(int(r["id"]))
            if peer_ids:
                is_bot = True
                bot_reason = burst_tag
                conn.executemany(
                    "UPDATE clicks SET is_bot = 1, bot_reason = CASE WHEN bot_reason = '' THEN ? ELSE bot_reason END WHERE id = ?",
                    [(burst_tag, pid) for pid in peer_ids],
                )

        cur = conn.execute(
            """
            INSERT INTO clicks (
                ts, slug, src, hook_id, video_id,
                utm_source, utm_medium, utm_campaign, utm_content,
                user_agent, ip_hash, is_bot, bot_reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                stamp,
                norm_slug,
                norm_src,
                str(hook_id or "")[:120],
                str(video_id or "")[:64],
                norm_utm_source,
                norm_utm_medium,
                norm_utm_campaign,
                norm_utm_content,
                norm_ua,
                norm_ip_hash,
                1 if is_bot else 0,
                bot_reason,
            ),
        )
        conn.commit()
        row_id = int(cur.lastrowid or 0)
    finally:
        conn.close()
    return {
        "id": row_id,
        "ts": stamp,
        "slug": norm_slug,
        "src": norm_src,
        "hook_id": str(hook_id or ""),
        "video_id": str(video_id or ""),
        "utm_source": norm_utm_source,
        "utm_medium": norm_utm_medium,
        "utm_campaign": norm_utm_campaign,
        "utm_content": norm_utm_content,
        "user_agent": norm_ua,
        "ip_hash": norm_ip_hash,
        "is_bot": is_bot,
        "bot_reason": bot_reason,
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
                   utm_source, utm_medium, utm_campaign, utm_content,
                   user_agent, ip_hash, is_bot, bot_reason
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
    annotated = annotate_bot_clicks(rows)
    by_slug: dict[str, int] = {}
    human_by_slug: dict[str, int] = {}
    bot_by_slug: dict[str, int] = {}
    bot_reasons: dict[str, int] = {}
    by_src: dict[str, int] = {}
    by_hook: dict[str, int] = {}
    by_utm_content: dict[str, int] = {}
    by_utm_source: dict[str, int] = {}
    by_utm_medium: dict[str, int] = {}
    by_utm_campaign: dict[str, int] = {}
    human_total = 0
    bot_total = 0
    for row in annotated:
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
        if row.get("is_bot"):
            bot_total += 1
            bot_by_slug[slug] = bot_by_slug.get(slug, 0) + 1
            br = str(row.get("bot_reason") or "flagged")
            bot_reasons[br] = bot_reasons.get(br, 0) + 1
        else:
            human_total += 1
            human_by_slug[slug] = human_by_slug.get(slug, 0) + 1
    payload: dict[str, Any] = {
        "ok": True,
        "total": len(annotated),
        "human_total": human_total,
        "bot_total": bot_total,
        "by_slug": dict(sorted(by_slug.items(), key=lambda kv: (-kv[1], kv[0]))),
        "human_by_slug": dict(sorted(human_by_slug.items(), key=lambda kv: (-kv[1], kv[0]))),
        "bot_by_slug": dict(sorted(bot_by_slug.items(), key=lambda kv: (-kv[1], kv[0]))),
        "bot_reasons": dict(sorted(bot_reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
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


def _extract_client_ip(handler: BaseHTTPRequestHandler) -> str:
    xff = (handler.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",", 1)[0].strip()
    xri = (handler.headers.get("X-Real-IP") or "").strip()
    if xri:
        return xri
    addr = getattr(handler, "client_address", None)
    if isinstance(addr, tuple) and addr:
        return str(addr[0] or "")
    return ""


class ClickTrackerHandler(BaseHTTPRequestHandler):
    db_file: Path = DEFAULT_DB

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write(f"{self.address_string()} - {fmt % args}\n")

    def _send(self, code: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        for key, value in (extra or {}).items():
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
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = _query_map(parsed.query)

        if path == "/health":
            self._json(200, {"ok": True, "service": "mercado930-click-tracker"})
            return

        if path == "/stats":
            if not _authorized_stats(self, query):
                self._json(401, {"ok": False, "error": "unauthorized"})
                return
            days_arg: int | None = None
            raw_days = (query.get("days") or "").strip()
            if raw_days:
                try:
                    days_arg = max(1, int(raw_days))
                except ValueError:
                    days_arg = None
            self._json(200, stats_summary(self.db_file, days=days_arg))
            return

        if path.startswith("/go/"):
            slug = path[4:].strip().lower()
            if "/" in slug or not slug:
                self._json(404, {"ok": False, "error": "unknown_slug"})
                return
            dest = resolve_destination(slug)
            if not dest:
                self._json(404, {"ok": False, "error": "unknown_slug"})
                return
            ua = (self.headers.get("User-Agent") or "").strip()
            client_ip = _extract_client_ip(self)
            record_click(
                slug=slug,
                src=query.get("src", ""),
                hook_id=query.get("hook", "") or query.get("hook_id", ""),
                video_id=query.get("vid", "") or query.get("video_id", ""),
                db_path=self.db_file,
                utm_source=query.get("utm_source", ""),
                utm_medium=query.get("utm_medium", ""),
                utm_campaign=query.get("utm_campaign", ""),
                utm_content=query.get("utm_content", ""),
                user_agent=ua,
                ip_hash=hash_ip(client_ip),
            )
            self._send(
                302,
                b"",
                "text/plain; charset=utf-8",
                extra={"Location": dest, "Referrer-Policy": "no-referrer"},
            )
            return

        self._json(404, {"ok": False, "error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        self._json(405, {"ok": False, "error": "method_not_allowed"})


def make_server(
    host: str | None = None,
    port: int | None = None,
    db_file: str | Path | None = None,
) -> ThreadingHTTPServer:
    bind_host = host if host is not None else tracker_host()
    bind_port = port if port is not None else tracker_port()
    target_db = resolve_db_path(db_file)
    _connect(target_db).close()

    class BoundHandler(ClickTrackerHandler):
        pass

    BoundHandler.db_file = target_db
    server = ThreadingHTTPServer((bind_host, bind_port), BoundHandler)
    server.db_file = target_db  # type: ignore[attr-defined]
    return server


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mercado 930 click-attribution tracker")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--backfill", action="store_true", help="Re-run bot classification across existing DB rows")
    parser.add_argument("--db", default=None)
    return parser.parse_args(argv)




def backfill_bot_flags(db_path: str | Path | None = None) -> dict[str, int]:
    """Re-classify all existing rows in clicks.db without deleting any raw row."""
    path = resolve_db_path(db_path)
    conn = _connect(path)
    try:
        raw_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, ts, slug, src, hook_id, video_id,
                       utm_source, utm_medium, utm_campaign, utm_content,
                       user_agent, ip_hash, is_bot, bot_reason
                FROM clicks
                ORDER BY id ASC
                """
            ).fetchall()
        ]
        before_bots = sum(1 for r in raw_rows if int(r.get("is_bot") or 0) != 0)
        # Re-evaluate from scratch (preserving only explicit ua/test/burst/unfurler rules)
        reset_rows = [dict(r, is_bot=0, bot_reason="") for r in raw_rows]
        annotated = annotate_bot_clicks(reset_rows)
        updates: list[tuple[int, str, int]] = []
        for orig, ann in zip(raw_rows, annotated):
            new_flag = 1 if ann["is_bot"] else 0
            new_reason = str(ann["bot_reason"] or "")
            if int(orig.get("is_bot") or 0) != new_flag or str(orig.get("bot_reason") or "") != new_reason:
                updates.append((new_flag, new_reason, int(orig["id"])))
        if updates:
            conn.executemany(
                "UPDATE clicks SET is_bot = ?, bot_reason = ? WHERE id = ?",
                updates,
            )
            conn.commit()
        after_bots = sum(1 for a in annotated if a["is_bot"])
        return {
            "total": len(raw_rows),
            "before_bots": before_bots,
            "after_bots": after_bots,
            "after_human": len(raw_rows) - after_bots,
            "updated": len(updates),
        }
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    server = make_server(host=args.host, port=args.port, db_file=args.db)
    host, port = server.server_address[:2]
    print(f"click tracker listening on http://{host}:{port} db={server.db_file}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
