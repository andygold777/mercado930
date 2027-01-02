#!/usr/bin/env python3
"""VG Sniper Demo Challenge Standalone Daily Shorts Series (Mercado 930 ES + TikTok EN).

COMPLETELY SEPARATE video format from Coach Zuri lesson clips:
  - ZERO Coach Zuri footage or voice (Zuri clips stay pure lessons).
  - Animated real 1-minute market candlestick chart (Yahoo Finance ^DJI / ^NDX / ^GSPC)
    of the actual trade window with entry, stop, and exit markers (or clean animated
    P/L timeline fallback if market candles are unavailable — never invents prices).
  - Animated scoreboard (SALDO, HOY $/%, OPERACIONES x/2, TOTAL, rule status),
    running equity-curve sparkline since Dec 26, and rules checklist.
  - Energetic TTS narration (es-MX-JorgeNeural / en-US-AndrewNeural) with exact
    WordBoundary-synced burned-in captions.
  - Optional small non-speaking muted reaction PiP corner loop (zero Higgsfield,
    never shows Andres's face speaking).
  - Dedicated YouTube playlist "Reto demo $500 con las reglas de Zuri" (never added
    to the "Método Zuri" training playlists).

Read-only scoreboard sources:
  - node /opt/vg-sniper/stats.mjs --footage: trade details.
  - 127.0.0.1:8788/health on trade4me-vps: real broker balance. Only balance,
    equity, openPositions and weeklyPnl are read (sanitized on remote host).

Guardrails:
  - Strictly read-only against Trade4Me; NEVER touches trade4me-copier.service.
  - Strictly blocks account numbers, emails, webhook URLs/secrets, and Telegram
    signal channel links from ever entering parsed state, overlays, or copy.
  - Persistent "Cuenta DEMO. Solo educativo." (ES) / "DEMO account. Educational only." (EN).
  - Zero profit promises, single CTA ("en el perfil", never "en bio").
"""
from __future__ import annotations

import asyncio
import base64
import difflib
import datetime as dt
import json
import logging
import math
import os
import shutil
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any, Callable

import unicodedata
import urllib.parse
import urllib.request
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import multiclip_engine as me  # noqa: E402
import zuri_live_clipper as zlc  # noqa: E402

W = 1080
H = 1920
FPS = 30

PIP_SIZE = 136
PIP_X = W - 40 - PIP_SIZE
PIP_Y = 24

DEFAULT_SSH_HOST = "trade4me-vps"
DEFAULT_STATS_CMD = "node /opt/vg-sniper/stats.mjs --footage"
CHALLENGE_START_DATE = dt.date(2026, 12, 26)
CHALLENGE_START_BALANCE_USD = 500.0
MAX_TRADES_PER_DAY = 2
RISK_PER_TRADE_PCT = 1.0
DAILY_TARGET_PCT = 1.0
DAILY_LOSS_LIMIT_PCT = 2.0

EMPIEZA_URL_ES = "https://andygold777.github.io/mercado930/empieza/"
START_URL_EN = "https://andygold777.github.io/mercado930/start/"
TRACKER_BASE = "https://207-246-95-46.sslip.io/go"

DEMO_DISCLAIMER_ES = "Cuenta DEMO. Solo educativo."
DEMO_DISCLAIMER_EN = "DEMO account. Educational only."
AFFILIATE_DISCLOSURE_ES = (
    "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti."
)
AFFILIATE_DISCLOSURE_EN = (
    "Some links are affiliate links, and I may earn a commission at no extra cost to you."
)

CHALLENGE_PLAYLIST_TITLE = "Reto demo $500 con las reglas de Zuri"
CHALLENGE_PLAYLIST_DESCRIPTION = (
    "Seguimiento diario y honesto de la cuenta DEMO de $500 operando la apertura "
    "9:30 NY con las reglas de Coach Zuri: 1% de riesgo por operación, meta +1% "
    "diaria, máximo 2 operaciones y límite diario de 2%. Cuenta DEMO. Solo educativo."
)
DEFAULT_CHALLENGE_PLAYLIST_STATE_PATH = (
    REPO_ROOT / "automation" / "state" / "challenge_playlist_state.json"
)

TTS_VOICE_ES = "es-MX-JorgeNeural"
TTS_VOICE_EN = "en-US-AndrewNeural"
TTS_RATE_ES = "+10%"
TTS_RATE_EN = "+7%"

# Higgsfield ElevenLabs v4 Turbo conversational male voice (preset: Cillian)
HIGGSFIELD_VOICE_NAME = "Cillian"
HIGGSFIELD_VOICE_ID_ES = "d8ba9f14-8a24-44db-932b-99e16c45bd32"
HIGGSFIELD_VOICE_ID_EN = "d8ba9f14-8a24-44db-932b-99e16c45bd32"
HIGGSFIELD_AUDIO_MODEL = "elevenlabs_v4_turbo"
_LOG = logging.getLogger(__name__)

# Fixed US equity/index market holidays relevant to trading-day counting
US_MARKET_HOLIDAYS: set[tuple[int, int]] = {
    (1, 1),    # New Year's Day
    (7, 4),    # Independence Day
    (12, 25),  # Christmas Day
}

# Symbol -> Yahoo Finance candidate tickers for real 1-minute market candles
MARKET_TICKER_CANDIDATES: dict[str, tuple[str, ...]] = {
    "US30": ("^DJI", "YM=F"),
    "NAS100": ("^NDX", "NQ=F"),
    "SPX": ("^GSPC", "ES=F"),
}

# Strict privacy leak detector (never allow private Trade4Me identifiers in public output)
_PRIVATE_DATA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email_address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("account_number", re.compile(r"\b(?:account|acct|cuenta|login)\s*(?:#|no\.?|num\.?|id)?\s*[:=]?\s*\d{4,}", re.IGNORECASE)),
    ("webhook_or_secret", re.compile(r"(?:webhook|hooks\.|ngrok|api[_-]?key|secret|bearer\s+[A-Za-z0-9._-]{8,}|token=[A-Za-z0-9._-]{6,})", re.IGNORECASE)),
    ("telegram_signal_link", re.compile(r"(?:t\.me/(?:\+|joinchat/)|the\s+atm\s+signals)", re.IGNORECASE)),
)

_SUMMARY_RE = re.compile(
    r"Sample\s+Size:\s*(?P<count>\d+)\s*trades?\s*\|\s*"
    r"Win\s+Rate:\s*(?P<win_rate>[+-]?\d+(?:\.\d+)?)%\s*\|\s*"
    r"Total:\s*(?P<pts>[+-]?\d+(?:\.\d+)?)\s*pts\s*\((?P<usd>[+-]?\$?\d+(?:\.\d+)?)\)\s*\|\s*"
    r"Max\s+DD:\s*(?P<dd>[+-]?\$?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_TRADE_LINE_RE = re.compile(
    r"^#(?P<idx>\d+)\s*\[(?P<date>\d{4}-\d{2}-\d{2})\]\s+"
    r"(?P<symbol>[A-Z0-9]+)\s+(?P<side>BUY|SELL)\s*"
    r"(?:\((?P<tag>[^)]+)\))?\s*->\s*"
    r"(?P<pts>[+-]?\d+(?:\.\d+)?)\s*pts\s*\|\s*"
    r"(?P<usd>[+-]?\$?\d+(?:\.\d+)?)"
    r"(?:\s*\[(?P<note>[^\]]+)\])?\s*$",
    re.IGNORECASE,
)

_ES_MONTHS = (
    "", "ENE", "FEB", "MAR", "ABR", "MAY", "JUN",
    "JUL", "AGO", "SEP", "OCT", "NOV", "DIC",
)
_EN_MONTHS = (
    "", "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
)

BROKER_HEALTH_FIELDS = ("balance", "equity", "openPositions", "weeklyPnl")

# Sanitize on the VPS so account identifiers in /health never cross SSH.
_BROKER_REMOTE_JS = r"""
(async () => {
  const fs = require('fs');
  try {
    const r = await fetch('http://127.0.0.1:8788/health');
    if (!r.ok) throw new Error('health');
    const j = await r.json();
    const health = {};
    for (const k of ['balance','equity','openPositions','weeklyPnl']) health[k] = j[k];
    if (Array.isArray(health.openPositions)) health.openPositions = health.openPositions.length;
    const history = fs.readFileSync('/opt/vg-sniper/trades_journal.jsonl','utf8')
      .split('\n').filter(l => l.trim()).map(l => {
        const t = JSON.parse(l);
        return {
          date: t.dateEt || String(t.tsUtc || '').slice(0,10),
          balanceAfter: t.balanceAfter ?? null
        };
      });
    process.stdout.write(JSON.stringify({health, history}));
  } catch (e) {
    process.stderr.write('Sanitized VG Sniper broker fetch failed\n');
    process.exit(1);
  }
})();
"""
DEFAULT_BROKER_CMD = (
    'echo "' + base64.b64encode(_BROKER_REMOTE_JS.encode()).decode() + '" | base64 -d | node -'
)


def _parse_usd(raw: str) -> float:
    cleaned = str(raw or "").strip().replace("$", "").replace(",", "")
    return float(cleaned)


def _fmt_signed_usd(val: float) -> str:
    if abs(val) < 0.005:
        return "$0.00"
    sign = "+" if val > 0 else "-"
    return f"{sign}${abs(val):.2f}"


def _fmt_signed_pct(val: float) -> str:
    if abs(val) < 0.005:
        return "0.00%"
    sign = "+" if val > 0 else "-"
    return f"{sign}{abs(val):.2f}%"


def find_private_data_leaks(text: str) -> list[str]:
    """Return any detected private identifier categories in text."""
    leaks: list[str] = []
    if not text:
        return leaks
    for label, pat in _PRIVATE_DATA_PATTERNS:
        if pat.search(text):
            leaks.append(label)
    return leaks


def assert_no_private_data(text: str, *, context: str = "output") -> None:
    leaks = find_private_data_leaks(text)
    if leaks:
        raise ValueError(f"Privacy violation in {context}: detected {leaks}")


def parse_footage_stats(raw_text: str) -> dict[str, Any]:
    """Parse output of `node /opt/vg-sniper/stats.mjs --footage` into clean structured data."""
    assert_no_private_data(raw_text, context="vg_sniper_footage_stats")
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    summary_m = None
    for ln in lines:
        m = _SUMMARY_RE.search(ln)
        if m:
            summary_m = m
            break
    if summary_m is None:
        raise ValueError("Could not parse summary header from VG Sniper --footage output")

    trades: list[dict[str, Any]] = []
    for ln in lines:
        m = _TRADE_LINE_RE.match(ln)
        if not m:
            continue
        trades.append({
            "index": int(m.group("idx")),
            "date": m.group("date"),
            "symbol": m.group("symbol").upper(),
            "side": m.group("side").upper(),
            "tag": (m.group("tag") or "").strip(),
            "pts": float(m.group("pts")),
            "usd": _parse_usd(m.group("usd")),
            "note": (m.group("note") or "").strip(),
        })

    return {
        "sample_size": int(summary_m.group("count")),
        "win_rate_pct": float(summary_m.group("win_rate")),
        "total_pts": float(summary_m.group("pts")),
        "total_usd": _parse_usd(summary_m.group("usd")),
        "max_dd_usd": _parse_usd(summary_m.group("dd")),
        "trades": trades,
    }


def _money_value(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Invalid or missing VG Sniper broker field: {field}")
    return float(value)


def parse_broker_data(raw: Any) -> dict[str, Any]:
    """Return only whitelisted broker values; never expose the input in errors."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        raise ValueError("Invalid VG Sniper broker response") from None
    if not isinstance(data, dict) or not isinstance(data.get("health"), dict):
        raise ValueError("Invalid VG Sniper broker response")
    h = data["health"]
    health: dict[str, Any] = {}
    for k in BROKER_HEALTH_FIELDS:
        v = h.get(k)
        if k == "openPositions" and isinstance(v, list):
            v = len(v)
        health[k] = _money_value(v, k)
    if health["balance"] < 0:
        raise ValueError("Invalid VG Sniper broker field: balance")
    if health["openPositions"] < 0 or not float(health["openPositions"]).is_integer():
        raise ValueError("Invalid VG Sniper broker field: openPositions")
    health["openPositions"] = int(health["openPositions"])

    history_raw = data.get("history")
    if not isinstance(history_raw, list):
        raise ValueError("Missing VG Sniper broker balance history")
    history: list[dict[str, Any]] = []
    for item in history_raw:
        if not isinstance(item, dict):
            raise ValueError("Invalid VG Sniper broker balance history")
        try:
            day = dt.date.fromisoformat(str(item.get("date"))).isoformat()
        except ValueError:
            raise ValueError("Invalid date in VG Sniper broker balance history") from None
        history.append({
            "date": day,
            "balanceAfter": _money_value(item.get("balanceAfter"), "balanceAfter"),
        })
    history.sort(key=lambda x: x["date"])
    return {"health": health, "history": history}


def fetch_vg_sniper_broker(
    *,
    ssh_host: str = DEFAULT_SSH_HOST,
    timeout: int = 20,
) -> dict[str, Any]:
    """Read-only fetch of the real broker balance, sanitized on the remote host."""
    try:
        proc = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", ssh_host, DEFAULT_BROKER_CMD],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError):
        raise RuntimeError("Read-only VG Sniper broker fetch failed") from None
    if proc.returncode != 0:
        raise RuntimeError(f"Read-only VG Sniper broker fetch failed (rc={proc.returncode})")
    return parse_broker_data(proc.stdout)


def fetch_vg_sniper_stats(
    *,
    ssh_host: str = DEFAULT_SSH_HOST,
    stats_cmd: str = DEFAULT_STATS_CMD,
    timeout: int = 20,
) -> dict[str, Any]:
    """Read-only SSH fetch of anonymized trades and the real broker balance."""
    proc = subprocess.run(
        ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", ssh_host, stats_cmd],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Read-only VG Sniper stats fetch failed (rc={proc.returncode}): {proc.stderr.strip()}"
        )
    stats = parse_footage_stats(proc.stdout)
    stats["broker"] = fetch_vg_sniper_broker(ssh_host=ssh_host, timeout=timeout)
    return stats


def assert_challenge_hooks_match(
    spec: dict[str, Any],
    planned: dict[str, Any],
    actual: dict[str, Any],
) -> None:
    """Reject stale editorial hooks when the broker scoreboard differs from the saved plan."""
    keys = ("day_number", "balance_usd", "day_pnl_usd", "day_pnl_pct", "running_pnl_pct")
    changed = []
    for k in keys:
        try:
            same = abs(float(planned[k]) - float(actual[k])) < 0.005
        except (KeyError, TypeError, ValueError):
            same = False
        if not same:
            changed.append(k)
    if changed:
        raise ValueError(
            "Challenge scoreboard does not match broker data; rebuild the scoreboard "
            "and check the hooks. Mismatched fields: " + ", ".join(changed)
        )


def compute_trading_day_number(
    episode_date: dt.date,
    *,
    start_date: dt.date = CHALLENGE_START_DATE,
) -> int:
    """Count trading days (Mon-Fri excluding major US holidays) from start_date through episode_date."""
    if episode_date < start_date:
        raise ValueError(f"episode_date {episode_date} precedes start_date {start_date}")
    count = 0
    cur = start_date
    while cur <= episode_date:
        if cur.weekday() < 5 and (cur.month, cur.day) not in US_MARKET_HOLIDAYS:
            count += 1
        cur += dt.timedelta(days=1)
    return max(1, count)


def _date_short_labels(d: dt.date) -> tuple[str, str]:
    return f"{d.day} {_ES_MONTHS[d.month]}", f"{_EN_MONTHS[d.month]} {d.day}"


def build_challenge_scoreboard(
    stats: dict[str, Any],
    *,
    episode_date: dt.date | None = None,
    start_date: dt.date = CHALLENGE_START_DATE,
    start_balance_usd: float = CHALLENGE_START_BALANCE_USD,
) -> dict[str, Any]:
    """Build exact, honest daily episode scoreboard directly from parsed --footage + broker stats."""
    trades = list(stats.get("trades") or [])
    if episode_date is None:
        if trades:
            latest_str = max(str(t["date"]) for t in trades)
            episode_date = dt.date.fromisoformat(latest_str)
        else:
            episode_date = dt.datetime.now(dt.timezone(dt.timedelta(hours=-4))).date()

    ep_iso = episode_date.isoformat()
    day_num = compute_trading_day_number(episode_date, start_date=start_date)

    trades_through_day = [t for t in trades if str(t.get("date", "")) <= ep_iso]
    prior_trades = [t for t in trades if str(t.get("date", "")) < ep_iso]
    day_trades = [t for t in trades if str(t.get("date", "")) == ep_iso]

    prior_pnl_usd = round(sum(float(t["usd"]) for t in prior_trades), 2)
    prior_balance_usd = round(start_balance_usd + prior_pnl_usd, 2)

    day_pnl_usd = round(sum(float(t["usd"]) for t in day_trades), 2)
    day_pnl_pts = round(sum(float(t["pts"]) for t in day_trades), 2)
    broker = parse_broker_data(stats["broker"]) if "broker" in stats else None
    later_hist: list[dict[str, Any]] = []

    equity_curve: list[dict[str, Any]] = []
    start_es, start_en = _date_short_labels(start_date)
    equity_curve.append({
        "date": start_date.isoformat(),
        "label_es": start_es,
        "label_en": start_en,
        "balance": round(start_balance_usd, 2),
    })

    if broker is not None:
        history = broker["history"]
        prior_hist = [h for h in history if h["date"] < ep_iso]
        through_hist = [h for h in history if h["date"] <= ep_iso]
        later_hist = [h for h in history if h["date"] > ep_iso]
        if prior_trades and not prior_hist:
            raise ValueError("Missing broker balance before the episode date")
        if trades_through_day and not through_hist:
            raise ValueError("Missing broker balance history through the episode date")
        prior_balance_usd = round(
            prior_hist[-1]["balanceAfter"] if prior_hist else start_balance_usd, 2
        )
        if later_hist:
            balance_usd = round(
                through_hist[-1]["balanceAfter"] if through_hist else start_balance_usd, 2
            )
        else:
            balance_usd = round(broker["health"]["balance"], 2)
        day_pnl_usd = round(balance_usd - prior_balance_usd, 2)
        running_pnl_usd = round(balance_usd - start_balance_usd, 2)

        # Build running equity curve per trading day through episode_date
        by_day_bal: dict[str, float] = {}
        for h in through_hist:
            by_day_bal[h["date"]] = round(float(h["balanceAfter"]), 2)
        if not later_hist:
            by_day_bal[ep_iso] = balance_usd
        cur = start_date + dt.timedelta(days=1)
        last_bal = round(start_balance_usd, 2)
        while cur <= episode_date:
            if cur.weekday() < 5 and (cur.month, cur.day) not in US_MARKET_HOLIDAYS:
                iso = cur.isoformat()
                if iso in by_day_bal:
                    last_bal = by_day_bal[iso]
                l_es, l_en = _date_short_labels(cur)
                equity_curve.append({
                    "date": iso,
                    "label_es": l_es,
                    "label_en": l_en,
                    "balance": last_bal,
                })
            cur += dt.timedelta(days=1)
    else:
        running_pnl_usd = round(sum(float(t["usd"]) for t in trades_through_day), 2)
        balance_usd = round(start_balance_usd + running_pnl_usd, 2)
        bal_running = round(start_balance_usd, 2)
        by_day_pnl: dict[str, float] = {}
        for t in trades_through_day:
            d_iso = str(t["date"])
            by_day_pnl[d_iso] = round(by_day_pnl.get(d_iso, 0.0) + float(t["usd"]), 2)
        cur = start_date + dt.timedelta(days=1)
        while cur <= episode_date:
            if cur.weekday() < 5 and (cur.month, cur.day) not in US_MARKET_HOLIDAYS:
                iso = cur.isoformat()
                bal_running = round(bal_running + by_day_pnl.get(iso, 0.0), 2)
                l_es, l_en = _date_short_labels(cur)
                equity_curve.append({
                    "date": iso,
                    "label_es": l_es,
                    "label_en": l_en,
                    "balance": bal_running,
                })
            cur += dt.timedelta(days=1)

    day_pnl_pct = round((day_pnl_usd / prior_balance_usd) * 100.0, 2) if prior_balance_usd > 0 else 0.0
    running_pnl_pct = round((running_pnl_usd / start_balance_usd) * 100.0, 2) if start_balance_usd > 0 else 0.0

    trades_taken = len(day_trades)
    symbols: list[str] = []
    for t in day_trades:
        sym = str(t.get("symbol") or "").upper()
        if sym and sym not in symbols:
            symbols.append(sym)
    notes = [str(t.get("note") or "").strip() for t in day_trades if t.get("note")]
    be_protected = any("be" in n.lower() for n in notes)

    if trades_taken == 0:
        outcome_kind = "no_trade"
        rule_status_es = "SIN ENTRADA · PACIENCIA"
        rule_status_en = "NO TRADE · PATIENCE"
    elif day_pnl_pct >= DAILY_TARGET_PCT:
        outcome_kind = "target_hit"
        rule_status_es = "META +1% CUMPLIDA"
        rule_status_en = "+1% TARGET HIT"
    elif day_pnl_pct <= -DAILY_LOSS_LIMIT_PCT:
        outcome_kind = "loss_limit_hit"
        rule_status_es = "LÍMITE -2% · FIN DÍA"
        rule_status_en = "-2% LIMIT · STOPPED"
    elif be_protected and abs(day_pnl_pct) <= 0.10:
        outcome_kind = "be_protected"
        rule_status_es = "BE PROTEGIDO"
        rule_status_en = "BE PROTECTED"
    elif day_pnl_usd > 0:
        outcome_kind = "green_day"
        rule_status_es = "DÍA EN VERDE"
        rule_status_en = "GREEN DAY"
    else:
        outcome_kind = "stop_respected"
        rule_status_es = "DENTRO DEL LÍMITE DIARIO DE 2%"
        rule_status_en = "WITHIN 2% DAILY LOSS LIMIT"

    sym_str = "/".join(symbols) if symbols else "US30/NAS100"
    if outcome_kind == "target_hit":
        cold_open_es = f"Día {day_num}: {_fmt_signed_pct(day_pnl_pct)} en {sym_str}. Meta del 1% y pantalla cerrada."
        cold_open_en = f"Day {day_num}: {_fmt_signed_pct(day_pnl_pct)} on {sym_str}. Hit +1% target and walked away."
    elif outcome_kind == "loss_limit_hit":
        cold_open_es = f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. El límite del 2% cerró la sesión."
        cold_open_en = f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. The 2% daily limit ended the session."
    elif outcome_kind == "stop_respected":
        cold_open_es = f"Día {day_num}: la regla me sacó con {_fmt_signed_usd(day_pnl_usd)}"
        cold_open_en = f"Day {day_num}: the rule stopped me at {_fmt_signed_usd(day_pnl_usd)}"
    elif outcome_kind == "be_protected":
        cold_open_es = f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. Capital protegido en empate."
        cold_open_en = f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. Breakeven protected capital."
    elif outcome_kind == "green_day":
        cold_open_es = f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. Disciplina a las 9:30 NY."
        cold_open_en = f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. Discipline at 9:30 NY."
    else:
        cold_open_es = f"Día {day_num}: 0 operaciones. Sin confirmación no se entra."
        cold_open_en = f"Day {day_num}: 0 trades. No confirmation, no entry."

    date_es, date_en = _date_short_labels(episode_date)
    sb: dict[str, Any] = {
        "day_number": day_num,
        "episode_date": ep_iso,
        "date_label_es": date_es,
        "date_label_en": date_en,
        "start_date": start_date.isoformat(),
        "start_balance_usd": round(start_balance_usd, 2),
        "previous_balance_usd": round(prior_balance_usd, 2),
        "balance_usd": balance_usd,
        "day_pnl_usd": day_pnl_usd,
        "day_pnl_pts": day_pnl_pts,
        "day_pnl_pct": day_pnl_pct,
        "running_pnl_usd": running_pnl_usd,
        "running_pnl_pct": running_pnl_pct,
        "trades_taken": trades_taken,
        "max_trades_per_day": MAX_TRADES_PER_DAY,
        "total_trades": len(trades_through_day),
        "symbols_traded": symbols,
        "outcome_kind": outcome_kind,
        "rule_status_es": rule_status_es,
        "rule_status_en": rule_status_en,
        "cold_open_es": cold_open_es,
        "cold_open_en": cold_open_en,
        "loop_teaser_es": f"¿Qué pasa en el Día {day_num + 1}? Mañana a las 9:30 NY.",
        "loop_teaser_en": f"What happens on Day {day_num + 1}? Tomorrow at 9:30 NY.",
        "day_trades": day_trades,
        "equity_curve": equity_curve,
        "balance_source": "broker" if broker is not None else "journal",
    }
    if broker is not None and not later_hist:
        sb["broker_equity_usd"] = round(broker["health"]["equity"], 2)
        sb["broker_open_positions"] = broker["health"]["openPositions"]
        sb["broker_weekly_pnl_usd"] = round(broker["health"]["weeklyPnl"], 2)
    return sb


def refresh_challenge_scoreboard_from_broker(
    planned_scoreboard: dict[str, Any],
    *,
    ssh_host: str = DEFAULT_SSH_HOST,
    stats_cmd: str = DEFAULT_STATS_CMD,
) -> dict[str, Any]:
    """Refresh scoreboard from live read-only broker data for the planned episode date."""
    ep_str = str(planned_scoreboard.get("episode_date") or "").strip()
    ep_date = dt.date.fromisoformat(ep_str) if ep_str else None
    stats = fetch_vg_sniper_stats(ssh_host=ssh_host, stats_cmd=stats_cmd)
    return build_challenge_scoreboard(stats, episode_date=ep_date)


# ---------------------------------------------------------------------------
# Real Market 1-Minute Candle Fetcher (Yahoo Finance, never invents prices)
# ---------------------------------------------------------------------------
def _et_offset_for_date(d: dt.date) -> dt.timedelta:
    """Return US Eastern UTC offset (-4h EDT Mar 2nd Sun .. Nov 1st Sun, else -5h EST)."""
    # 2nd Sunday of March
    mar1 = dt.date(d.year, 3, 1)
    dst_start = mar1 + dt.timedelta(days=(6 - mar1.weekday()) % 7 + 7)
    # 1st Sunday of November
    nov1 = dt.date(d.year, 11, 1)
    dst_end = nov1 + dt.timedelta(days=(6 - nov1.weekday()) % 7)
    if dst_start <= d < dst_end:
        return dt.timedelta(hours=-4)
    return dt.timedelta(hours=-5)


def fetch_real_trade_candles(
    symbol: str,
    episode_date: str,
    *,
    window_start_et: str = "09:30",
    window_end_et: str = "10:00",
    timeout: int = 15,
    http_get: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Fetch real 1-minute OHLC candles for the trade window from Yahoo Finance.

    Verifies timestamps match episode_date and cover the requested ET window.
    If real candles cannot be obtained, returns source='pl_timeline_fallback' with
    an empty candle list — NEVER fabricates prices.
    """
    sym_u = str(symbol or "US30").upper().strip()
    candidates = MARKET_TICKER_CANDIDATES.get(sym_u, ("^DJI",))
    d = dt.date.fromisoformat(str(episode_date))
    et_tz = dt.timezone(_et_offset_for_date(d))
    sh, sm = (int(x) for x in window_start_et.split(":"))
    eh, em = (int(x) for x in window_end_et.split(":"))
    dt_start = dt.datetime(d.year, d.month, d.day, sh, sm, tzinfo=et_tz)
    dt_end = dt.datetime(d.year, d.month, d.day, eh, em, tzinfo=et_tz)
    p1 = int((dt_start - dt.timedelta(minutes=5)).astimezone(dt.timezone.utc).timestamp())
    p2 = int((dt_end + dt.timedelta(minutes=5)).astimezone(dt.timezone.utc).timestamp())

    headers = {"User-Agent": "Mozilla/5.0"}

    for ticker in candidates:
        try:
            url = (
                f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker, safe='')}"
                f"?period1={p1}&period2={p2}&interval=1m&includePrePost=false"
            )
            if http_get is not None:
                resp = http_get(url, headers=headers, timeout=timeout)
                if getattr(resp, "status_code", 0) != 200:
                    continue
                payload = resp.json()
            else:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if getattr(resp, "status", 200) != 200:
                        continue
                    payload = json.loads(resp.read().decode("utf-8"))
            result = (payload.get("chart", {}).get("result") or [None])[0]
            if not isinstance(result, dict):
                continue
            ts_list = result.get("timestamp") or []
            q = (result.get("indicators", {}).get("quote") or [{}])[0]
            opens = q.get("open") or []
            highs = q.get("high") or []
            lows = q.get("low") or []
            closes = q.get("close") or []
            candles: list[dict[str, Any]] = []
            for i, ts in enumerate(ts_list):
                if i >= len(opens) or opens[i] is None or closes[i] is None:
                    continue
                t_et = dt.datetime.fromtimestamp(int(ts), tz=et_tz)
                if t_et.date() != d:
                    continue
                hm = t_et.strftime("%H:%M")
                if window_start_et <= hm <= window_end_et:
                    candles.append({
                        "time_et": hm,
                        "o": round(float(opens[i]), 2),
                        "h": round(float(highs[i]), 2),
                        "l": round(float(lows[i]), 2),
                        "c": round(float(closes[i]), 2),
                    })
            if len(candles) >= 10:
                return {
                    "source": "yahoo_finance",
                    "ticker": ticker,
                    "symbol": sym_u,
                    "episode_date": d.isoformat(),
                    "interval": "1m",
                    "candles": candles,
                }
        except Exception:
            continue

    return {
        "source": "pl_timeline_fallback",
        "ticker": None,
        "symbol": sym_u,
        "episode_date": d.isoformat(),
        "interval": None,
        "candles": [],
    }


# ---------------------------------------------------------------------------
# Narration Script Builder + Edge-TTS WordBoundary Synthesizer
# ---------------------------------------------------------------------------
def _strip_leading_zero_time(hhmm: str) -> str:
    raw = str(hhmm or "").strip()
    if re.fullmatch(r"0\d:\d{2}", raw):
        return raw[1:]
    return raw


def _elapsed_minutes(entry_time_et: str, exit_time_et: str) -> int | None:
    try:
        eh, em = (int(x) for x in entry_time_et.strip().split(":")[:2])
        xh, xm = (int(x) for x in exit_time_et.strip().split(":")[:2])
        diff = (xh * 60 + xm) - (eh * 60 + em)
        return diff if diff > 0 else None
    except Exception:
        return None


def _small_int_word(n: int, lang: str) -> str:
    es_words = {
        1: "Un", 2: "Dos", 3: "Tres", 4: "Cuatro", 5: "Cinco",
        6: "Seis", 7: "Siete", 8: "Ocho", 9: "Nueve", 10: "Diez",
        11: "Once", 12: "Doce", 15: "Quince", 20: "Veinte",
    }
    en_words = {
        1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five",
        6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten",
        11: "Eleven", 12: "Twelve", 15: "Fifteen", 20: "Twenty",
    }
    table = es_words if lang == "es" else en_words
    return table.get(n, str(n))


def _spoken_balance(bal: float, lang: str) -> str:
    cents = int(round(abs(bal) * 100))
    dollars, rem = divmod(cents, 100)
    if lang == "es":
        unit = "dólar" if dollars == 1 else "dólares"
        if rem == 0:
            return f"{dollars} {unit}"
        return f"{dollars} {unit} con {rem}"
    unit = "dollar" if dollars == 1 else "dollars"
    if rem == 0:
        return f"{dollars} {unit}"
    c_unit = "cent" if rem == 1 else "cents"
    return f"{dollars} {unit} and {rem} {c_unit}"


def _rounded_dollars(amount_usd: float, lang: str) -> str:
    mag = abs(amount_usd)
    if mag < 1.0:
        return "menos de 1 dólar" if lang == "es" else "less than a dollar"
    whole = int(round(mag))
    if lang == "es":
        unit = "dólar" if whole == 1 else "dólares"
        return f"unos {whole} {unit}"
    unit = "dollar" if whole == 1 else "dollars"
    return f"about {whole} {unit}"


def build_challenge_narration(
    scoreboard: dict[str, Any],
    *,
    lang: str = "es",
    entry_time_et: str = "09:40",
    exit_time_et: str = "09:48",
    candle_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build conversational, first-person creator narration (~43-50 s) with honest rounded key numbers."""
    day_n = int(scoreboard["day_number"])
    bal = float(scoreboard["balance_usd"])
    day_usd = float(scoreboard["day_pnl_usd"])
    pts = float(scoreboard.get("day_pnl_pts", 0.0))
    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))
    outcome = str(scoreboard.get("outcome_kind") or "stop_respected")
    trades = scoreboard.get("day_trades") or []
    sym = str(trades[0]["symbol"]).upper() if trades else "US30"
    side = str(trades[0]["side"]).upper() if trades else "BUY"
    side_es = "compra" if side == "BUY" else "venta"
    side_en = "buy" if side == "BUY" else "sell"

    t_in = _strip_leading_zero_time(entry_time_et)
    t_out = _strip_leading_zero_time(exit_time_et)
    mins = _elapsed_minutes(entry_time_et, exit_time_et)
    pts_abs = int(round(abs(pts)))
    bal_spoken = _spoken_balance(bal, lang)
    day_rounded = _rounded_dollars(day_usd, lang)

    has_candles = bool(candle_data and candle_data.get("candles"))
    post_stop_continued = False
    if has_candles and outcome in {"stop_respected", "loss_limit_hit"}:
        cs = candle_data["candles"]
        exit_c = next((c for c in cs if c["time_et"] == exit_time_et), None)
        after_c = [c for c in cs if c["time_et"] > exit_time_et]
        if exit_c and after_c:
            if side == "BUY":
                post_stop_continued = min(c["l"] for c in after_c) < (exit_c["l"] - 15.0)
            else:
                post_stop_continued = max(c["h"] for c in after_c) > (exit_c["h"] + 15.0)

    if lang == "es":
        if outcome == "stop_respected":
            hook = (
                f"Día {day_n} del reto demo de 500 dólares: hoy perdí {day_rounded}... "
                f"y fue lo mejor que pudo pasar."
            )
            if mins:
                m_word = _small_int_word(mins, "es")
                m_unit = "minuto" if mins == 1 else "minutos"
                twist = f"{m_word} {m_unit} después, a las {t_out}, el precio se giró y me sacó:"
            else:
                twist = f"A las {t_out}, el precio se giró y me sacó:"
            trade_line = (
                f"A las {t_in}, hora de Nueva York, entró una {side_es} en {sym}. "
                f"{twist} unos {pts_abs} puntos abajo."
            )
            post_line = (
                f"Ahora mira el gráfico: después de mi salida, {sym} siguió cayendo casi el doble. Esa regla me salvó."
                if post_stop_continued
                else "Respetar mi salida protegió la cuenta sin dudar. Esa regla me salvó."
            )
        elif outcome == "target_hit":
            hook = (
                f"Día {day_n} del reto demo de 500 dólares: hoy cerré arriba con {day_rounded}... "
                f"y apagué la pantalla."
            )
            trade_line = (
                f"A las {t_in}, hora de Nueva York, entró una {side_es} en {sym}. "
                f"A las {t_out} tocó la meta: unos {pts_abs} puntos a favor."
            )
            post_line = "Cuando cumples la meta del 1%, no le regalas nada al mercado."
        elif outcome == "no_trade":
            hook = (
                f"Día {day_n} del reto demo de 500 dólares: hoy no hice ni una sola operación... "
                f"y eso también es operar bien."
            )
            trade_line = f"En la apertura de las 9:30, hora de Nueva York, no hubo confirmación limpia en {sym}."
            post_line = "Sin señal clara, las manos quietas. Proteger la cuenta va primero."
        else:
            verb = "gané" if day_usd >= 0 else "perdí"
            hook = f"Día {day_n} del reto demo de 500 dólares: hoy {verb} {day_rounded}."
            trade_line = (
                f"A las {t_in}, hora de Nueva York, entró una {side_es} en {sym}, "
                f"y cerró a las {t_out} con unos {pts_abs} puntos."
            )
            post_line = "Aquí se muestra todo real, gane o pierda."

        balance_line = f"El saldo quedó en {bal_spoken}."
        rules_line = (
            f"1% de riesgo, límite diario de 2%, y {taken} de {max_t} operaciones usadas. Fin de sesión."
        )
        cta_line = (
            f"Empieza en 3 pasos, enlace en el perfil. Cuenta demo. Solo educativo. "
            f"¿Qué pasa en el Día {day_n + 1}? Mañana a las 9:30."
        )
        script = " ".join([hook, trade_line, post_line, balance_line, rules_line, cta_line])
    else:
        if outcome == "stop_respected":
            hook = (
                f"Day {day_n} of the 500 dollar demo challenge: I lost {day_rounded} today... "
                f"and honestly, it was the best thing that could happen."
            )
            if mins:
                m_word = _small_int_word(mins, "en")
                m_unit = "minute" if mins == 1 else "minutes"
                twist = f"{m_word} {m_unit} later, at {t_out}, price reversed and hit my stop."
            else:
                twist = f"At {t_out}, price reversed and hit my stop."
            trade_line = (
                f"At {t_in} Eastern, a {sym} {side_en} triggered. "
                f"{twist} About {pts_abs} points down."
            )
            post_line = (
                f"Now look at the chart: right after the stop, {sym} kept dropping nearly twice as far. That rule saved me."
                if post_stop_continued
                else "Taking the stop protected the account with zero hesitation. That rule saved me."
            )
        elif outcome == "target_hit":
            hook = (
                f"Day {day_n} of the 500 dollar demo challenge: I closed up {day_rounded} today... "
                f"and walked away."
            )
            trade_line = (
                f"At {t_in} Eastern, a {sym} {side_en} triggered, "
                f"and by {t_out} it hit target for about {pts_abs} points."
            )
            post_line = "Once the 1% daily target hits, screens go off."
        elif outcome == "no_trade":
            hook = (
                f"Day {day_n} of the 500 dollar demo challenge: zero trades today... "
                f"and that is still a win for discipline."
            )
            trade_line = f"At the 9:30 NY open, {sym} never gave a clean confirmation."
            post_line = "Sitting on your hands protects capital."
        else:
            verb = "made" if day_usd >= 0 else "lost"
            hook = f"Day {day_n} of the 500 dollar demo challenge: I {verb} {day_rounded} today."
            trade_line = (
                f"At {t_in} Eastern, a {sym} {side_en} triggered "
                f"and closed at {t_out} for about {pts_abs} points."
            )
            post_line = "Every real day gets shown here, win or lose."

        balance_line = f"Balance sits at {bal_spoken}."
        rules_line = (
            f"1% risk, 2% daily loss limit, {taken} of {max_t} trades used. Session done."
        )
        cta_line = (
            f"Start in 3 steps, link in profile. Demo account, educational only. "
            f"What happens on Day {day_n + 1}? Tomorrow at 9:30."
        )
        script = " ".join([hook, trade_line, post_line, balance_line, rules_line, cta_line])

    assert_no_private_data(script, context=f"challenge_narration_{lang}")
    if me._PROFIT_PROMISE_RE.search(script):
        raise ValueError(f"Profit promise detected in {lang} challenge narration")
    if lang == "es" and re.search(r"\ben\s+bio\b", script, re.IGNORECASE):
        raise ValueError("ES narration must use 'en el perfil', never 'en bio'")

    return {
        "lang": lang,
        "script": script,
        "sections": {
            "hook": hook,
            "trade": trade_line,
            "post": post_line,
            "balance": balance_line,
            "rules": rules_line,
            "cta": cta_line,
        },
        "post_stop_continued": post_stop_continued,
    }


async def _edge_tts_stream(
    text: str,
    *,
    voice: str,
    rate: str,
    out_mp3: Path,
) -> list[dict[str, Any]]:
    import edge_tts

    comm = edge_tts.Communicate(text, voice=voice, rate=rate, boundary="WordBoundary")
    words: list[dict[str, Any]] = []
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    with out_mp3.open("wb") as f:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype == "WordBoundary":
                start_s = float(chunk["offset"]) / 1e7
                dur_s = float(chunk["duration"]) / 1e7
                tok = str(chunk["text"]).strip()
                if tok:
                    words.append({
                        "start": start_s,
                        "end": start_s + max(0.05, dur_s),
                        "text": tok,
                    })
    return words


_SPOKEN_MONEY_RE = re.compile(
    r"(?P<sign>[-+−])?\$(?P<whole>\d{1,3}(?:,\d{3})+(?!\d)|\d+)"
    r"(?:\.(?P<cents>\d{1,2})(?!\d))?"
)


def _speak_money(match: re.Match[str], lang: str) -> str:
    sign = match.group("sign") or ""
    dollars = int(match.group("whole").replace(",", ""))
    raw_cents = match.group("cents")
    cents = int(raw_cents.ljust(2, "0")) if raw_cents else 0
    if lang == "es":
        dollar_txt = f"{dollars} {'dólar' if dollars == 1 else 'dólares'}"
        cent_txt = f"{cents} {'centavo' if cents == 1 else 'centavos'}"
        connector = "con"
        prefix = "menos " if sign in {"-", "−"} else ("más " if sign == "+" else "")
    else:
        dollar_txt = f"{dollars} {'dollar' if dollars == 1 else 'dollars'}"
        cent_txt = f"{cents} {'cent' if cents == 1 else 'cents'}"
        connector = "and"
        prefix = "minus " if sign in {"-", "−"} else ("plus " if sign == "+" else "")
    return prefix + dollar_txt + (f" {connector} {cent_txt}" if cents else "")


_ES_UNITS = (
    "cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
    "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
    "dieciocho", "diecinueve", "veinte", "veintiuno", "veintidós", "veintitrés",
    "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve",
)
_ES_TENS = {30: "treinta", 40: "cuarenta", 50: "cincuenta", 60: "sesenta", 70: "setenta", 80: "ochenta", 90: "noventa"}
_ES_HUNDREDS = {
    1: "ciento", 2: "doscientos", 3: "trescientos", 4: "cuatrocientos", 5: "quinientos",
    6: "seiscientos", 7: "setecientos", 8: "ochocientos", 9: "novecientos",
}
_EN_UNITS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
)
_EN_TENS = {20: "twenty", 30: "thirty", 40: "forty", 50: "fifty", 60: "sixty", 70: "seventy", 80: "eighty", 90: "ninety"}


def challenge_int_to_words(n: int, lang: str = "es", *, form: str = "cardinal") -> str:
    """Spell an integer in Spanish or English. form: cardinal, masculine or feminine."""
    n = int(n)
    if n < 0:
        return ("menos " if lang == "es" else "minus ") + challenge_int_to_words(-n, lang, form=form)
    if n >= 10**12:
        digits = _ES_UNITS if lang == "es" else _EN_UNITS
        return " ".join(digits[int(c)] for c in str(n))

    if lang == "es":
        def under_100(v: int) -> str:
            if v < 30:
                return _ES_UNITS[v]
            ten, unit = divmod(v, 10)
            return _ES_TENS[ten * 10] + (f" y {_ES_UNITS[unit]}" if unit else "")

        def under_1000(v: int) -> str:
            if v == 100:
                return "cien"
            h, rest = divmod(v, 100)
            if not h:
                return under_100(rest)
            return _ES_HUNDREDS[h] + (f" {under_100(rest)}" if rest else "")

        def apocope(s: str) -> str:
            if s.endswith("veintiuno"):
                return s[:-len("veintiuno")] + "veintiún"
            if s.endswith("uno"):
                return s[:-3] + "un"
            return s

        def spanish(v: int) -> str:
            if v < 1000:
                return under_1000(v)
            if v < 1_000_000:
                q, rest = divmod(v, 1000)
                head = "mil" if q == 1 else f"{apocope(spanish(q))} mil"
            else:
                q, rest = divmod(v, 1_000_000)
                head = "un millón" if q == 1 else f"{apocope(spanish(q))} millones"
            return head + (f" {under_1000(rest)}" if rest and v < 1_000_000 else (f" {spanish(rest)}" if rest else ""))

        out = spanish(n)
        if form == "masculine":
            # Only the final word of the number is apocopated: veintiún mil has already been handled.
            out = apocope(out)
        elif form == "feminine":
            if out.endswith("veintiuno"):
                out = out[:-len("veintiuno")] + "veintiuna"
            elif out.endswith("uno"):
                out = out[:-3] + "una"
            out = re.sub(r"(\w*cientos|quinientos|setecientos|novecientos)\b", lambda m: m.group(1)[:-2] + "as", out)
        return out

    def en(v: int) -> str:
        if v < 20:
            return _EN_UNITS[v]
        if v < 100:
            ten, unit = divmod(v, 10)
            return _EN_TENS[ten * 10] + (f"-{_EN_UNITS[unit]}" if unit else "")
        if v < 1000:
            h, rest = divmod(v, 100)
            return f"{en(h)} hundred" + (f" {en(rest)}" if rest else "")
        for value, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
            if v >= value:
                q, rest = divmod(v, value)
                return f"{en(q)} {name}" + (f" {en(rest)}" if rest else "")
        raise AssertionError(v)

    return en(n)


_ES_MASC_NOUNS = {
    "dólar", "dólares", "centavo", "centavos", "punto", "puntos", "minuto", "minutos",
    "segundo", "segundos", "día", "días", "paso", "pasos", "mes", "meses", "año", "años",
    "nivel", "niveles", "contrato", "contratos", "índice", "índices", "movimiento",
    "movimientos", "precio", "precios", "grafo", "gráfico", "gráficos", "euro", "euros",
}
_ES_FEM_NOUNS = {
    "operación", "operaciones", "hora", "horas", "vela", "velas", "regla", "reglas",
    "cuenta", "cuentas", "entrada", "entradas", "salida", "salidas", "vez", "veces",
    "semana", "semanas", "posición", "posiciones", "compra", "compras", "venta", "ventas",
    "pérdida", "pérdidas", "ganancia", "ganancias", "oportunidad", "oportunidades",
}

# Digits embedded in tickers (US30, NAS100, SP500) or codes are intentionally preserved.
_SPOKEN_NUMBER_RE = re.compile(
    r"(?<![\w.,])(?P<sign>[-+−])?(?:"
    r"(?P<hour>\d{1,2}):(?P<minute>\d{2})"
    r"|(?P<num>\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.(?P<dec>\d+))?"
    r"(?:/(?P<den>\d{1,3}(?:,\d{3})+(?!\d)|\d+))?"
    r")(?P<pct>\s?%)?(?![\w])"
)


def _clean_context_word(word: str) -> str:
    return re.sub(r"[^\wáéíóúüñ]", "", word.lower())


def _challenge_tts_tokens(script: str, lang: str = "es") -> list[tuple[str, bool]]:
    """Split into (chunk, is_text) while preserving whitespace, expanding each display token in context."""
    chunks = re.split(r"(\s+)", script)
    money = [_SPOKEN_MONEY_RE.sub(lambda m: _speak_money(m, lang), c) if i % 2 == 0 else c for i, c in enumerate(chunks)]
    out: list[tuple[str, bool]] = []

    def context(i: int, step: int) -> list[str]:
        words: list[str] = []
        j = i + 2 * step
        while 0 <= j < len(money) and len(words) < 4:
            words.extend(money[j].split() if step > 0 else reversed(money[j].split()))
            if step < 0 and re.search(r"[.!?;:]\s*$", money[j]):
                break
            if step > 0 and re.search(r"[.!?;,]\s*$", money[j]):
                break
            j += 2 * step
        return [_clean_context_word(w) for w in words]

    for i, chunk in enumerate(money):
        if i % 2 or not chunk:
            out.append((chunk, False))
            continue

        def replace(m: re.Match[str]) -> str:
            sign = m.group("sign") or ""
            prefix = ""
            if sign in {"-", "−"}:
                prefix = "menos " if lang == "es" else "minus "
            elif sign == "+":
                prefix = "más " if lang == "es" else "plus "
            pct = bool(m.group("pct"))
            tail = chunk[m.end():]
            if pct:
                pct_text = (" por ciento" if lang == "es" else " percent")
            else:
                pct_text = ""

            if m.group("hour") is not None:
                hour, minute = int(m.group("hour")), int(m.group("minute"))
                if hour > 23 or minute > 59:
                    return prefix + challenge_int_to_words(hour, lang) + " " + challenge_int_to_words(minute, lang) + pct_text
                if hour > 12:
                    hour -= 12
                if lang == "es":
                    h = "una" if hour == 1 else challenge_int_to_words(hour, "es")
                    if minute == 0:
                        value = h + " en punto"
                    elif minute == 30:
                        value = h + " y media"
                    else:
                        value = h + " y " + challenge_int_to_words(minute, "es")
                else:
                    h = challenge_int_to_words(hour, "en")
                    if minute == 0:
                        value = h + " o'clock"
                    elif minute < 10:
                        value = h + " oh " + challenge_int_to_words(minute, "en")
                    else:
                        value = h + " " + challenge_int_to_words(minute, "en")
                return prefix + value + pct_text

            raw = m.group("num")
            number = int(raw.replace(",", ""))
            dec = m.group("dec")
            den = m.group("den")
            following = [_clean_context_word(w) for w in re.findall(r"[^\W\d_]+", tail)]
            if not re.match(r"[.,;:!?]", tail):
                following += context(i, 1)
            else:
                if re.match(r"[,.;:!?]", tail):
                    following = []
            previous = context(i, -1)

            form = "cardinal"
            if lang == "es" and not pct and not dec:
                nxt = following[0] if following else ""
                if nxt in _ES_MASC_NOUNS:
                    form = "masculine"
                elif nxt in _ES_FEM_NOUNS:
                    form = "feminine"
                elif nxt == "de" and len(following) >= 3 and following[2] in (_ES_MASC_NOUNS | _ES_FEM_NOUNS):
                    form = "feminine" if following[2] in _ES_FEM_NOUNS else "cardinal"
                elif previous and previous[0] in {"las", "la"}:
                    # Bare hour, e.g. "a las 10".
                    if number == 1:
                        return prefix + "una"
            value = challenge_int_to_words(number, lang, form=form)
            if dec:
                units = _ES_UNITS if lang == "es" else _EN_UNITS
                value += (" punto " if lang == "es" else " point ") + " ".join(units[int(c)] for c in dec)
            if den:
                denominator = challenge_int_to_words(int(den.replace(",", "")), lang)
                value += (" de " if lang == "es" else " of ") + denominator

            # Capitalize a number that starts a sentence.
            leading = chunk[:m.start()]
            prev_chunk = next((c for c in reversed(chunks[:i]) if c.strip()), "")
            sentence_start = not prev_chunk or (
                prev_chunk.endswith((".", "!", "?")) and not prev_chunk.endswith("..")
            )
            if not prefix and leading.strip("¿¡") == "" and sentence_start:
                value = value[:1].upper() + value[1:]
            return prefix + value + pct_text

        out.append((_SPOKEN_NUMBER_RE.sub(replace, chunk), True))
    return out


def build_challenge_tts_text(script: str, *, lang: str = "es") -> str:
    """Return speech-only text with numbers spelled out; the original script remains the caption text."""
    return "".join(text for text, _ in _challenge_tts_tokens(script, lang))


def _challenge_tts_display_tokens(script: str, lang: str = "es") -> list[str]:
    return [text for text, is_text in _challenge_tts_tokens(script, lang) if is_text and text]


def _alignment_chars(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def map_tts_boundaries_to_captions(
    script: str,
    spoken_words: list[dict[str, Any]],
    *,
    lang: str = "es",
) -> list[dict[str, Any]]:
    """Map expanded speech timings back onto the original display tokens."""
    # Each whitespace-separated display token keeps its written currency notation.
    display = [tok for tok in script.split() if tok]
    spoken = _challenge_tts_display_tokens(script, lang=lang)

    ref_chars: list[str] = []
    ref_owner: list[int] = []
    for i, tok in enumerate(spoken):
        for ch in _alignment_chars(tok):
            ref_chars.append(ch)
            ref_owner.append(i)

    tts_chars: list[str] = []
    tts_times: list[tuple[float, float]] = []
    tts_owner: list[int] = []
    for j, w in enumerate(spoken_words):
        chars = _alignment_chars(str(w["text"]))
        start, end = float(w["start"]), float(w["end"])
        for k, ch in enumerate(chars):
            tts_chars.append(ch)
            tts_times.append((
                start + (end - start) * k / len(chars),
                start + (end - start) * (k + 1) / len(chars),
            ))
            tts_owner.append(j)

    aligned: dict[int, int] = {}
    matcher = difflib.SequenceMatcher(None, ref_chars, tts_chars, autojunk=False)
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            aligned[block.a + k] = block.b + k

    expected = len(ref_chars)
    if expected and len(aligned) / expected < 0.95:
        raise RuntimeError("Could not align spoken narration to caption text")

    out: list[dict[str, Any]] = []
    # Preserve unchanged multiword TTS boundaries where the service grouped them.
    groups: list[dict[str, Any]] = []
    for i, tok in enumerate(display):
        idxs = [k for k, owner in enumerate(ref_owner) if owner == i]
        if not idxs:
            continue
        mapped = [aligned[k] for k in idxs if k in aligned]
        money = "$" in tok and bool(_SPOKEN_MONEY_RE.search(tok))
        # Drop sentence punctuation surrounding captions, retaining signs and decimals.
        if money:
            m = _SPOKEN_MONEY_RE.search(tok)
            assert m is not None
            text = tok[:m.start()].lstrip("¿¡([{\"'«“") + m.group(0) + tok[m.end():]
            text = text.rstrip(".,;:!?)]}»”")
        else:
            text = tok.strip("¿¡.,;:!?()[]{}\"«»“”'")
        if not text:
            continue
        groups.append({
            "text": text,
            "money": money,
            "start": tts_times[mapped[0]][0] if mapped else None,
            "end": tts_times[mapped[-1]][1] if mapped else None,
            "first": tts_owner[mapped[0]] if mapped else None,
            "last": tts_owner[mapped[-1]] if mapped else None,
        })

    # Fill any unmatched single token from its neighbours.
    for i, g in enumerate(groups):
        if g["start"] is None:
            prev = next((groups[j]["end"] for j in range(i - 1, -1, -1) if groups[j]["end"] is not None), 0.0)
            nxt = next((groups[j]["start"] for j in range(i + 1, len(groups)) if groups[j]["start"] is not None), prev + 0.1)
            g["start"] = float(prev)
            g["end"] = max(float(prev) + 0.01, float(nxt))

    for i, g in enumerate(groups):
        prev_g = groups[i - 1] if i else None
        if (
            out and prev_g is not None
            and not g["money"] and not prev_g["money"]
            and g["first"] is not None
            and prev_g["last"] == g["first"]
        ):
            out[-1]["text"] += " " + g["text"]
            out[-1]["end"] = float(g["end"])
            continue
        out.append({"start": float(g["start"]), "end": float(g["end"]), "text": g["text"]})
    return out


def group_word_boundaries_to_cues(
    words: list[dict[str, Any]],
    *,
    max_words_per_cue: int = 5,
    max_chars_per_cue: int = 34,
) -> list[dict[str, Any]]:
    """Group WordBoundary events into punchy 3-5 word caption phrases with per-word timing."""
    cues: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []
    for w in words:
        tok = w["text"].strip()
        if not tok:
            continue
        gap = (w["start"] - buf[-1]["end"]) if buf else 0.0
        cur_chars = sum(len(x["text"]) + 1 for x in buf)
        should_flush = bool(buf) and (
            len(buf) >= max_words_per_cue
            or (cur_chars + len(tok) > max_chars_per_cue)
            or gap > 0.35
            or buf[-1]["text"].endswith((".", "?", "!", ":", ";"))
        )
        if should_flush:
            cues.append({
                "start": buf[0]["start"],
                "end": buf[-1]["end"],
                "text": " ".join(x["text"] for x in buf),
                "words": list(buf),
            })
            buf = []
        buf.append(w)
    if buf:
        cues.append({
            "start": buf[0]["start"],
            "end": buf[-1]["end"],
            "text": " ".join(x["text"] for x in buf),
            "words": list(buf),
        })
    return cues


def synthesize_challenge_tts(
    script: str,
    *,
    lang: str = "es",
    out_mp3: Path,
    rate: str | None = None,
) -> dict[str, Any]:
    """Synthesize male narration via edge-tts and return exact WordBoundary caption cues."""
    voice = TTS_VOICE_ES if lang == "es" else TTS_VOICE_EN
    use_rate = rate or (TTS_RATE_ES if lang == "es" else TTS_RATE_EN)
    tts_text = build_challenge_tts_text(script, lang=lang)
    spoken_words = asyncio.run(_edge_tts_stream(tts_text, voice=voice, rate=use_rate, out_mp3=out_mp3))
    words = (
        map_tts_boundaries_to_captions(script, spoken_words, lang=lang)
        if tts_text != script
        else spoken_words
    )
    dur_s = float(
        subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", str(out_mp3),
            ],
            text=True,
        ).strip()
    )
    cues = group_word_boundaries_to_cues(words)
    return {
        "mp3": str(out_mp3),
        "tts_text": tts_text,
        "voice": voice,
        "rate": use_rate,
        "duration_s": dur_s,
        "words": words,
        "cues": cues,
        "captions_joined": " ".join(c["text"] for c in cues),
    }


# ---------------------------------------------------------------------------
def _probe_audio_duration(audio_path: Path) -> float:
    return float(
        subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", str(audio_path),
            ],
            text=True,
        ).strip()
    )


def _transcribe_audio_words_whisper(
    audio_path: Path, *, lang: str = "es", condition_on_previous_text: bool = True
) -> list[dict[str, Any]]:
    """Transcribe audio with local faster_whisper (via ffmpeg PCM decode) to get word timestamps."""
    import numpy as np
    import faster_whisper

    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(audio_path), "-ar", "16000", "-ac", "1", "-f", "f32le", "-"],
        timeout=120,
    )
    pcm = np.frombuffer(raw, dtype=np.float32)
    model = faster_whisper.WhisperModel("small", device="cpu", compute_type="int8")
    options: dict[str, Any] = {}
    if not condition_on_previous_text:
        options["condition_on_previous_text"] = False
    segs, _info = model.transcribe(pcm, language=lang, word_timestamps=True, **options)
    words: list[dict[str, Any]] = []
    for seg in segs:
        for w in (seg.words or []):
            tok = str(w.word or "").strip()
            if tok:
                words.append({"text": tok, "start": round(float(w.start), 3), "end": round(float(w.end), 3)})
    return words


def _norm_align_token(tok: str, lang: str) -> str:
    t = tok.lower().strip()
    t = t.replace("$", "").replace("%", "").replace("us-30", "us30")
    t = re.sub(r"[^\w\d]+", "", t, flags=re.UNICODE)
    num_map = {
        "cero": "0", "uno": "1", "un": "1", "una": "1", "dos": "2", "tres": "3",
        "cuatro": "4", "cinco": "5", "seis": "6", "siete": "7", "ocho": "8", "nueve": "9", "diez": "10",
        "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
        "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    }
    return num_map.get(t, t)


def _align_spoken_words_fuzzy(
    script: str,
    spoken: list[dict[str, Any]],
    *,
    dur_s: float,
    lang: str = "es",
) -> list[dict[str, Any]]:
    """Robustly map Whisper word timestamps onto exact script tokens even when currency/numbers format differently."""
    script_tokens = [t for t in re.split(r"\s+", script.strip()) if t]
    if not script_tokens:
        return []
    if not spoken:
        step = max(0.05, dur_s / len(script_tokens))
        return [
            {"text": tok, "start": round(i * step, 3), "end": round((i + 1) * step, 3)}
            for i, tok in enumerate(script_tokens)
        ]

    # Expand Whisper currency tokens like "$494.62" into spoken-equivalent words with subdivided timing
    expanded: list[dict[str, Any]] = []
    for w in spoken:
        txt = str(w.get("text", "")).strip()
        st = float(w.get("start", 0.0))
        en = max(st + 0.02, float(w.get("end", st + 0.05)))
        if "$" in txt:
            sp = build_challenge_tts_text(txt, lang=lang)
            parts = [p for p in re.split(r"\s+", sp) if p]
            if len(parts) > 1:
                dt_part = (en - st) / len(parts)
                for idx, p in enumerate(parts):
                    expanded.append({"text": p, "start": st + idx * dt_part, "end": st + (idx + 1) * dt_part})
                continue
        expanded.append({"text": txt, "start": st, "end": en})

    s_norm = [_norm_align_token(t, lang) for t in script_tokens]
    w_norm = [_norm_align_token(x["text"], lang) for x in expanded]
    sm = difflib.SequenceMatcher(None, s_norm, w_norm, autojunk=False)

    starts: list[float | None] = [None] * len(script_tokens)
    ends: list[float | None] = [None] * len(script_tokens)

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if i1 == i2:
            continue
        if tag == "equal":
            for k in range(i2 - i1):
                starts[i1 + k] = float(expanded[j1 + k]["start"])
                ends[i1 + k] = float(expanded[j1 + k]["end"])
        elif tag == "replace" and j2 > j1:
            t0 = float(expanded[j1]["start"])
            t1 = max(t0 + 0.04, float(expanded[j2 - 1]["end"]))
            weights = [max(1, len(script_tokens[i])) for i in range(i1, i2)]
            total_w = sum(weights)
            cur = t0
            for idx, i in enumerate(range(i1, i2)):
                span = (t1 - t0) * (weights[idx] / total_w)
                starts[i] = cur
                ends[i] = cur + span
                cur += span

    # Interpolate any unmatched ("delete") runs between neighboring anchored timestamps
    n_tok = len(script_tokens)
    i = 0
    while i < n_tok:
        if starts[i] is not None:
            i += 1
            continue
        j = i
        while j < n_tok and starts[j] is None:
            j += 1
        t0 = ends[i - 1] if i > 0 and ends[i - 1] is not None else 0.05
        t1 = starts[j] if j < n_tok and starts[j] is not None else max(t0 + 0.1, dur_s - 0.05)
        if t1 <= t0:
            t1 = t0 + 0.04 * (j - i)
        step = (t1 - t0) / (j - i)
        for k in range(i, j):
            starts[k] = t0 + (k - i) * step
            ends[k] = t0 + (k - i + 1) * step
        i = j

    out: list[dict[str, Any]] = []
    prev_s = 0.0
    for idx, tok in enumerate(script_tokens):
        st = max(prev_s, float(starts[idx] or prev_s))
        en = max(st + 0.02, float(ends[idx] or (st + 0.05)))
        out.append({"text": tok, "start": round(st, 3), "end": round(en, 3)})
        prev_s = st
    return out


def _canonical_alignment_words(text: str) -> list[str]:
    text = unicodedata.normalize("NFD", text.casefold())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    equivalents = {
        "un": "uno", "una": "uno", "veintiun": "veintiuno", "veintiuna": "veintiuno",
        "dollars": "dollar", "dolar": "dolares",
    }
    words = []
    for word in re.findall(r"[a-z0-9]+", text):
        # Currency expansions may or may not include the cents unit.
        if word in {"centavo", "centavos", "cent", "cents"}:
            continue
        words.append(equivalents.get(word, word))
    return words


def _prepare_whisper_transcript(
    script: str, spoken: list[dict[str, Any]], lang: str
) -> list[dict[str, Any]]:
    """Rejoin Whisper fragments such as '9' + '.40', '1' + '%' and 'US' + '30'."""
    tickers: set[str] = set()
    for tok in script.split():
        clean = re.sub(r"[^A-Za-z0-9]", "", tok).upper()
        if re.fullmatch(r"[A-Z]+\d+", clean):
            tickers.add(clean)
    time_forms: dict[str, str] = {}
    for m in re.finditer(r"(?<![\w:])(\d{1,2}):(\d{2})(?!\d)", script):
        h, minute = int(m.group(1)), m.group(2)
        time_forms[f"{h}{minute}"] = f"{h}:{minute}"
        time_forms[f"{h:02d}{minute}"] = f"{h}:{minute}"

    merged: list[dict[str, Any]] = []
    for w in spoken:
        text = str(w.get("text", w.get("word", ""))).strip()
        if not text:
            continue
        start = float(w.get("start", 0.0))
        end = max(start, float(w.get("end", start)))
        if merged:
            prev = merged[-1]
            pt = prev["text"]
            join = False
            if re.search(r"\d$", pt) and re.match(r"^(?:[.,:]\d|%)", text):
                join = True
            elif pt in {"$", "-$", "+$"} and re.match(r"\d", text):
                join = True
            else:
                combined = re.sub(r"[^A-Za-z0-9]", "", pt + text).upper()
                if re.fullmatch(r"[A-Za-z]+", pt) and re.match(r"^-?\d", text) and combined in tickers:
                    join = True
                    text = pt + text.lstrip("-")
                    pt = ""
                    prev["text"] = ""
            if join:
                prev["text"] = pt + text
                prev["end"] = max(float(prev["end"]), end)
                continue
        merged.append({"text": text, "start": start, "end": end})

    # Whisper may write a Spanish clock time as "9 y 48".
    if lang == "es":
        i = 0
        while i + 2 < len(merged):
            hour = merged[i]["text"]
            connector = merged[i + 1]["text"].lower()
            minute = merged[i + 2]["text"]
            mm = re.fullmatch(r"(\d{1,2})([.,;:!?]?)", minute)
            if re.fullmatch(r"\d{1,2}", hour) and connector == "y" and mm:
                candidate = f"{int(hour)}:{int(mm.group(1)):02d}"
                if candidate in time_forms.values():
                    merged[i:i + 3] = [{
                        "text": candidate + mm.group(2),
                        "start": merged[i]["start"],
                        "end": merged[i + 2]["end"],
                    }]
            i += 1

    # Whisper often writes English clock times as "940".
    if lang == "en":
        for i, w in enumerate(merged):
            bare = re.fullmatch(r"([\W_]*)(\d{3,4})([\W_]*)", w["text"], flags=re.UNICODE)
            if not bare:
                continue
            if "$" in bare.group(1) or "%" in bare.group(3):
                continue
            if bare.group(2) not in time_forms:
                continue
            previous = merged[i - 1]["text"].lower().strip(".,;:!?") if i else ""
            following = merged[i + 1]["text"].lower().strip(".,;:!?") if i + 1 < len(merged) else ""
            clock_context = previous in {"at", "by", "until", "around", "before", "after", "the", "from"} or following in {
                "eastern", "ny", "am", "pm", "a.m", "p.m", "o'clock", "open",
            }
            if clock_context:
                w["text"] = bare.group(1) + time_forms[bare.group(2)] + bare.group(3)
    return merged


def align_normalized_words(
    script: str,
    spoken: list[dict[str, Any]],
    *,
    dur_s: float,
    lang: str = "es",
) -> list[dict[str, Any]]:
    """Align digit captions to Whisper words by converting both sides to the same spoken form."""
    display = script.split()
    if not display:
        return []
    transcript = _prepare_whisper_transcript(script, spoken, lang)
    ref: list[str] = []
    owners: list[int] = []
    for i, text in enumerate(_challenge_tts_display_tokens(script, lang)):
        for word in _canonical_alignment_words(text):
            ref.append(word)
            owners.append(i)

    hyp: list[dict[str, Any]] = []
    transcript_text = " ".join(w["text"] for w in transcript)
    spoken_forms = _challenge_tts_display_tokens(transcript_text, lang) if transcript else []
    for w, form in zip(transcript, spoken_forms):
        parts = _canonical_alignment_words(form)
        if not parts:
            continue
        start, end = float(w["start"]), max(float(w["start"]) + 0.01, float(w["end"]))
        total = sum(max(1, len(p)) for p in parts)
        cursor = start
        for k, part in enumerate(parts):
            nxt = end if k == len(parts) - 1 else cursor + (end - start) * max(1, len(part)) / total
            hyp.append({"text": part, "start": cursor, "end": nxt})
            cursor = nxt

    n, m = len(ref), len(hyp)

    def sub_cost(a: str, b: str) -> float:
        if a == b:
            return 0.0
        if min(len(a), len(b)) >= 3:
            if a.startswith(b) or b.startswith(a):
                return 0.35
            if a[0] == b[0] and abs(len(a) - len(b)) <= 2:
                if difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.75:
                    return 0.5
        return 1.6

    # Global edit-distance alignment; exact spoken words anchor all numeric captions.
    gap = 1.0
    scores = [[0.0] * (m + 1) for _ in range(n + 1)]
    moves = [bytearray(m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        scores[i][0] = i * gap
        moves[i][0] = 1
    for j in range(1, m + 1):
        scores[0][j] = j * gap
        moves[0][j] = 2
    for i in range(1, n + 1):
        a = ref[i - 1]
        row, prev = scores[i], scores[i - 1]
        move = moves[i]
        for j in range(1, m + 1):
            b = hyp[j - 1]["text"]
            diag = prev[j - 1] + (0.0 if a == b else sub_cost(a, b))
            up = prev[j] + gap
            left = row[j - 1] + gap
            if diag <= up and diag <= left:
                row[j] = diag
                move[j] = 0
            elif up <= left:
                row[j] = up
                move[j] = 1
            else:
                row[j] = left
                move[j] = 2

    pairs: dict[int, int] = {}
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and moves[i][j] == 0:
            pairs[i - 1] = j - 1
            i -= 1
            j -= 1
        elif i > 0 and (j == 0 or moves[i][j] == 1):
            i -= 1
        else:
            j -= 1

    starts: list[float | None] = [None] * len(display)
    ends: list[float | None] = [None] * len(display)
    by_owner: dict[int, list[int]] = {}
    for k, owner in enumerate(owners):
        by_owner.setdefault(owner, []).append(k)

    for owner, ids in by_owner.items():
        good = [
            k for k in ids
            if k in pairs and sub_cost(ref[k], hyp[pairs[k]]["text"]) < 1.0
        ]
        if not good:
            continue
        first, last = good[0], good[-1]
        h0, h1 = pairs[first], pairs[last]
        # Include an unmatched substitute at either edge of the same display token.
        while first > ids[0] and (first - 1) in pairs and pairs[first - 1] == h0 - 1:
            first -= 1
            h0 -= 1
        while last < ids[-1] and (last + 1) in pairs and pairs[last + 1] == h1 + 1:
            last += 1
            h1 += 1
        starts[owner] = float(hyp[h0]["start"])
        ends[owner] = float(hyp[h1]["end"])

    i = 0
    while i < len(display):
        if starts[i] is not None:
            i += 1
            continue
        j = i
        while j < len(display) and starts[j] is None:
            j += 1
        left_t = float(ends[i - 1] or 0.0) if i > 0 else 0.0
        right_t = float(starts[j] or 0.0) if j < len(display) else dur_s
        right_t = max(left_t, right_t)
        step = (right_t - left_t) / (j - i)
        for k in range(i, j):
            starts[k] = left_t + (k - i) * step
            ends[k] = left_t + (k - i + 1) * step
        i = j

    out: list[dict[str, Any]] = []
    previous_start = 0.0
    for k, tok in enumerate(display):
        st = max(previous_start, float(starts[k] or 0.0))
        en = max(st, float(ends[k] if ends[k] is not None else st))
        out.append({"text": tok, "start": round(st, 3), "end": round(en, 3)})
        previous_start = st
    return out




def align_audio_to_script_cues(
    audio_path: Path,
    script: str,
    *,
    lang: str = "es",
    precomputed_words: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float]:
    """Align spoken audio to exact script words using Whisper timestamps (with proportional fallback)."""
    dur_s = _probe_audio_duration(audio_path)
    spoken = list(precomputed_words) if precomputed_words else []
    if not spoken:
        try:
            spoken = _transcribe_audio_words_whisper(audio_path, lang=lang)
        except Exception as exc:
            _LOG.warning("Whisper alignment unavailable (%s); falling back to proportional timing", exc)
            tokens = [t for t in re.split(r"\s+", script.strip()) if t]
            total_chars = max(1, sum(len(t) for t in tokens))
            cursor = 0.08
            usable = max(1.0, dur_s - 0.16)
            words: list[dict[str, Any]] = []
            for tok in tokens:
                span = usable * (len(tok) / total_chars)
                words.append({"text": tok, "start": round(cursor, 3), "end": round(cursor + span, 3)})
                cursor += span
            return words, group_word_boundaries_to_cues(words), dur_s

    words = align_normalized_words(script, spoken, dur_s=dur_s, lang=lang)
    cues = group_word_boundaries_to_cues(words)
    return words, cues, dur_s


def _challenge_transcript_coverage(script: str, spoken: list[dict[str, Any]], lang: str) -> float:
    def canonical(text: str) -> list[str]:
        out: list[str] = []
        for token in _challenge_tts_display_tokens(text, lang):
            out.extend(_canonical_alignment_words(token))
        return out

    prepared = _prepare_whisper_transcript(script, spoken, lang)
    return difflib.SequenceMatcher(
        None, canonical(script), canonical(" ".join(w["text"] for w in prepared)), autojunk=False
    ).ratio()


def _correct_caption_starts_in_pauses(
    words: list[dict[str, Any]], voice_path: Path
) -> list[dict[str, Any]]:
    """Move caption starts that Whisper placed inside a narration pause to the following speech onset."""
    import numpy as np

    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(voice_path), "-ar", "16000", "-ac", "1", "-f", "f32le", "-"],
        timeout=120,
    )
    pcm = np.frombuffer(raw, dtype=np.float32)
    hop = 320  # 20 ms
    n = len(pcm) // hop
    if not n:
        return words
    rms = np.sqrt(np.mean(pcm[: n * hop].reshape(n, hop) ** 2, axis=1))
    silent = rms < 10 ** (-40 / 20)
    pauses: list[tuple[float, float]] = []
    i = 0
    while i < n:
        if silent[i]:
            j = i
            while j < n and silent[j]:
                j += 1
            if (j - i) >= 8 and j < n:
                pauses.append((i * 0.02, j * 0.02))
            i = j
        else:
            i += 1

    out = [dict(w) for w in words]
    for w in out:
        st = float(w["start"])
        for a, b in pauses:
            if a <= st < b:
                if b - st <= 1.2:
                    w["start"] = round(b, 3)
                    if float(w["end"]) < b:
                        w["end"] = round(b, 3)
                break
            if a > st:
                break
    # A new sentence can be timestamped on the tail of the preceding sentence.
    for i in range(1, len(out) - 1):
        prev_text = str(out[i - 1]["text"]).rstrip("\"'»”)")
        cur_text = str(out[i]["text"]).rstrip("\"'»”)")
        if not prev_text.endswith((".", "!", "?", "…")) or cur_text.endswith((",", ";", ":", ".", "!", "?", "…")):
            continue
        st = float(out[i]["start"])
        next_st = float(out[i + 1]["start"])
        for a, b in pauses:
            if st < a <= st + 0.35 and b - st <= 1.2 and next_st >= b - 0.02:
                out[i]["start"] = round(b, 3)
                if float(out[i]["end"]) < b:
                    out[i]["end"] = round(b, 3)
                break

    for i in range(1, len(out)):
        if out[i]["start"] < out[i - 1]["start"]:
            out[i]["start"] = out[i - 1]["start"]
        if out[i]["end"] < out[i]["start"]:
            out[i]["end"] = out[i]["start"]
    return out


def detect_challenge_beat_times(
    words: list[dict[str, Any]],
    duration_s: float,
    *,
    lang: str = "es",
    entry_time_et: str | None = None,
    exit_time_et: str | None = None,
) -> dict[str, float]:
    """Extract key visual & SFX beat timestamps (entry, exit/stop, post, balance, rules, cta) from aligned words."""
    d = max(1.0, float(duration_s))
    beats = {
        "entry": round(d * 0.16, 3),
        "exit": round(d * 0.34, 3),
        "post": round(d * 0.45, 3),
        "balance": round(d * 0.58, 3),
        "rules": round(d * 0.68, 3),
        "cta": round(d * 0.82, 3),
    }
    if not words:
        return beats

    def _find_first(pattern: str, after_s: float = 0.0) -> float | None:
        rx = re.compile(pattern, re.IGNORECASE)
        for w in words:
            st = float(w.get("start", 0.0))
            if st >= after_s and rx.search(str(w.get("text", ""))):
                return round(st, 3)
        return None

    flat: list[dict[str, Any]] = []
    for w in words:
        parts = str(w.get("text", "")).split()
        st, en = float(w.get("start", 0.0)), float(w.get("end", w.get("start", 0.0)))
        for k, part in enumerate(parts):
            clock = re.search(r"(\d{1,2}):(\d{2})", part)
            clean = re.sub(r"^[^\w]+|[^\w%]+$", "", part.casefold(), flags=re.UNICODE)
            flat.append({
                "text": clean,
                "clock": f"{int(clock.group(1))}:{clock.group(2)}" if clock else "",
                "start": st + (en - st) * k / max(1, len(parts)),
            })

    def clock_key(value: str) -> str:
        h, m = str(value).split(":")[:2]
        return f"{int(h)}:{m}"

    def find_clock(value: str, after_idx: int = -1) -> int | None:
        key = clock_key(value)
        return next((i for i, w in enumerate(flat) if i > after_idx and w["clock"] == key), None)

    def at(idx: int | None) -> float | None:
        return round(float(flat[idx]["start"]), 3) if idx is not None else None

    def find_phrase(phrase: tuple[str, ...], after_s: float = 0.0) -> float | None:
        for i in range(len(flat) - len(phrase) + 1):
            if flat[i]["start"] >= after_s and tuple(w["text"] for w in flat[i:i + len(phrase)]) == phrase:
                return round(float(flat[i]["start"]), 3)
        return None

    in_idx = find_clock(entry_time_et or "09:40")
    out_idx = find_clock(exit_time_et or "09:48", in_idx if in_idx is not None else -1)
    t_in, t_out = at(in_idx), at(out_idx)

    if lang == "es":
        if t_in is None:
            t_in = _find_first(r"(?:compra|venta|entr[oó])", 2.0)
        if t_out is None:
            t_out = _find_first(r"(?:stop|meta|cerr[oó]|sac[oó]|salida)", (t_in or 4.0) + 1.5)
        t_post = find_phrase(("mira", "el", "gráfico"), t_out or 0.0)
        if t_post is None:
            t_post = _find_first(r"(?:gr[aá]fico|regla)", (t_out or 10.0) + 1.0)
        t_bal = find_phrase(("saldo",), t_post or 0.0)
        if t_bal is None:
            t_bal = _find_first(r"(?:saldo|qued[oó])", (t_post or 15.0) + 1.0)
        t_rules = _find_first(r"(?:riesgo|l[ií]mite|operaciones)", (t_bal or 20.0) + 1.0)
        t_cta = _find_first(r"(?:empieza|enlace|perfil)", (t_rules or 25.0) + 1.0)
    else:
        if t_in is None:
            t_in = _find_first(r"(?:buy|sell|triggered)", 2.0)
        if t_out is None:
            t_out = _find_first(r"(?:stop|target|closed)", (t_in or 4.0) + 1.5)
        t_post = find_phrase(("look", "at", "the", "chart"), t_out or 0.0)
        if t_post is None:
            t_post = _find_first(r"(?:chart|saved)", (t_out or 10.0) + 1.0)
        t_bal = _find_first(r"(?:balance|sits)", (t_post or 15.0) + 1.0)
        t_rules = _find_first(r"(?:risk|limit|trades)", (t_bal or 20.0) + 1.0)
        t_cta = _find_first(r"(?:start|link|profile)", (t_rules or 25.0) + 1.0)

    # The rules sentence begins with the risk percentage, before the word "risk".
    if t_rules is not None:
        idx = next((i for i, w in enumerate(flat) if abs(w["start"] - t_rules) < 0.002), None)
        if idx is not None:
            for back in (1, 2):
                j = idx - back
                if j >= 0 and "%" in flat[j]["text"] and (t_bal is None or flat[j]["start"] > t_bal):
                    t_rules = round(float(flat[j]["start"]), 3)
                    break

    if t_in is not None:
        beats["entry"] = t_in
    if t_out is not None and t_out > beats["entry"]:
        beats["exit"] = t_out
    if t_post is not None and t_post > beats["exit"]:
        beats["post"] = t_post
    if t_bal is not None and t_bal > beats["post"]:
        beats["balance"] = t_bal
    if t_rules is not None and t_rules > beats["balance"]:
        beats["rules"] = t_rules
    if t_cta is not None and t_cta > beats["rules"]:
        beats["cta"] = t_cta
    return beats


def _synthesize_higgsfield_api_audio(
    text: str,
    *,
    voice_id: str,
    out_mp3: Path,
    timeout_s: int = 90,
) -> Path:
    """Optional HTTP call to Higgsfield audio endpoint when HIGGSFIELD_API_KEY & HIGGSFIELD_AUDIO_ENDPOINT are set."""
    api_key = os.environ.get("HIGGSFIELD_API_KEY", "").strip()
    endpoint = os.environ.get("HIGGSFIELD_AUDIO_ENDPOINT", "").strip()
    if not api_key or not endpoint:
        raise RuntimeError("Higgsfield API credentials/endpoint not configured")
    payload = json.dumps({
        "model": HIGGSFIELD_AUDIO_MODEL,
        "use_case": "voiceover",
        "prompt": text,
        "voice_id": voice_id,
        "voice_type": "preset",
    }).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json, audio/mpeg",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        ctype = str(resp.headers.get("Content-Type", "")).lower()
        body = resp.read()
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    if "audio/" in ctype:
        out_mp3.write_bytes(body)
        return out_mp3
    data = json.loads(body.decode("utf-8"))
    audio_url = (
        data.get("audio_url")
        or (data.get("results") or {}).get("rawUrl")
        or data.get("url")
    )
    if not audio_url:
        raise RuntimeError("Higgsfield response missing audio URL")
    with urllib.request.urlopen(str(audio_url), timeout=timeout_s) as aresp:
        out_mp3.write_bytes(aresp.read())
    return out_mp3


def synthesize_challenge_voice(
    script: str,
    *,
    lang: str = "es",
    out_mp3: Path,
    voice_mp3: Path | None = None,
    rate: str | None = None,
    prefer_higgsfield: bool = True,
    precomputed_words: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Synthesize conversational male narration via Higgsfield (pre-rendered or API) with safe edge-tts fallback."""
    voice_id = HIGGSFIELD_VOICE_ID_ES if lang == "es" else HIGGSFIELD_VOICE_ID_EN
    tts_text = build_challenge_tts_text(script, lang=lang)

    # 1. Pre-rendered Higgsfield audio (e.g. generated via Higgsfield MCP generate_audio)
    if voice_mp3 is not None and Path(voice_mp3).is_file():
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        if Path(voice_mp3).resolve() != out_mp3.resolve():
            shutil.copy2(voice_mp3, out_mp3)
        words, cues, dur_s = align_audio_to_script_cues(
            out_mp3, script, lang=lang, precomputed_words=precomputed_words
        )
        return {
            "mp3": str(out_mp3),
            "tts_text": tts_text,
            "voice": f"higgsfield:{HIGGSFIELD_VOICE_NAME}",
            "voice_provider": "higgsfield",
            "voice_id": voice_id,
            "model": HIGGSFIELD_AUDIO_MODEL,
            "rate": "natural",
            "duration_s": dur_s,
            "words": words,
            "cues": cues,
            "captions_joined": " ".join(c["text"] for c in cues),
            "beat_times": detect_challenge_beat_times(words, dur_s, lang=lang),
        }

    # 2. Direct Higgsfield HTTP API if configured in environment
    if prefer_higgsfield and os.environ.get("HIGGSFIELD_API_KEY") and os.environ.get("HIGGSFIELD_AUDIO_ENDPOINT"):
        try:
            _synthesize_higgsfield_api_audio(tts_text, voice_id=voice_id, out_mp3=out_mp3)
            words, cues, dur_s = align_audio_to_script_cues(out_mp3, script, lang=lang)
            return {
                "mp3": str(out_mp3),
                "tts_text": tts_text,
                "voice": f"higgsfield:{HIGGSFIELD_VOICE_NAME}",
                "voice_provider": "higgsfield",
                "voice_id": voice_id,
                "model": HIGGSFIELD_AUDIO_MODEL,
                "rate": "natural",
                "duration_s": dur_s,
                "words": words,
                "cues": cues,
                "captions_joined": " ".join(c["text"] for c in cues),
                "beat_times": detect_challenge_beat_times(words, dur_s, lang=lang),
            }
        except Exception as exc:
            _LOG.warning("Higgsfield voice synthesis failed (%s); falling back safely to edge-tts", exc)

    # 3. Safe fallback to edge-tts
    res = synthesize_challenge_tts(script, lang=lang, out_mp3=out_mp3, rate=rate)
    res["voice_provider"] = "edge_tts"
    res["voice_id"] = res["voice"]
    res["beat_times"] = detect_challenge_beat_times(res["words"], float(res["duration_s"]), lang=lang)
    return res


# Audio Bed Generator (subtle energetic broadcast pulse, zero external files)
# ---------------------------------------------------------------------------
def _generate_broadcast_bed_wav(out_wav: Path, duration_s: float, sample_rate: int = 48000) -> Path:
    """Generate a warm, modern dark-fintech ambient synth music bed (zero copyright, pure numpy)."""
    import numpy as np

    n = int(math.ceil(duration_s * sample_rate))
    t = np.arange(n, dtype=np.float32) / float(sample_rate)

    # Subtle 4-chord progression (Am -> F -> C -> G, 4s per chord) for human creator storytelling
    chords = [
        (110.00, 164.81, 220.00, 261.63),  # Am
        (87.31,  130.81, 174.61, 220.00),  # F
        (130.81, 196.00, 261.63, 329.63),  # C
        (98.00,  146.83, 196.00, 246.94),  # G
    ]
    bar_s = 4.0
    pad_l = np.zeros(n, dtype=np.float32)
    pad_r = np.zeros(n, dtype=np.float32)
    chord_idx = (t // bar_s).astype(np.int32) % len(chords)
    chord_phase = (t % bar_s) / bar_s
    # Smooth crossfade envelope on chord boundaries
    bar_env = np.minimum(1.0, chord_phase / 0.08) * np.minimum(1.0, (1.0 - chord_phase) / 0.08)
    bar_env = 0.65 + 0.35 * bar_env

    for ci, freqs in enumerate(chords):
        mask = (chord_idx == ci).astype(np.float32)
        if not np.any(mask):
            continue
        f0, f1, f2, f3 = freqs
        c_l = (
            0.40 * np.sin(2.0 * np.pi * f0 * t)
            + 0.25 * np.sin(2.0 * np.pi * f1 * t)
            + 0.18 * np.sin(2.0 * np.pi * f2 * t + 0.2)
            + 0.10 * np.sin(2.0 * np.pi * f3 * t)
        )
        c_r = (
            0.40 * np.sin(2.0 * np.pi * (f0 * 1.001) * t)
            + 0.25 * np.sin(2.0 * np.pi * f1 * t + 0.3)
            + 0.18 * np.sin(2.0 * np.pi * (f2 * 0.999) * t)
            + 0.10 * np.sin(2.0 * np.pi * f3 * t + 0.5)
        )
        pad_l += c_l * mask
        pad_r += c_r * mask

    # Gentle 96 BPM warm pulse + soft sub-tick
    bpm = 96.0
    beat_phase = (t * (bpm / 60.0)) % 1.0
    pulse_env = 0.55 + 0.45 * np.exp(-beat_phase * 3.8)
    tick_phase = (t * (bpm / 30.0)) % 1.0
    tick = 0.025 * np.exp(-tick_phase * 55.0) * np.sin(2.0 * np.pi * 660.0 * t)

    sig_l = (pad_l * bar_env * pulse_env + tick) * 0.22
    sig_r = (pad_r * bar_env * pulse_env + tick) * 0.22

    # Smooth fade-in (0.5s) and fade-out (1.0s)
    fi = min(n, int(0.5 * sample_rate))
    fo = min(n, int(1.0 * sample_rate))
    if fi > 0:
        ramp_in = np.linspace(0.0, 1.0, fi, dtype=np.float32)
        sig_l[:fi] *= ramp_in
        sig_r[:fi] *= ramp_in
    if fo > 0:
        ramp_out = np.linspace(1.0, 0.0, fo, dtype=np.float32)
        sig_l[-fo:] *= ramp_out
        sig_r[-fo:] *= ramp_out

    pcm_l = np.clip(sig_l * 32767.0, -32767, 32767).astype(np.int16)
    pcm_r = np.clip(sig_r * 32767.0, -32767, 32767).astype(np.int16)
    stereo = np.column_stack([pcm_l, pcm_r]).ravel()
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo.tobytes())
    return out_wav


def _generate_beat_sfx_wav(
    out_wav: Path,
    duration_s: float,
    beat_times: dict[str, float] | None = None,
    sample_rate: int = 48000,
) -> Path:
    """Synthesize light whoosh & clean tick SFX on key narrative beats (entry, stop/exit, balance)."""
    import numpy as np

    n = int(math.ceil(duration_s * sample_rate))
    buf = np.zeros(n, dtype=np.float32)
    beats = beat_times or {}
    rng = np.random.default_rng(42)

    def _add_at(t0: float, clip: np.ndarray) -> None:
        i0 = int(round(max(0.0, t0) * sample_rate))
        if i0 >= n:
            return
        end = min(n, i0 + len(clip))
        buf[i0:end] += clip[: end - i0]

    def whoosh(duration: float = 0.34) -> np.ndarray:
        m = int(duration * sample_rate)
        tt = np.arange(m, dtype=np.float32) / float(sample_rate)
        noise = rng.standard_normal(m).astype(np.float32)
        # Band-limited air noise that remains audible on phone speakers.
        spectrum = np.fft.rfft(noise)
        freqs = np.fft.rfftfreq(m, 1.0 / sample_rate)
        spectrum[(freqs < 700) | (freqs > 5500)] = 0
        air = np.fft.irfft(spectrum, n=m).astype(np.float32)
        air /= max(1e-6, float(np.sqrt(np.mean(air ** 2))))
        env = np.minimum(1.0, tt / 0.035) * np.sin(np.pi * np.minimum(1.0, tt / duration)) ** 0.8
        return air * env

    def tone(freq: float, duration: float, decay: float = 7.0) -> np.ndarray:
        m = int(duration * sample_rate)
        tt = np.arange(m, dtype=np.float32) / float(sample_rate)
        env = np.exp(-tt * decay) * np.minimum(1.0, tt / 0.006)
        env *= np.minimum(1.0, (duration - tt) / 0.025)
        return (np.sin(2 * np.pi * freq * tt) + 0.3 * np.sin(2 * np.pi * freq * 2 * tt)) * env

    def normalized(clip: np.ndarray, rms: float) -> np.ndarray:
        clip = clip / max(1e-6, float(np.sqrt(np.mean(clip ** 2)))) * rms
        peak = float(np.max(np.abs(clip)))
        if peak > 0.32:
            clip *= 0.32 / peak
        return clip.astype(np.float32)

    # Levels sit below the normalized voice (about -15 LUFS), but above the music bed.
    if "entry" in beats:
        t0 = float(beats["entry"])
        _add_at(t0, normalized(tone(880.0, 0.36), 0.065))
        _add_at(t0 + 0.10, normalized(tone(1318.5, 0.30), 0.045))

    if "exit" in beats:
        t0 = float(beats["exit"])
        air = whoosh(0.38)
        low = tone(440.0, 0.38, decay=8.0)
        _add_at(t0, normalized(air, 0.055) + normalized(low, 0.040))

    if "balance" in beats:
        t0 = float(beats["balance"])
        for k, freq in enumerate((1174.7, 1046.5, 880.0)):
            _add_at(t0 + k * 0.22, normalized(tone(freq, 0.17, decay=13.0), 0.065))

    pcm = np.clip(buf * 32767.0, -32767, 32767).astype(np.int16)
    stereo = np.column_stack([pcm, pcm]).ravel()
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo.tobytes())
    return out_wav


# ---------------------------------------------------------------------------
# Font & Drawing Helpers (Broadcast-grade PIL Renderer)
# ---------------------------------------------------------------------------
_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

_BOLD_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
_REG_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)
_MONO_BOLD_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _get_font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    key = (kind, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    cands = (
        _BOLD_FONT_CANDIDATES
        if kind == "bold"
        else _MONO_BOLD_CANDIDATES
        if kind == "mono"
        else _REG_FONT_CANDIDATES
    )
    for p in cands:
        if Path(p).is_file():
            f = ImageFont.truetype(p, size)
            _FONT_CACHE[key] = f
            return f
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _make_background_base(is_loss: bool) -> Image.Image:
    """Create sleek dark midnight broadcast canvas (1080x1920) with subtle grid and ambient glow."""
    import numpy as np

    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    # Vertical gradient: #060A13 -> #0C1425 -> #070C17
    r = 6.0 + 10.0 * np.sin(yy * np.pi)
    g = 10.0 + 14.0 * np.sin(yy * np.pi)
    b = 19.0 + 22.0 * np.sin(yy * np.pi)
    # Subtle top-center radial glow
    dist2 = ((xx - 0.5) * 1.4) ** 2 + ((yy - 0.14) * 2.2) ** 2
    glow = np.exp(-dist2 * 5.0)
    if is_loss:
        r = r + glow * 34.0
        g = g + glow * 10.0
        b = b + glow * 14.0
    else:
        r = r + glow * 8.0
        g = g + glow * 34.0
        b = b + glow * 22.0
    arr = np.stack([
        np.clip(r, 0, 255),
        np.clip(g, 0, 255),
        np.clip(b, 0, 255),
    ], axis=-1).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img, "RGBA")
    # Subtle architectural grid
    for gx in range(54, W, 108):
        draw.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 8), width=1)
    for gy in range(80, H, 108):
        draw.line([(0, gy), (W, gy)], fill=(255, 255, 255, 8), width=1)
    return img


def _draw_rounded_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    *,
    radius: int = 20,
    fill: tuple[int, int, int, int] = (14, 22, 38, 232),
    outline: tuple[int, int, int, int] = (52, 72, 108, 140),
    width: int = 2,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _draw_text_centered(
    draw: ImageDraw.ImageDraw,
    cx: float,
    y: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int, int] | tuple[int, int, int],
) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    draw.text((cx - tw / 2.0, y), text, font=font, fill=fill)


def _draw_candlestick_chart(
    draw: ImageDraw.ImageDraw,
    *,
    box: tuple[int, int, int, int],
    candles: list[dict[str, Any]],
    reveal_frac: float,
    entry_time_et: str,
    exit_time_et: str,
    scoreboard: dict[str, Any],
    lang: str,
    ticker: str,
    post_stop_continued: bool,
    t_s: float,
    t_entry: float,
    t_exit: float,
    t_post: float,
) -> None:
    """Draw animated real 1-minute candlestick chart with entry/stop markers."""
    x0, y0, x1, y1 = box
    _draw_rounded_card(
        draw, box, radius=24, fill=(10, 17, 30, 242), outline=(56, 78, 118, 165), width=2
    )

    f_hdr = _get_font("bold", 25)
    f_sub = _get_font("mono", 20)
    f_axis = _get_font("mono", 18)
    f_tag = _get_font("bold", 20)

    sym = (scoreboard.get("symbols_traded") or ["US30"])[0]
    date_lbl = scoreboard["date_label_es"] if lang == "es" else scoreboard["date_label_en"]
    hdr_left = (
        f"{sym} ({ticker} · 1 min · {date_lbl})"
        if lang == "es"
        else f"{sym} ({ticker} · 1m · {date_lbl})"
    )
    zone = "NY" if lang == "es" else "ET"
    header_parts: list[str] = []
    has_trades = bool(scoreboard.get("day_trades")) and int(scoreboard.get("trades_taken", 0)) > 0
    # Preserve legacy rendering for scoreboards that predate these fields.
    if "trades_taken" not in scoreboard:
        has_trades = True
    if has_trades and t_s + 1e-6 >= t_entry:
        header_parts.append(f"{'ENTRADA' if lang == 'es' else 'ENTRY'} {entry_time_et} {zone}")
    if has_trades and t_s + 1e-6 >= t_exit:
        header_parts.append(f"{'SALIDA' if lang == 'es' else 'EXIT'} {exit_time_et} {zone}")
    hdr_right = " · ".join(header_parts) if header_parts else ("HORA DE NY" if lang == "es" else "NEW YORK TIME")
    draw.text((x0 + 24, y0 + 18), hdr_left, font=f_hdr, fill=(241, 245, 249))
    rb = draw.textbbox((0, 0), hdr_right, font=f_sub)
    draw.text((x1 - 24 - (rb[2] - rb[0]), y0 + 22), hdr_right, font=f_sub, fill=(148, 163, 184))
    draw.line([(x0 + 20, y0 + 58), (x1 - 20, y0 + 58)], fill=(45, 62, 92, 160), width=1)

    px0, py0, px1, py1 = x0 + 26, y0 + 76, x1 - 110, y1 - 52
    pw, ph = px1 - px0, py1 - py0

    lows = [c["l"] for c in candles]
    highs = [c["h"] for c in candles]
    p_min = min(lows)
    p_max = max(highs)
    pad = max(10.0, (p_max - p_min) * 0.14)
    y_min = p_min - pad
    y_max = p_max + pad

    def py(price: float) -> float:
        return py1 - ((price - y_min) / max(1e-6, y_max - y_min)) * ph

    # Horizontal grid + price labels
    for k in range(5):
        frac = k / 4.0
        val = y_min + frac * (y_max - y_min)
        gy = py(val)
        draw.line([(px0, gy), (px1, gy)], fill=(40, 56, 84, 110), width=1)
        draw.text((px1 + 10, gy - 10), f"{val:,.0f}", font=f_axis, fill=(130, 148, 178))

    n = len(candles)
    step_x = pw / max(1, n)
    cw = max(8, int(step_x * 0.58))

    def cx(i: int) -> float:
        return px0 + (i + 0.5) * step_x

    entry_idx = next((i for i, c in enumerate(candles) if c["time_et"] == entry_time_et), None)
    exit_idx = next((i for i, c in enumerate(candles) if c["time_et"] == exit_time_et), None)

    if not has_trades:
        entry_idx = None
        exit_idx = None

    visible_count = max(2, min(n, int(math.ceil(reveal_frac * n))))
    now = t_s + 1e-6

    def phase(start_t: float, end_t: float, first: int, last: int) -> int:
        # Progress through [first, last), never revealing the next beat early.
        if end_t <= start_t:
            return first
        u = min(1.0, max(0.0, (t_s - start_t) / (end_t - start_t)))
        return min(max(first, last - 1), first + int((last - first) * u)) if last > first else first

    if entry_idx is not None and exit_idx is not None and entry_idx <= exit_idx:
        if now < t_entry:
            visible_count = max(1, phase(0.0, t_entry, max(1, entry_idx // 2), entry_idx + 1)) if entry_idx > 0 else 1
        elif now < t_exit:
            visible_count = phase(t_entry, t_exit, entry_idx + 1, exit_idx + 1)
        elif now < t_post:
            visible_count = exit_idx + 1
        else:
            visible_count = n
    elif now >= t_post:
        visible_count = n

    # Shaded loss/risk zone between entry and exit once exit is reached
    if entry_idx is not None and exit_idx is not None and now >= t_exit and visible_count > exit_idx:
        ey_entry = py(candles[entry_idx]["c"])
        ey_exit = py(candles[exit_idx]["l"])
        zt, zb = min(ey_entry, ey_exit), max(ey_entry, ey_exit)
        draw.rectangle(
            [(cx(entry_idx), zt), (cx(exit_idx), zb)],
            fill=(239, 68, 68, 42),
            outline=(239, 68, 68, 130),
            width=1,
        )

    # Draw candles up to visible_count
    for i in range(visible_count):
        c = candles[i]
        x_mid = cx(i)
        is_up = c["c"] >= c["o"]
        col = (34, 197, 94) if is_up else (239, 68, 68)
        # Wick
        draw.line([(x_mid, py(c["h"])), (x_mid, py(c["l"]))], fill=col, width=3)
        # Body
        bt = py(max(c["o"], c["c"]))
        bb = py(min(c["o"], c["c"]))
        if bb - bt < 3:
            bb = bt + 3
        draw.rectangle(
            [(x_mid - cw / 2.0, bt), (x_mid + cw / 2.0, bb)],
            fill=col,
        )

    # Highlight latest visible candle pulse
    if visible_count > 0:
        li = visible_count - 1
        lx = cx(li)
        ly = py(candles[li]["c"])
        draw.ellipse([(lx - 7, ly - 7), (lx + 7, ly + 7)], fill=(250, 204, 21, 210))

    # Entry marker
    if entry_idx is not None and visible_count > entry_idx and now >= t_entry:
        ex = cx(entry_idx)
        ey = py(candles[entry_idx]["c"])
        # Dashed horizontal line
        for dx in range(int(px0), int(px1), 14):
            draw.line([(dx, ey), (min(dx + 8, px1), ey)], fill=(34, 197, 94, 175), width=2)
        draw.ellipse([(ex - 10, ey - 10), (ex + 10, ey + 10)], fill=(34, 197, 94), outline=(255, 255, 255), width=3)
        trades = scoreboard.get("day_trades") or []
        side = str(trades[0]["side"]).upper() if trades else "BUY"
        lbl = (
            f"ENTRADA {'COMPRA' if side == 'BUY' else 'VENTA'} · {entry_time_et} NY"
            if lang == "es"
            else f"ENTRY {side} · {entry_time_et} ET"
        )
        lb = draw.textbbox((0, 0), lbl, font=f_tag)
        lw = lb[2] - lb[0] + 24
        bx = max(px0 + 4, min(px1 - lw - 4, ex - lw / 2.0))
        by = max(py0 + 6, ey - 52)
        draw.rounded_rectangle([(bx, by), (bx + lw, by + 36)], radius=10, fill=(16, 120, 62, 240), outline=(74, 222, 128, 255), width=2)
        draw.text((bx + 12, by + 6), lbl, font=f_tag, fill=(255, 255, 255))

    # Stop / Exit marker
    if exit_idx is not None and visible_count > exit_idx and now >= t_exit:
        sx = cx(exit_idx)
        sy = py(candles[exit_idx]["l"])
        for dx in range(int(px0), int(px1), 14):
            draw.line([(dx, sy), (min(dx + 8, px1), sy)], fill=(239, 68, 68, 190), width=2)
        draw.ellipse([(sx - 10, sy - 10), (sx + 10, sy + 10)], fill=(239, 68, 68), outline=(255, 255, 255), width=3)
        pts = float(scoreboard.get("day_pnl_pts", 0.0))
        day_usd = float(scoreboard["day_pnl_usd"])
        lbl = (
            f"SALIDA {pts:+.1f} PTOS · {_fmt_signed_usd(day_usd)} · {exit_time_et} NY"
            if lang == "es"
            else f"STOP {pts:+.1f} PTS · {_fmt_signed_usd(day_usd)} · {exit_time_et} ET"
        )
        lb = draw.textbbox((0, 0), lbl, font=f_tag)
        lw = lb[2] - lb[0] + 24
        bx = max(px0 + 4, min(px1 - lw - 4, sx - lw / 2.0 + 40))
        by = min(py1 - 44, sy + 18)
        draw.rounded_rectangle([(bx, by), (bx + lw, by + 36)], radius=10, fill=(165, 26, 36, 245), outline=(252, 165, 165, 255), width=2)
        draw.text((bx + 12, by + 6), lbl, font=f_tag, fill=(255, 255, 255))

    # Post-stop continuation callout
    if post_stop_continued and exit_idx is not None and now >= t_post and visible_count > exit_idx + 4:
        after_slice = candles[exit_idx + 1 : visible_count]
        if after_slice:
            low_i = exit_idx + 1 + min(range(len(after_slice)), key=lambda j: after_slice[j]["l"])
            ax = cx(low_i)
            ay = py(candles[low_i]["l"])
            lbl = "DESPUÉS DE SALIR: CAÍDA DOBLE" if lang == "es" else "WITHOUT STOP: 2X DROP"
            lb = draw.textbbox((0, 0), lbl, font=f_tag)
            lw = lb[2] - lb[0] + 22
            bx = max(px0 + 6, min(px1 - lw - 6, ax - lw / 2.0))
            by = max(py0 + 8, min(py1 - 44, ay - 46))
            draw.rounded_rectangle([(bx, by), (bx + lw, by + 34)], radius=10, fill=(146, 64, 14, 240), outline=(251, 191, 36, 255), width=2)
            draw.text((bx + 11, by + 5), lbl, font=f_tag, fill=(254, 243, 199))

    # Time axis labels
    tick_indices = sorted(set([0, n // 3, (2 * n) // 3, n - 1]))
    if entry_idx is not None:
        tick_indices = sorted(set([0, entry_idx, exit_idx if exit_idx is not None else n // 2, n - 1]))
    for ti in tick_indices:
        if 0 <= ti < n:
            tx = cx(ti)
            tl = candles[ti]["time_et"]
            tb = draw.textbbox((0, 0), tl, font=f_axis)
            draw.text((tx - (tb[2] - tb[0]) / 2.0, py1 + 12), tl, font=f_axis, fill=(148, 163, 184))


def _draw_pl_timeline_fallback(
    draw: ImageDraw.ImageDraw,
    *,
    box: tuple[int, int, int, int],
    scoreboard: dict[str, Any],
    reveal_frac: float,
    lang: str,
    entry_time_et: str,
    exit_time_et: str,
) -> None:
    """Clean animated P/L timeline used ONLY if real market candles cannot be fetched (never invents prices)."""
    x0, y0, x1, y1 = box
    _draw_rounded_card(
        draw, box, radius=24, fill=(10, 17, 30, 242), outline=(56, 78, 118, 165), width=2
    )
    f_hdr = _get_font("bold", 25)
    f_sub = _get_font("mono", 20)
    hdr = "LÍNEA DE P/L REAL · DEMO" if lang == "es" else "REAL DEMO P/L TIMELINE"
    draw.text((x0 + 24, y0 + 18), hdr, font=f_hdr, fill=(241, 245, 249))
    draw.line([(x0 + 20, y0 + 58), (x1 - 20, y0 + 58)], fill=(45, 62, 92, 160), width=1)

    px0, py0, px1, py1 = x0 + 60, y0 + 110, x1 - 60, y1 - 80
    mid_y = (py0 + py1) / 2.0
    draw.line([(px0, mid_y), (px1, mid_y)], fill=(71, 85, 105, 160), width=2)

    day_usd = float(scoreboard["day_pnl_usd"])
    pts_xy = [
        (px0, mid_y),
        (px0 + (px1 - px0) * 0.35, mid_y),
        (px0 + (px1 - px0) * 0.72, mid_y + (95 if day_usd < 0 else -95)),
        (px1, mid_y + (95 if day_usd < 0 else -95)),
    ]
    n_seg = max(1, int(reveal_frac * (len(pts_xy) - 1) * 20))
    dense: list[tuple[float, float]] = []
    for i in range(len(pts_xy) - 1):
        ax, ay = pts_xy[i]
        bx, by = pts_xy[i + 1]
        for s in range(20):
            u = s / 20.0
            dense.append((ax + (bx - ax) * u, ay + (by - ay) * u))
    dense.append(pts_xy[-1])
    sub = dense[: max(2, min(len(dense), n_seg))]
    col = (239, 68, 68) if day_usd < 0 else (34, 197, 94)
    draw.line(sub, fill=col, width=6)
    ex, ey = sub[-1]
    draw.ellipse([(ex - 9, ey - 9), (ex + 9, ey + 9)], fill=col, outline=(255, 255, 255), width=3)
    fallback_time = "HORA DE NY" if lang == "es" else f"09:30 ET · {entry_time_et} -> {exit_time_et} ET"
    draw.text((px0, py1 + 14), fallback_time, font=f_sub, fill=(148, 163, 184))


def _draw_equity_sparkline(
    draw: ImageDraw.ImageDraw,
    *,
    box: tuple[int, int, int, int],
    equity_curve: list[dict[str, Any]],
    reveal_frac: float,
    lang: str,
    current_balance: float | None = None,
    hide_current: bool = False,
) -> None:
    """Draw animated running equity-curve sparkline since Dec 26."""
    x0, y0, x1, y1 = box
    _draw_rounded_card(draw, box, radius=20, fill=(12, 20, 35, 238), outline=(52, 72, 108, 155), width=2)
    f_title = _get_font("bold", 21)
    f_lbl = _get_font("mono", 17)
    f_val = _get_font("bold", 22)

    title = "CURVA DE SALDO" if lang == "es" else "EQUITY CURVE"
    draw.text((x0 + 20, y0 + 16), title, font=f_title, fill=(226, 232, 240))

    if not equity_curve:
        return
    axis_vals = [float(p["balance"]) for p in equity_curve]
    if current_balance is not None:
        equity_curve = [dict(p) for p in equity_curve]
        if hide_current and len(equity_curve) > 1:
            equity_curve = equity_curve[:-1]
        else:
            equity_curve[-1]["balance"] = current_balance
    px0, py0, px1, py1 = x0 + 28, y0 + 68, x1 - 28, y1 - 48
    vals = [float(p["balance"]) for p in equity_curve]
    vmin = min(axis_vals + [500.0]) - 2.5
    vmax = max(axis_vals + [500.0]) + 2.5

    def map_y(v: float) -> float:
        return py1 - ((v - vmin) / max(1e-6, vmax - vmin)) * (py1 - py0)

    # $500 baseline
    y500 = map_y(500.0)
    for dx in range(int(px0), int(px1), 12):
        draw.line([(dx, y500), (min(dx + 6, px1), y500)], fill=(100, 116, 139, 150), width=1)
    draw.text((px0, y500 - 22), "$500", font=f_lbl, fill=(148, 163, 184))

    n = len(equity_curve)
    coords = [
        (px0 + (i / max(1, n - 1)) * (px1 - px0), map_y(vals[i]))
        for i in range(n)
    ]
    # Interpolate along polyline by reveal_frac
    total_segs = max(1, n - 1)
    prog = max(0.05, min(1.0, reveal_frac)) * total_segs
    seg_i = min(total_segs - 1, int(prog))
    seg_u = prog - seg_i
    drawn_pts = list(coords[: seg_i + 1])
    if seg_i < n - 1:
        ax, ay = coords[seg_i]
        bx, by = coords[seg_i + 1]
        drawn_pts.append((ax + (bx - ax) * seg_u, ay + (by - ay) * seg_u))

    line_col = (248, 113, 113) if vals[-1] < 500.0 else (52, 211, 153)
    if len(drawn_pts) >= 2:
        draw.line(drawn_pts, fill=line_col, width=5)
    for i, (cx_p, cy_p) in enumerate(coords):
        if i <= seg_i + (1 if seg_u > 0.95 else 0):
            draw.ellipse([(cx_p - 5, cy_p - 5), (cx_p + 5, cy_p + 5)], fill=line_col)
    lx, ly = drawn_pts[-1]
    draw.ellipse([(lx - 8, ly - 8), (lx + 8, ly + 8)], fill=(250, 204, 21), outline=(255, 255, 255), width=2)

    # First and last date labels
    lbl_first = equity_curve[0]["label_es"] if lang == "es" else equity_curve[0]["label_en"]
    lbl_last = equity_curve[-1]["label_es"] if lang == "es" else equity_curve[-1]["label_en"]
    draw.text((px0, py1 + 10), lbl_first, font=f_lbl, fill=(148, 163, 184))
    lb = draw.textbbox((0, 0), lbl_last, font=f_lbl)
    draw.text((px1 - (lb[2] - lb[0]), py1 + 10), lbl_last, font=f_lbl, fill=(148, 163, 184))

    bal_txt = f"${vals[-1]:.2f}"
    vb = draw.textbbox((0, 0), bal_txt, font=f_val)
    draw.text((x1 - 20 - (vb[2] - vb[0]), y0 + 15), bal_txt, font=f_val, fill=line_col)


def _draw_rules_checklist(
    draw: ImageDraw.ImageDraw,
    *,
    box: tuple[int, int, int, int],
    scoreboard: dict[str, Any],
    checked_count: int,
    lang: str,
) -> None:
    """Draw animated Zuri rules checklist."""
    x0, y0, x1, y1 = box
    _draw_rounded_card(draw, box, radius=20, fill=(12, 20, 35, 238), outline=(52, 72, 108, 155), width=2)
    f_title = _get_font("bold", 21)
    f_item = _get_font("bold", 21)
    f_chk = _get_font("bold", 22)

    title = "REGLAS DE ZURI" if lang == "es" else "ZURI'S RULES"
    draw.text((x0 + 20, y0 + 16), title, font=f_title, fill=(250, 204, 21))

    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))
    items = (
        [
            "1% riesgo por operación",
            f"Máx. {max_t} operaciones ({taken}/{max_t})",
            "Límite diario de 2%",
        ]
        if lang == "es"
        else [
            "1% risk per trade",
            f"Max {max_t} trades ({taken}/{max_t})",
            "2% daily loss limit",
        ]
    )

    row_y = y0 + 66
    for idx, label in enumerate(items):
        active = idx < checked_count
        pill_fill = (16, 78, 48, 220) if active else (24, 34, 54, 180)
        pill_out = (52, 211, 153, 230) if active else (58, 74, 102, 140)
        draw.rounded_rectangle(
            [(x0 + 18, row_y), (x1 - 18, row_y + 58)],
            radius=12,
            fill=pill_fill,
            outline=pill_out,
            width=2,
        )
        # Check circle
        cx_c = x0 + 46
        cy_c = row_y + 29
        if active:
            draw.ellipse([(cx_c - 15, cy_c - 15), (cx_c + 15, cy_c + 15)], fill=(34, 197, 94))
            draw.text((cx_c - 8, cy_c - 13), "✓", font=f_chk, fill=(255, 255, 255))
            txt_col = (240, 253, 244)
        else:
            draw.ellipse([(cx_c - 15, cy_c - 15), (cx_c + 15, cy_c + 15)], outline=(100, 116, 139), width=2)
            txt_col = (148, 163, 184)
        draw.text((x0 + 74, row_y + 16), label, font=f_item, fill=txt_col)
        row_y += max(70, (y1 - y0 - 66 - 74) // 2)


def _draw_burned_in_captions(
    draw: ImageDraw.ImageDraw,
    *,
    cues: list[dict[str, Any]],
    t_s: float,
    y_center: int = 1240,
) -> None:
    """Draw word-highlighted burned-in captions matching the spoken TTS narration."""
    active_cue = None
    for c in cues:
        if c["start"] - 0.05 <= t_s <= c["end"] + 0.18:
            active_cue = c
            break
    if active_cue is None:
        return

    # Keep captions centered and clear of the Shorts action buttons on the right.
    words = active_cue["words"]
    max_w = 820.0

    def text_width(text: str, font: ImageFont.FreeTypeFont) -> float:
        return float(draw.textlength(text, font=font))

    for size in range(54, 37, -2):
        f_cap = _get_font("bold", size)
        lines: list[list[dict[str, Any]]] = [[]]
        cur_w = 0.0
        space_w = text_width(" ", f_cap)
        for w in words:
            ww = text_width(w["text"], f_cap)
            if lines[-1] and cur_w + space_w + ww > max_w:
                lines.append([w])
                cur_w = ww
            else:
                lines[-1].append(w)
                cur_w = (cur_w + space_w + ww) if len(lines[-1]) > 1 else ww
        if len(lines) <= 2 and all(text_width(w["text"], f_cap) <= max_w for w in words):
            break

    line_h = size + 14
    total_h = len(lines) * line_h + 26
    # Compute widest line for pill backdrop
    widest = 0.0
    line_widths: list[float] = []
    for ln in lines:
        lw = sum(text_width(w["text"], f_cap) for w in ln) + space_w * max(0, len(ln) - 1)
        line_widths.append(lw)
        widest = max(widest, lw)

    pill_w = min(980.0, widest + 56.0)
    px0 = (W - pill_w) / 2.0
    py0 = y_center - total_h / 2.0
    draw.rounded_rectangle(
        [(px0, py0), (px0 + pill_w, py0 + total_h)],
        radius=22,
        fill=(5, 10, 20, 224),
        outline=(245, 158, 11, 140),
        width=2,
    )

    cur_y = py0 + 13
    for ln, lw in zip(lines, line_widths):
        cur_x = (W - lw) / 2.0
        for w in ln:
            is_now = w["start"] - 0.04 <= t_s <= w["end"] + 0.08
            col = (250, 204, 21) if is_now else (248, 250, 252)
            # Subtle shadow
            draw.text((cur_x + 2, cur_y + 2), w["text"], font=f_cap, fill=(0, 0, 0, 180))
            draw.text((cur_x, cur_y), w["text"], font=f_cap, fill=col)
            cur_x += text_width(w["text"], f_cap) + space_w
        cur_y += line_h


def _render_challenge_frame(
    *,
    base_bg: Image.Image,
    t_s: float,
    total_dur_s: float,
    scoreboard: dict[str, Any],
    candle_data: dict[str, Any],
    cues: list[dict[str, Any]],
    lang: str,
    entry_time_et: str,
    exit_time_et: str,
    post_stop_continued: bool,
    has_pip_corner: bool = False,
    beat_times: dict[str, float] | None = None,
) -> Image.Image:
    """Render one crisp 1080x1920 broadcast frame at timestamp t_s."""
    img = base_bg.copy()
    draw = ImageDraw.Draw(img, "RGBA")

    day_n = int(scoreboard["day_number"])
    prev_bal = float(scoreboard.get("previous_balance_usd", scoreboard["start_balance_usd"]))
    final_bal = float(scoreboard["balance_usd"])
    day_usd = float(scoreboard["day_pnl_usd"])
    day_pct = float(scoreboard["day_pnl_pct"])
    run_pct = float(scoreboard["running_pnl_pct"])
    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))
    is_loss = day_usd < 0

    # Key timeline beats (synced to spoken audio when beat_times provided; proportional fallback otherwise)
    bt = beat_times or {}
    t_entry = float(bt.get("entry", total_dur_s * 0.16))
    t_exit = float(bt.get("exit", total_dur_s * 0.34))
    t_post = float(bt.get("post", total_dur_s * 0.56))
    t_balance = float(bt.get("balance", t_exit))
    t_rules = float(bt.get("rules", total_dur_s * 0.68))
    t_cta = float(bt.get("cta", total_dur_s * 0.84))

    # 1. Top Header Pills (visible from 0.0 s — ZERO title-box flash)
    f_pill = _get_font("bold", 23)
    badge_left = f"RETO DEMO $500 · DÍA {day_n}" if lang == "es" else f"$500 DEMO CHALLENGE · DAY {day_n}"
    b1 = draw.textbbox((0, 0), badge_left, font=f_pill)
    b1w = b1[2] - b1[0] + 34
    draw.rounded_rectangle(
        [(42, 34), (42 + b1w, 78)],
        radius=16,
        fill=(30, 41, 59, 235),
        outline=(245, 158, 11, 220),
        width=2,
    )
    draw.text((59, 43), badge_left, font=f_pill, fill=(253, 224, 71))

    date_lbl = scoreboard["date_label_es"] if lang == "es" else scoreboard["date_label_en"]
    sym = (scoreboard.get("symbols_traded") or ["US30"])[0]
    badge_right = f"{date_lbl} · {sym}"
    b2 = draw.textbbox((0, 0), badge_right, font=f_pill)
    b2w = b2[2] - b2[0] + 30
    right_anchor = (PIP_X - 14) if has_pip_corner else (W - 42)
    draw.rounded_rectangle(
        [(right_anchor - b2w, 34), (right_anchor, 78)],
        radius=16,
        fill=(15, 23, 42, 230),
        outline=(96, 165, 250, 175),
        width=2,
    )
    draw.text((right_anchor - b2w + 15, 43), badge_right, font=f_pill, fill=(224, 242, 254))

    if has_pip_corner:
        draw.ellipse([(PIP_X - 2, PIP_Y - 2), (PIP_X + PIP_SIZE + 2, PIP_Y + PIP_SIZE + 2)], outline=(245, 158, 11, 220), width=3)

    # 2. Big Cold-Open Hook Headline (live immediately at t = 0.0 s)
    f_hook = _get_font("bold", 42)
    hook_txt = scoreboard["cold_open_es"] if lang == "es" else scoreboard["cold_open_en"]
    if t_s >= t_cta:
        hook_txt = (
            f"¿QUÉ PASA EN EL DÍA {day_n + 1}? · 9:30 NY"
            if lang == "es"
            else f"WHAT HAPPENS ON DAY {day_n + 1}? · 9:30 NY"
        )
    # Fit hook text nicely within safe width
    max_hook_w = (PIP_X - 42 - 18) if has_pip_corner else (W - 84)
    for hook_size in range(42, 23, -1):
        f_hook = _get_font("bold", hook_size)
        if draw.textlength(hook_txt, font=f_hook) <= max_hook_w:
            break
    hook_col = (248, 250, 252) if t_s < t_cta else (253, 224, 71)
    draw.text((42, 98), hook_txt, font=f_hook, fill=hook_col)

    # 3. Animated 4-Card Scoreboard Strip (y = 172..328)
    # Balance, today's result and cumulative result roll together on the balance beat.
    if t_s + 1e-6 < t_balance:
        roll = 0.0
    elif t_s < t_balance + 1.2:
        u = max(0.0, (t_s - t_balance) / 1.2)
        roll = 1.0 - (1.0 - u) ** 3
    else:
        roll = 1.0

    initial_bal = float(scoreboard.get("start_balance_usd", CHALLENGE_START_BALANCE_USD))
    if roll <= 0.0:
        disp_bal = prev_bal
        disp_day = disp_day_pct = 0.0
        disp_run = (prev_bal - initial_bal) / initial_bal * 100.0 if initial_bal else 0.0
        disp_taken = 0
    elif roll >= 1.0:
        disp_bal = final_bal
        disp_day, disp_day_pct, disp_run = day_usd, day_pct, run_pct
        disp_taken = taken
    else:
        disp_bal = round(prev_bal + (final_bal - prev_bal) * roll, 2)
        disp_day = day_usd * roll
        disp_day_pct = day_pct * roll
        initial_run = (prev_bal - initial_bal) / initial_bal * 100.0 if initial_bal else 0.0
        disp_run = initial_run + (run_pct - initial_run) * roll
        disp_taken = taken

    day_color = (203, 213, 225) if abs(disp_day) < 0.005 else ((248, 113, 113) if disp_day < 0 else (74, 222, 128))

    cards_spec = (
        [
            ("SALDO", f"${disp_bal:.2f}", "CUENTA DEMO", (248, 250, 252)),
            ("HOY", _fmt_signed_usd(disp_day), _fmt_signed_pct(disp_day_pct), day_color),
            ("OPERACIONES", f"{disp_taken} / {max_t}", "MÁX. 2/DÍA", (96, 165, 250)),
            ("TOTAL", _fmt_signed_pct(disp_run), "DESDE $500", (251, 191, 36) if round(disp_run, 2) < 0 else (74, 222, 128)),
        ]
        if lang == "es"
        else [
            ("BALANCE", f"${disp_bal:.2f}", "DEMO ACCOUNT", (248, 250, 252)),
            ("TODAY", _fmt_signed_usd(disp_day), _fmt_signed_pct(disp_day_pct), day_color),
            ("TRADES", f"{disp_taken} / {max_t}", "MAX 2/DAY", (96, 165, 250)),
            ("TOTAL", _fmt_signed_pct(disp_run), "FROM $500", (251, 191, 36) if round(disp_run, 2) < 0 else (74, 222, 128)),
        ]
    )

    f_clbl = _get_font("bold", 19)
    f_cval = _get_font("bold", 36)
    f_csub = _get_font("mono", 18)
    card_w = 236
    gap_x = 17
    start_x = 42
    for i, (lbl, val, sub, col) in enumerate(cards_spec):
        cx0 = start_x + i * (card_w + gap_x)
        cy0 = 172
        _draw_rounded_card(
            draw,
            (cx0, cy0, cx0 + card_w, cy0 + 148),
            radius=18,
            fill=(14, 23, 40, 240),
            outline=(56, 78, 118, 160),
            width=2,
        )
        _draw_text_centered(draw, cx0 + card_w / 2.0, cy0 + 16, lbl, f_clbl, (148, 163, 184))
        _draw_text_centered(draw, cx0 + card_w / 2.0, cy0 + 52, val, f_cval, col)
        _draw_text_centered(draw, cx0 + card_w / 2.0, cy0 + 108, sub, f_csub, (186, 200, 220))

    # 4. Rule Status Full-Width Banner (y = 336..388)
    status_txt = scoreboard["rule_status_es"] if lang == "es" else scoreboard["rule_status_en"]
    draw.rounded_rectangle(
        [(42, 336), (W - 42, 388)],
        radius=14,
        fill=(18, 48, 38, 225) if not (scoreboard.get("outcome_kind") == "loss_limit_hit") else (120, 26, 36, 230),
        outline=(52, 211, 153, 210) if not (scoreboard.get("outcome_kind") == "loss_limit_hit") else (248, 113, 113, 220),
        width=2,
    )
    f_stat = _get_font("bold", 23)
    _draw_text_centered(draw, W / 2.0, 349, f"●  {status_txt}", f_stat, (236, 253, 245))

    # 5. Main Visual: Animated Real Candlestick Chart (y = 406..1148)
    chart_box = (42, 406, W - 42, 1148)
    candles = candle_data.get("candles") or []
    # Smoothly reveal candles across 0..75% of video duration
    chart_reveal = min(1.0, max(0.08, (t_s / max(1.0, total_dur_s * 0.72))))
    if candles:
        _draw_candlestick_chart(
            draw,
            box=chart_box,
            candles=candles,
            reveal_frac=chart_reveal,
            entry_time_et=entry_time_et,
            exit_time_et=exit_time_et,
            scoreboard=scoreboard,
            lang=lang,
            ticker=str(candle_data.get("ticker") or "^DJI"),
            post_stop_continued=post_stop_continued,
            t_s=t_s,
            t_entry=t_entry,
            t_exit=t_exit,
            t_post=t_post,
        )
    else:
        _draw_pl_timeline_fallback(
            draw,
            box=chart_box,
            scoreboard=scoreboard,
            reveal_frac=chart_reveal,
            lang=lang,
            entry_time_et=entry_time_et,
            exit_time_et=exit_time_et,
        )

    # 6. Large captions sit directly below the chart, above the lower Shorts UI.
    _draw_burned_in_captions(draw, cues=cues, t_s=t_s, y_center=1240)

    # 7. Lower split: running equity curve + rules checklist or final CTA
    eq_reveal = min(1.0, max(0.15, (t_s / max(1.0, total_dur_s * 0.58))))
    if t_s < t_cta:
        _draw_equity_sparkline(
            draw,
            box=(42, 1332, 530, 1704),
            equity_curve=scoreboard.get("equity_curve") or [],
            reveal_frac=1.0,
            lang=lang,
            current_balance=disp_bal,
            hide_current=roll <= 0.0,
        )
        if t_s < t_rules:
            chk_n = 1 if t_s >= t_exit else 0
        elif t_s < t_rules + 1.5:
            chk_n = 2
        else:
            chk_n = 3
        _draw_rules_checklist(
            draw,
            box=(550, 1332, W - 42, 1704),
            scoreboard=scoreboard,
            checked_count=chk_n,
            lang=lang,
        )
    else:
        # 8. Final CTA fills the lower area once the completed rules have been shown.
        draw.rounded_rectangle(
            [(72, 1332), (W - 72, 1704)],
            radius=24,
            fill=(245, 158, 11, 245),
            outline=(254, 240, 138, 255),
            width=3,
        )
        cta_top = "EMPIEZA EN 3 PASOS" if lang == "es" else "START IN 3 STEPS"
        cta_mid = "Enlace en el perfil" if lang == "es" else "Link in profile"
        _draw_text_centered(draw, W / 2.0, 1450, cta_top, _get_font("bold", 62), (15, 23, 42))
        _draw_text_centered(draw, W / 2.0, 1545, cta_mid, _get_font("bold", 42), (15, 23, 42))

    # 9. Persistent Compliance Footer Pill (visible 0.0 s to end, above mobile safe zone)
    disc = DEMO_DISCLAIMER_ES if lang == "es" else DEMO_DISCLAIMER_EN
    f_disc = _get_font("bold", 22)
    db = draw.textbbox((0, 0), disc, font=f_disc)
    dw = db[2] - db[0] + 44
    draw.rounded_rectangle(
        [((W - dw) / 2.0, 1726), ((W + dw) / 2.0, 1772)],
        radius=16,
        fill=(15, 23, 42, 225),
        outline=(100, 116, 139, 175),
        width=2,
    )
    _draw_text_centered(draw, W / 2.0, 1736, disc, f_disc, (203, 213, 225))

    return img


# ---------------------------------------------------------------------------
# Technical Verification Gate (Standalone Challenge Episodes)
# ---------------------------------------------------------------------------
def verify_challenge_video(
    mp4_path: Path,
    *,
    expected_narration: str,
    captions_joined: str,
    frames_dir: Path | None = None,
    lang: str = "es",
    min_dur_s: float = 40.0,
    max_dur_s: float = 55.0,
) -> dict[str, Any]:
    """Run strict technical checks on a rendered standalone challenge MP4."""
    issues: list[str] = []
    if not mp4_path.is_file():
        return {"passed": False, "file": str(mp4_path), "issues": ["mp4_missing"]}

    # 1. Probe resolution, fps, duration
    probe_raw = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,width,height",
            "-of", "json", str(mp4_path),
        ],
        text=True,
    )
    pdata = json.loads(probe_raw)
    dur_s = float((pdata.get("format") or {}).get("duration") or 0.0)
    vstream = next((s for s in (pdata.get("streams") or []) if s.get("codec_type") == "video"), {})
    w = int(vstream.get("width") or 0)
    h = int(vstream.get("height") or 0)
    if (w, h) != (W, H):
        issues.append(f"bad_resolution:{w}x{h}")
    if dur_s < min_dur_s or dur_s > max_dur_s:
        issues.append(f"duration_out_of_range:{dur_s:.2f}s(expected={min_dur_s}-{max_dur_s}s)")

    # 2. Black-flash detector (ffmpeg blackdetect)
    bd = subprocess.run(
        [
            "ffmpeg", "-i", str(mp4_path),
            "-vf", "blackdetect=d=0.08:pix_th=0.10",
            "-an", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    black_flashes = len(re.findall(r"black_start:", bd.stderr))
    if black_flashes > 0:
        issues.append(f"black_flashes:{black_flashes}")

    # 3. Dead-air silence detector (> 0.8s at -40 dB)
    sd = subprocess.run(
        [
            "ffmpeg", "-i", str(mp4_path),
            "-af", "silencedetect=noise=-40dB:d=0.8",
            "-vn", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    silences = [float(m) for m in re.findall(r"silence_duration:\s*([0-9.]+)", sd.stderr)]
    if silences:
        issues.append(f"dead_air_silences:{silences}")

    # 4. Exact caption-narration match (normalized tokens)
    norm_re = re.compile(r"[^\w\d]+", re.UNICODE)
    exp_tokens = [t for t in norm_re.split(expected_narration.lower()) if t]
    cap_tokens = [t for t in norm_re.split(captions_joined.lower()) if t]
    overlap = len(set(exp_tokens) & set(cap_tokens)) / max(1, len(set(exp_tokens)))
    if overlap < 0.92:
        issues.append(f"caption_narration_mismatch:{overlap:.2f}")

    # 5. Extract start/mid/end verification frames
    saved_frames: list[str] = []
    if frames_dir is not None:
        frames_dir.mkdir(parents=True, exist_ok=True)
        stamps = [
            ("start", 0.5),
            ("entry", round(dur_s * 0.22, 2)),
            ("stop", round(dur_s * 0.42, 2)),
            ("rules", round(dur_s * 0.74, 2)),
            ("end", max(1.0, round(dur_s - 2.0, 2))),
        ]
        for label, ts in stamps:
            out_png = frames_dir / f"{mp4_path.stem}_{label}.png"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4_path),
                    "-frames:v", "1", str(out_png),
                ],
                capture_output=True,
                check=True,
                timeout=30,
            )
            saved_frames.append(str(out_png))

    return {
        "passed": len(issues) == 0,
        "file": str(mp4_path),
        "lang": lang,
        "width": w,
        "height": h,
        "duration_s": round(dur_s, 2),
        "black_flashes": black_flashes,
        "dead_air_silences": silences,
        "caption_match_ratio": round(overlap, 4),
        "verification_frames": saved_frames,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# Standalone Challenge Video Renderer (Zero Zuri Footage, Zero Higgsfield)
# ---------------------------------------------------------------------------
def _resolve_optional_reaction_pip(spec: dict[str, Any]) -> Path | None:
    """Resolve optional muted non-speaking reaction loop in top-right corner."""
    if spec.get("disable_reaction_pip"):
        return None
    pip_opt = str(spec.get("reaction_pip_path") or "").strip()
    if pip_opt and Path(pip_opt).is_file():
        return Path(pip_opt)
    for rel in (
        "assets/avatars/reaction_loop_blazer_02_navy.mp4",
        "assets/avatars/reaction_loop_blazer_04_black.mp4",
    ):
        p = REPO_ROOT / rel
        if p.is_file():
            return p
    return None


# Square crops centered on the face of each reusable portrait reaction loop.
_REACTION_FACE_CROPS = {
    "reaction_loop_blazer_02_navy.mp4": (130 / 720, 85 / 1280, 520 / 720),
    "reaction_loop_blazer_04_black.mp4": (60 / 720, 35 / 1280, 620 / 720),
}


def _load_reaction_pip_frames(pip_src: Path) -> list[Image.Image]:
    """Decode every reaction frame, crop around the face, and return circular RGBA frames."""
    probe = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(pip_src),
        ],
        text=True,
        timeout=30,
    )
    stream = json.loads(probe)["streams"][0]
    sw, sh = int(stream["width"]), int(stream["height"])
    known = _REACTION_FACE_CROPS.get(Path(pip_src).name)
    side = min(sw, sh)
    if known:
        side = int(round(min(sw * known[2], sw, sh)))
        x = int(round(sw * known[0]))
        y = int(round(sh * known[1]))
    elif sh > sw:
        # Portraits normally place the face in the upper third.
        x = (sw - side) // 2
        y = 0
    else:
        x = (sw - side) // 2
        y = (sh - side) // 2
    x = max(0, min(sw - side, x))
    y = max(0, min(sh - side, y))
    raw = subprocess.check_output(
        [
            "ffmpeg", "-v", "error", "-i", str(pip_src), "-an",
            "-vf", f"fps={FPS},crop={side}:{side}:{x}:{y},scale={PIP_SIZE}:{PIP_SIZE}:flags=lanczos",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        timeout=120,
    )
    frame_bytes = PIP_SIZE * PIP_SIZE * 3
    mask = Image.new("L", (PIP_SIZE * 4, PIP_SIZE * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, PIP_SIZE * 4 - 1, PIP_SIZE * 4 - 1), fill=255)
    mask = mask.resize((PIP_SIZE, PIP_SIZE), Image.Resampling.LANCZOS)
    frames: list[Image.Image] = []
    for offset in range(0, len(raw) - frame_bytes + 1, frame_bytes):
        im = Image.frombytes("RGB", (PIP_SIZE, PIP_SIZE), raw[offset:offset + frame_bytes]).convert("RGBA")
        im.putalpha(mask)
        frames.append(im)
    if not frames:
        return []

    # If the source does not visibly move, omit the corner avatar entirely.
    import numpy as np

    yy, xx = np.ogrid[:PIP_SIZE, :PIP_SIZE]
    inside = (xx - PIP_SIZE / 2) ** 2 + (yy - PIP_SIZE / 2) ** 2 < (PIP_SIZE / 2 - 4) ** 2
    samples = [np.asarray(frames[i].convert("RGB"), dtype=np.float32)[inside] for i in range(0, len(frames), max(1, FPS // 2))]
    motion = max(
        (float(np.abs(samples[0] - sample).mean()) for sample in samples[1:]),
        default=0.0,
    )
    if motion < 2.0:
        return []
    return frames


def _reaction_pip_frame(frames: list[Image.Image], frame_index: int) -> Image.Image:
    """Play forward and backward so the loop does not jump between its last and first frames."""
    if len(frames) == 1:
        return frames[0]
    period = 2 * (len(frames) - 1)
    idx = frame_index % period
    if idx >= len(frames):
        idx = period - idx
    return frames[idx]


def render_standalone_challenge_episode(
    *,
    spec: dict[str, Any],
    scoreboard: dict[str, Any],
    work: Path,
    out_dir: Path,
    frames_dir: Path | None = None,
    lang: str = "es",
    candle_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a completely standalone 40-55s 1080x1920 challenge episode (ES or EN)."""
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    day_n = int(scoreboard["day_number"])
    trades = scoreboard.get("day_trades") or []
    sym = str(trades[0]["symbol"]).upper() if trades else "US30"

    entry_time_et = str(spec.get("entry_time_et") or "09:40").strip()
    exit_time_et = str(spec.get("exit_time_et") or "09:48").strip()

    if candle_data is None:
        candle_data = fetch_real_trade_candles(
            sym,
            str(scoreboard["episode_date"]),
            window_start_et=str(spec.get("chart_window_start_et") or "09:30"),
            window_end_et=str(spec.get("chart_window_end_et") or "10:00"),
        )

    nar = build_challenge_narration(
        scoreboard,
        lang=lang,
        entry_time_et=entry_time_et,
        exit_time_et=exit_time_et,
        candle_data=candle_data,
    )
    script = str(spec.get(f"narration_{lang}") or nar["script"]).strip()
    assert_no_private_data(script, context=f"challenge_script_{lang}")

    tts_mp3 = work / f"tts_day{day_n}_{lang}.mp3"
    pre_voice_raw = spec.get(f"voice_mp3_{lang}") or spec.get("voice_mp3")
    pre_voice = Path(pre_voice_raw) if pre_voice_raw else None
    pre_words = spec.get(f"voice_words_{lang}")
    tts = synthesize_challenge_voice(
        script,
        lang=lang,
        out_mp3=tts_mp3,
        voice_mp3=pre_voice,
        precomputed_words=pre_words,
    )
    raw_dur = float(tts["duration_s"])

    # Auto-adjust edge-tts rate slightly if outside 41..53 s target band
    if tts.get("voice_provider") == "edge_tts":
        if raw_dur > 53.5:
            tts = synthesize_challenge_voice(
                script, lang=lang, out_mp3=tts_mp3, rate="+18%" if lang == "es" else "+15%", prefer_higgsfield=False
            )
            raw_dur = float(tts["duration_s"])
        elif raw_dur < 40.5:
            tts = synthesize_challenge_voice(
                script, lang=lang, out_mp3=tts_mp3, rate="+0%", prefer_higgsfield=False
            )
            raw_dur = float(tts["duration_s"])

    total_dur_s = min(54.5, max(40.5, raw_dur + 0.45))
    total_frames = int(round(total_dur_s * FPS))
    beat_times = detect_challenge_beat_times(
        tts["words"], total_dur_s, lang=lang,
        entry_time_et=entry_time_et, exit_time_et=exit_time_et,
    )

    # Sound design: voice + sidechain-ducked music bed (~20 dB below voice) + beat SFX -> -14 LUFS
    bed_wav = _generate_broadcast_bed_wav(work / f"bed_day{day_n}_{lang}.wav", total_dur_s)
    sfx_wav = _generate_beat_sfx_wav(work / f"sfx_day{day_n}_{lang}.wav", total_dur_s, beat_times)
    mixed_aac = work / f"audio_day{day_n}_{lang}.m4a"

    def _mix_audio() -> None:
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", str(tts_mp3),
                "-i", str(bed_wav),
                "-i", str(sfx_wav),
                "-filter_complex",
                (
                    "[0:a]aresample=48000,aformat=channel_layouts=stereo,"
                    "loudnorm=I=-15:TP=-1.5:LRA=9,asplit=2[v_main][v_sc];"
                    "[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=-18dB[b_lvl];"
                    "[b_lvl][v_sc]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=260:makeup=1[b_duck];"
                    "[2:a]aresample=48000,aformat=channel_layouts=stereo,volume=-4dB[s_lvl];"
                    "[v_main][b_duck][s_lvl]amix=inputs=3:duration=first:dropout_transition=1.5:normalize=0,"
                    "loudnorm=I=-14:TP=-1.5:LRA=9,alimiter=limit=0.95,apad[out]"
                ),
                "-map", "[out]",
                "-t", f"{total_dur_s:.3f}",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                str(mixed_aac),
            ],
            capture_output=True,
            check=True,
            timeout=120,
        )


    _mix_audio()

    # Final visuals and sound effects use Whisper timestamps from the mixed soundtrack.
    alignment_source = "voice"
    final_mix_words: list[dict[str, Any]] = []
    alternate_mix_words: list[dict[str, Any]] = []
    try:
        final_mix_words = _transcribe_audio_words_whisper(mixed_aac, lang=lang)
    except Exception as exc:
        _LOG.warning("Final-mix Whisper alignment unavailable (%s); keeping voice alignment", exc)
    if final_mix_words:
        try:
            alternate_mix_words = _transcribe_audio_words_whisper(
                mixed_aac, lang=lang, condition_on_previous_text=False
            )
        except Exception as exc:
            _LOG.warning("Alternate final-mix Whisper pass unavailable (%s)", exc)

        def aligned_pass(transcript: list[dict[str, Any]]) -> list[dict[str, Any]]:
            aligned = align_normalized_words(script, transcript, dur_s=total_dur_s, lang=lang)
            return _correct_caption_starts_in_pauses(aligned, tts_mp3)

        final_words = aligned_pass(final_mix_words)
        passes = [final_words]
        if alternate_mix_words:
            passes.append(aligned_pass(alternate_mix_words))
        voice_words = tts.get("words") or []
        if len(voice_words) == len(final_words) and all(
            str(v.get("text")) == str(f.get("text")) for v, f in zip(voice_words, final_words)
        ):
            passes.append(_correct_caption_starts_in_pauses(voice_words, tts_mp3))

        # Whisper can skip or compress timestamps over music and effects.
        # Use the median word timing across the two final-mix passes and the clean narration.
        if len(passes) == 3:
            import statistics
            final_words = []
            previous = 0.0
            for group in zip(*passes):
                st = max(previous, float(statistics.median(float(w["start"]) for w in group)))
                en = max(st, float(statistics.median(float(w["end"]) for w in group)))
                final_words.append({"text": group[0]["text"], "start": round(st, 3), "end": round(en, 3)})
                previous = st
            alignment_source = "final_mix_whisper_consensus"
        else:
            alignment_source = "final_mix_whisper"

        if alternate_mix_words and (
            _challenge_transcript_coverage(script, alternate_mix_words, lang)
            > _challenge_transcript_coverage(script, final_mix_words, lang)
        ):
            final_mix_words = alternate_mix_words

        final_beats = detect_challenge_beat_times(
            final_words, total_dur_s, lang=lang,
            entry_time_et=entry_time_et, exit_time_et=exit_time_et,
        )
        tts["words"] = final_words
        tts["cues"] = group_word_boundaries_to_cues(final_words)
        tts["captions_joined"] = " ".join(c["text"] for c in tts["cues"])
        if final_beats != beat_times:
            beat_times = final_beats
            sfx_wav = _generate_beat_sfx_wav(work / f"sfx_day{day_n}_{lang}.wav", total_dur_s, beat_times)
            _mix_audio()

    pip_src = _resolve_optional_reaction_pip(spec)
    pip_frames = _load_reaction_pip_frames(pip_src) if pip_src is not None else []
    has_pip = bool(pip_frames)

    # Render animated frames directly into ffmpeg rawvideo pipe
    raw_video = work / f"video_day{day_n}_{lang}.mp4"
    base_bg = _make_background_base(is_loss=float(scoreboard["day_pnl_usd"]) < 0)

    enc_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}",
        "-r", str(FPS),
        "-i", "pipe:0",
        "-i", str(mixed_aac),
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-shortest",
        "-movflags", "+faststart",
        str(raw_video),
    ]
    proc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f_idx in range(total_frames):
            t_s = f_idx / float(FPS)
            frame_img = _render_challenge_frame(
                base_bg=base_bg,
                t_s=t_s,
                total_dur_s=total_dur_s,
                scoreboard=scoreboard,
                candle_data=candle_data,
                cues=tts["cues"],
                lang=lang,
                entry_time_et=entry_time_et,
                exit_time_et=exit_time_et,
                post_stop_continued=bool(nar["post_stop_continued"]),
                has_pip_corner=has_pip,
                beat_times=beat_times,
            )
            if pip_frames:
                pip = _reaction_pip_frame(pip_frames, f_idx)
                frame_img.paste(pip, (PIP_X, PIP_Y), pip)
                ImageDraw.Draw(frame_img).ellipse(
                    [(PIP_X - 2, PIP_Y - 2), (PIP_X + PIP_SIZE + 1, PIP_Y + PIP_SIZE + 1)],
                    outline=(245, 158, 11),
                    width=3,
                )
            proc.stdin.write(frame_img.convert("RGB").tobytes() if frame_img.mode != "RGB" else frame_img.tobytes())
        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        rc = proc.wait(timeout=300)
        if rc != 0:
            raise RuntimeError(f"ffmpeg rawvideo encode failed (rc={rc}): {stderr_out[-600:]}")
    finally:
        if proc.poll() is None:
            proc.kill()

    out_name = f"challenge_day{day_n:02d}_{scoreboard['episode_date']}_{lang}.mp4"
    final_mp4 = out_dir / out_name

    raw_video.replace(final_mp4)

    verification = verify_challenge_video(
        final_mp4,
        expected_narration=script,
        captions_joined=tts["captions_joined"],
        frames_dir=frames_dir,
        lang=lang,
    )

    return {
        "mp4": str(final_mp4),
        "lang": lang,
        "narration_script": script,
        "tts_voice": tts["voice"],
        "voice_provider": tts.get("voice_provider", "edge_tts"),
        "voice_id": tts.get("voice_id", tts["voice"]),
        "beat_times": beat_times,
        "alignment_source": alignment_source,
        "final_mix_words": final_mix_words,
        "tts_text": tts.get("tts_text", script),
        "captions": tts["cues"],
        "reaction_pip_animated": has_pip,
        "candle_source": candle_data.get("source"),
        "candle_ticker": candle_data.get("ticker"),
        "candle_count": len(candle_data.get("candles") or []),
        "verification": verification,
    }


def render_challenge_episode(
    *,
    spec: dict[str, Any],
    scoreboard: dict[str, Any],
    work: Path,
    out_dir: Path,
    frames_dir: Path | None = None,
    lang: str = "es",
    **_: Any,
) -> dict[str, Any]:
    """Entry point called by multiclip_engine; always renders the standalone challenge format."""
    return render_standalone_challenge_episode(
        spec=spec,
        scoreboard=scoreboard,
        work=work,
        out_dir=out_dir,
        frames_dir=frames_dir,
        lang=lang,
    )


# ---------------------------------------------------------------------------
# Publishing Metadata (ES YouTube + EN TikTok)
# ---------------------------------------------------------------------------
def _resolve_cta_url(lang: str = "es") -> str:
    return EMPIEZA_URL_ES if lang == "es" else START_URL_EN


def build_challenge_youtube_metadata_es(
    clip_spec: dict[str, Any],
    scoreboard: dict[str, Any],
    *,
    publish_date: dt.date | None = None,
) -> dict[str, Any]:
    """Build distinct ES YouTube metadata for the standalone Reto demo $500 series."""
    day_n = int(scoreboard["day_number"])
    ep_date = str(scoreboard["episode_date"])
    day_usd = float(scoreboard["day_pnl_usd"])
    day_pct = float(scoreboard["day_pnl_pct"])
    run_pct = float(scoreboard["running_pnl_pct"])
    bal = float(scoreboard["balance_usd"])
    prev_bal = float(scoreboard.get("previous_balance_usd", scoreboard["start_balance_usd"]))
    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))

    clip_key = f"challenge_day{day_n:02d}_{ep_date}"

    raw_title = str(clip_spec.get("title_es") or "").strip()
    if raw_title and raw_title.lower().startswith("reto demo $500"):
        title = raw_title
    else:
        hook_part = re.sub(r"^d[íi]a\s+\d+\s*[:·-]\s*", "", str(scoreboard["cold_open_es"]), flags=re.IGNORECASE).strip()
        title = f"Reto demo $500 · Día {day_n}: {hook_part}"
    title = title[:100].strip()

    cta_url = _resolve_cta_url("es")
    lines = [
        f"Reto demo $500 · Día {day_n} ({scoreboard['date_label_es']})",
        f"Resultado real del día: {_fmt_signed_usd(day_usd)} ({_fmt_signed_pct(day_pct)}) | Saldo demo: ${prev_bal:.2f} -> ${bal:.2f} ({_fmt_signed_pct(run_pct)} desde $500).",
        f"Operaciones: {taken}/{max_t} | Estado: {scoreboard['rule_status_es']}",
        "",
        "Reglas del reto (apertura 9:30 NY en US30 y NAS100):",
        "- 1% de riesgo máximo por operación",
        "- Meta diaria de +1%",
        "- Máximo 2 operaciones al día",
        "- Límite diario de pérdida de 2%",
        "",
        scoreboard["loop_teaser_es"],
        "",
        f"Empieza en 3 pasos (enlace en el perfil):\n{cta_url}",
        "",
        AFFILIATE_DISCLOSURE_ES,
        DEMO_DISCLAIMER_ES,
        "#Shorts #Mercado930 #RetoDemo500 #US30 #NAS100 #AperturaNY #GestionDeRiesgo",
    ]
    description = "\n".join(lines).strip()

    assert_no_private_data(title + "\n" + description, context="challenge_youtube_metadata_es")
    if description.count("Solo educativo.") != 1:
        raise ValueError("ES challenge description must contain exactly one 'Solo educativo.'")
    if re.search(r"\ben\s+bio\b", description, re.IGNORECASE):
        raise ValueError("Use 'en el perfil', never 'en bio'")
    if me._PROFIT_PROMISE_RE.search(title) or me._PROFIT_PROMISE_RE.search(description):
        raise ValueError("Profit promise detected in ES challenge metadata")

    return {
        "clip_key": clip_key,
        "title": title,
        "description": description,
        "playlist_title": CHALLENGE_PLAYLIST_TITLE,
        "tags": [
            "Mercado 930",
            "Reto demo 500",
            "Vector Games",
            "US30",
            "NAS100",
            "gestión de riesgo",
            "apertura NY",
            "Shorts",
        ],
        "category_id": "27",
        "cta_id": "challenge_empieza",
    }


def build_challenge_tiktok_metadata_en(
    clip_spec: dict[str, Any],
    scoreboard: dict[str, Any],
) -> dict[str, Any]:
    """Build compliant English TikTok metadata for the standalone Demo Challenge EN variant."""
    day_n = int(scoreboard["day_number"])
    day_usd = float(scoreboard["day_pnl_usd"])
    day_pct = float(scoreboard["day_pnl_pct"])
    run_pct = float(scoreboard["running_pnl_pct"])
    bal = float(scoreboard["balance_usd"])
    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))

    raw_title = str(clip_spec.get("title_en") or "").strip()
    if raw_title:
        title_en = raw_title
    else:
        hook_part = re.sub(r"^day\s+\d+\s*[:·-]\s*", "", str(scoreboard["cold_open_en"]), flags=re.IGNORECASE).strip()
        title_en = f"$500 Demo Challenge · Day {day_n}: {hook_part}"
    title_en = title_en[:100].strip()
    cta_url = _resolve_cta_url("en")

    caption = (
        f"{title_en}\n"
        f"Real demo scoreboard ({scoreboard['date_label_en']}): {_fmt_signed_usd(day_usd)} ({_fmt_signed_pct(day_pct)}) | "
        f"Trades: {taken}/{max_t} | Balance: ${bal:.2f} ({_fmt_signed_pct(run_pct)})\n"
        f"Rule: {scoreboard['rule_status_en']}\n"
        f"Start in 3 steps (link in profile): {cta_url}\n"
        f"{AFFILIATE_DISCLOSURE_EN}\n"
        f"{DEMO_DISCLAIMER_EN}\n"
        "#daytrading #US30 #NAS100 #NYOpen #riskmanagement #tradingchallenge"
    )
    assert_no_private_data(caption, context="challenge_tiktok_metadata_en")
    sp_leaks = me._find_editorial_residual_spanish(caption)
    if sp_leaks:
        raise ValueError(f"Spanish leak in EN challenge metadata: {sp_leaks}")
    if me._PROFIT_PROMISE_RE.search(caption):
        raise ValueError("Profit promise detected in EN challenge metadata")
    return {
        "lang": "en",
        "channel": "tiktok_en",
        "title": title_en,
        "caption": caption,
        "cta_url": cta_url,
    }


# ---------------------------------------------------------------------------
# Dedicated YouTube Playlist Helpers (Separate from Método Zuri playlists)
# ---------------------------------------------------------------------------
def add_video_to_challenge_playlist(
    token: str,
    *,
    video_id: str,
    state_path: Path = DEFAULT_CHALLENGE_PLAYLIST_STATE_PATH,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Idempotently ensure the dedicated Challenge playlist exists and add video_id to it.

    Called ONLY when a challenge episode is actually published (never mixed into
    the Método Zuri training playlists).
    """
    from automation.training_library import (
        ensure_playlist,
        insert_playlist_item,
        list_my_playlists,
        list_playlist_video_ids,
    )

    state: dict[str, Any] = {}
    if state_path.is_file():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    existing_playlists = list_my_playlists(token, opener=opener)
    pid, created = ensure_playlist(
        token,
        title=CHALLENGE_PLAYLIST_TITLE,
        description=CHALLENGE_PLAYLIST_DESCRIPTION,
        known_playlist_id=str(state.get("playlist_id") or "") or None,
        existing_playlists=existing_playlists,
        opener=opener,
    )
    existing_vids = set(list_playlist_video_ids(token, pid, opener=opener))
    added = False
    if video_id not in existing_vids:
        insert_playlist_item(token, pid, video_id, opener=opener)
        added = True

    state.update({
        "playlist_title": CHALLENGE_PLAYLIST_TITLE,
        "playlist_id": pid,
        "playlist_url": f"https://www.youtube.com/playlist?list={pid}",
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    })
    vids_tracked = list(state.get("video_ids") or [])
    if video_id not in vids_tracked:
        vids_tracked.append(video_id)
    state["video_ids"] = vids_tracked
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "playlist_id": pid,
        "playlist_title": CHALLENGE_PLAYLIST_TITLE,
        "created_playlist": created,
        "added_video": added,
        "video_id": video_id,
    }


def sync_challenge_playlist(
    token: str,
    *,
    video_ids: list[str],
    dry_run: bool = False,
    state_path: Path = DEFAULT_CHALLENGE_PLAYLIST_STATE_PATH,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """sync_playlists-style action for the dedicated Reto demo $500 playlist."""
    if dry_run:
        return {
            "dry_run": True,
            "playlist_title": CHALLENGE_PLAYLIST_TITLE,
            "video_ids": list(video_ids),
        }
    results = []
    for vid in video_ids:
        results.append(
            add_video_to_challenge_playlist(token, video_id=vid, state_path=state_path, opener=opener)
        )
    return {
        "dry_run": False,
        "playlist_title": CHALLENGE_PLAYLIST_TITLE,
        "synced": results,
    }


# ---------------------------------------------------------------------------
# Static Card Helpers (kept for unit tests & preview thumbnails)
# ---------------------------------------------------------------------------
def render_scoreboard_card_png(
    scoreboard: dict[str, Any],
    *,
    lang: str = "es",
    template: dict[str, Any] | None = None,
    out_png: Path,
) -> Path:
    """Render a standalone scoreboard card PNG."""
    img = Image.new("RGBA", (W, 200), (10, 17, 30, 255))
    draw = ImageDraw.Draw(img, "RGBA")
    day_n = int(scoreboard["day_number"])
    bal = float(scoreboard["balance_usd"])
    day_usd = float(scoreboard["day_pnl_usd"])
    day_pct = float(scoreboard["day_pnl_pct"])
    run_pct = float(scoreboard["running_pnl_pct"])
    f_b = _get_font("bold", 30)
    f_s = _get_font("mono", 22)
    hdr = f"RETO DEMO $500 · DÍA {day_n}" if lang == "es" else f"$500 DEMO CHALLENGE · DAY {day_n}"
    draw.text((36, 24), hdr, font=f_b, fill=(253, 224, 71))
    line = (
        f"SALDO ${bal:.2f} | HOY {_fmt_signed_usd(day_usd)} ({_fmt_signed_pct(day_pct)}) | TOTAL {_fmt_signed_pct(run_pct)}"
        if lang == "es"
        else f"BAL ${bal:.2f} | TODAY {_fmt_signed_usd(day_usd)} ({_fmt_signed_pct(day_pct)}) | TOTAL {_fmt_signed_pct(run_pct)}"
    )
    draw.text((36, 86), line, font=f_s, fill=(241, 245, 249))
    disc = DEMO_DISCLAIMER_ES if lang == "es" else DEMO_DISCLAIMER_EN
    draw.text((36, 142), disc, font=f_s, fill=(148, 163, 184))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    return out_png


def main(argv: list[str] | None = None) -> int:
    """Daily standalone challenge CLI. See automation/CHALLENGE_DAILY_RUNBOOK.md."""
    from challenge_daily import main as daily_main
    return daily_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
