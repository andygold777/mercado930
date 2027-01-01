#!/usr/bin/env python3
"""VG Sniper Demo Challenge Daily Shorts Series (Mercado 930 ES + Andrew Trades Daily EN).

Follows Andres Higuera's real, public, honest VG Sniper DEMO trading account
(Crucial Markets / TradeLocker, started with $500 on Dec 26, 2026, trading NAS100
and US30 at the 9:30 NY Open with Coach Zuri's rules: 1% risk per trade, +1% daily
target, max 2 trades/day, 2% daily loss limit).

Read-only scoreboard sources:
  node /opt/vg-sniper/stats.mjs --footage: trade details.
  127.0.0.1:8788/health on trade4me-vps: real broker balance. Only balance,
    equity, openPositions and weeklyPnl are read. Previous-day balances come
    from the broker balanceAfter recorded in the trade journal.

Guardrails:
  - Strictly read-only against Trade4Me; NEVER touches trade4me-copier.service.
  - Strictly blocks account numbers, emails, webhook URLs/secrets, and Telegram
    signal channel links from ever entering parsed state, overlays, or copy.
  - Always discloses "Cuenta DEMO. Solo educativo." (ES) / "DEMO account.
    Educational only." (EN) on screen and in descriptions.
  - Zero generic B-roll, zero new Higgsfield generations (reuses cached reaction
    loops reaction_loop_blazer_02_navy.mp4 / _04_black.mp4), zero profit promises.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audio_fx as afx  # noqa: E402
import multiclip_engine as me  # noqa: E402
import zuri_live_clipper as zlc  # noqa: E402

W = me.W
H = me.H
FPS = me.FPS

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

# Fixed US equity/index market holidays relevant to trading-day counting
US_MARKET_HOLIDAYS: set[tuple[int, int]] = {
    (1, 1),    # New Year's Day
    (7, 4),    # Independence Day
    (12, 25),  # Christmas Day
}

# Challenge vertical layout geometry (1080 x 1920):
# Reserves a dedicated 138px scoreboard band between top & bottom charts so
# the animated scoreboard NEVER overlaps charts, captions, or Andres's PiP.
CHAL_HEADER_H = 200
CHAL_TOP_PANEL_Y = 200
CHAL_TOP_PANEL_H = 458
CHAL_SCOREBOARD_Y = 658
CHAL_SCOREBOARD_H = 138
CHAL_BOTTOM_PANEL_Y = 796
CHAL_BOTTOM_PANEL_H = 440
CHAL_STAGE_Y = zlc.REACT_STAGE_Y  # 1236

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


def build_challenge_scoreboard(
    stats: dict[str, Any],
    *,
    episode_date: dt.date | None = None,
    start_date: dt.date = CHALLENGE_START_DATE,
    start_balance_usd: float = CHALLENGE_START_BALANCE_USD,
) -> dict[str, Any]:
    """Build exact, honest daily episode scoreboard directly from parsed --footage stats."""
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
            # Historical episode: the current health balance includes later trades.
            balance_usd = round(
                through_hist[-1]["balanceAfter"] if through_hist else start_balance_usd, 2
            )
        else:
            balance_usd = round(broker["health"]["balance"], 2)
        day_pnl_usd = round(balance_usd - prior_balance_usd, 2)
        running_pnl_usd = round(balance_usd - start_balance_usd, 2)
    else:
        running_pnl_usd = round(sum(float(t["usd"]) for t in trades_through_day), 2)
        balance_usd = round(start_balance_usd + running_pnl_usd, 2)

    day_pnl_pct = round((day_pnl_usd / prior_balance_usd) * 100.0, 2) if prior_balance_usd > 0 else 0.0
    running_pnl_pct = round((running_pnl_usd / start_balance_usd) * 100.0, 2) if start_balance_usd > 0 else 0.0

    trades_taken = len(day_trades)
    symbols = []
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
        rule_status_es = "RIESGO 1% RESPETADO"
        rule_status_en = "1% RISK RESPECTED"

    sym_str = "/".join(symbols) if symbols else "US30/NAS100"
    if outcome_kind == "target_hit":
        cold_open_es = f"Día {day_num}: {_fmt_signed_pct(day_pnl_pct)} en {sym_str}. Meta del 1% y a cerrar pantalla."
        cold_open_en = f"Day {day_num}: {_fmt_signed_pct(day_pnl_pct)} on {sym_str}. Hit the 1% target and walked away."
    elif outcome_kind == "loss_limit_hit":
        cold_open_es = f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. El límite del 2% cerró la sesión."
        cold_open_en = f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. The 2% daily limit ended the session."
    elif outcome_kind == "stop_respected":
        cold_open_es = f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. La regla del 1% protegió la cuenta."
        cold_open_en = f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. The 1% risk rule protected the account."
    elif outcome_kind == "be_protected":
        cold_open_es = f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. Punto de equilibrio y capital intacto."
        cold_open_en = f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. Breakeven protected capital."
    elif outcome_kind == "green_day":
        cold_open_es = f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. Disciplina en la apertura 9:30."
        cold_open_en = f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. Discipline at the 9:30 NY open."
    else:
        cold_open_es = f"Día {day_num}: 0 operaciones. Sin confirmación real, no se entra."
        cold_open_en = f"Day {day_num}: 0 trades taken. No clean confirmation, no entry."

    loop_teaser_es = f"¿Qué pasa en el Día {day_num + 1}? Síguelo mañana a las 9:30."
    loop_teaser_en = f"What happens on Day {day_num + 1}? Follow tomorrow at 9:30 NY."

    date_es = f"{episode_date.day} {_ES_MONTHS[episode_date.month]}"
    date_en = f"{_EN_MONTHS[episode_date.month]} {episode_date.day}"

    scoreboard = {
        "day_number": day_num,
        "episode_date": ep_iso,
        "date_label_es": date_es,
        "date_label_en": date_en,
        "start_date": start_date.isoformat(),
        "start_balance_usd": round(start_balance_usd, 2),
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
        "loop_teaser_es": loop_teaser_es,
        "loop_teaser_en": loop_teaser_en,
        "day_trades": day_trades,
    }
    if broker is not None:
        scoreboard["balance_source"] = "broker"
        scoreboard["previous_balance_usd"] = prior_balance_usd
        if not later_hist:
            scoreboard["broker_equity_usd"] = broker["health"]["equity"]
            scoreboard["broker_open_positions"] = broker["health"]["openPositions"]
            scoreboard["broker_weekly_pnl_usd"] = broker["health"]["weeklyPnl"]
        if outcome_kind == "stop_respected" and day_pnl_pct < -RISK_PER_TRADE_PCT:
            # Broker costs pushed the realized daily loss slightly beyond 1%.
            scoreboard["rule_status_es"] = "DENTRO DEL LÍMITE DIARIO DE 2%"
            scoreboard["rule_status_en"] = "WITHIN 2% DAILY LOSS LIMIT"
            scoreboard["cold_open_es"] = (
                f"Día {day_num}: {_fmt_signed_usd(day_pnl_usd)} en {sym_str}. "
                "Dentro del límite diario de 2%."
            )
            scoreboard["cold_open_en"] = (
                f"Day {day_num}: {_fmt_signed_usd(day_pnl_usd)} on {sym_str}. "
                "Within the 2% daily loss limit."
            )
    assert_no_private_data(json.dumps(scoreboard), context="challenge_scoreboard")
    return scoreboard


def refresh_challenge_scoreboard_from_broker(
    scoreboard: dict,
    *,
    ssh_host: str = DEFAULT_SSH_HOST,
) -> dict:
    # Rebuild the scoreboard from current read-only broker data before rendering.
    stats = fetch_vg_sniper_stats(ssh_host=ssh_host)
    return build_challenge_scoreboard(
        stats,
        episode_date=dt.date.fromisoformat(str(scoreboard["episode_date"])),
        start_date=dt.date.fromisoformat(str(scoreboard.get("start_date") or CHALLENGE_START_DATE.isoformat())),
        start_balance_usd=float(scoreboard.get("start_balance_usd", CHALLENGE_START_BALANCE_USD)),
    )


def render_scoreboard_card_png(
    scoreboard: dict[str, Any],
    *,
    lang: str = "es",
    template: dict[str, Any],
    out_png: Path,
) -> Path:
    """Render the 1080x138 RGBA animated scoreboard card with real demo numbers."""
    im = Image.new("RGBA", (W, CHAL_SCOREBOARD_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    outcome = str(scoreboard.get("outcome_kind") or "stop_respected")
    if outcome in {"target_hit", "green_day"}:
        status_rgb = (52, 211, 153)   # emerald
        day_val_rgb = (74, 222, 128)
    elif outcome in {"loss_limit_hit", "stop_respected"}:
        status_rgb = (248, 113, 113)  # coral red (honest loss display)
        day_val_rgb = (252, 165, 165)
    else:
        status_rgb = (56, 189, 248)   # cyan
        day_val_rgb = (186, 230, 253)

    # Dark obsidian glassmorphic card background
    draw.rectangle([0, 0, W, CHAL_SCOREBOARD_H], fill=(9, 13, 22, 248))
    draw.rectangle([0, 0, W, 3], fill=(*template["accent_rgb"], 235))
    draw.rectangle([0, CHAL_SCOREBOARD_H - 3, W, CHAL_SCOREBOARD_H], fill=(*status_rgb, 235))

    # Top bar: title left + status pill right
    f_hdr = zlc._load_font(20, bold=True)
    day_n = int(scoreboard["day_number"])
    if lang == "en":
        hdr_txt = f"VG SNIPER DEMO SCOREBOARD · DAY {day_n} ({scoreboard['date_label_en']})"
        status_txt = str(scoreboard["rule_status_en"])
    else:
        hdr_txt = f"MARCADOR VG SNIPER DEMO · DÍA {day_n} ({scoreboard['date_label_es']})"
        status_txt = str(scoreboard["rule_status_es"])

    draw.text((24, 12), hdr_txt, font=f_hdr, fill=(226, 232, 240, 245))

    f_pill = zlc._load_font(19, bold=True)
    sbb = draw.textbbox((0, 0), status_txt, font=f_pill)
    spw = (sbb[2] - sbb[0]) + 28
    spx = W - spw - 22
    draw.rounded_rectangle(
        [spx, 8, spx + spw, 38],
        radius=12,
        fill=(status_rgb[0] // 5, status_rgb[1] // 5, status_rgb[2] // 5, 242),
        outline=(*status_rgb, 240),
        width=2,
    )
    draw.text((spx + 14, 13), status_txt, font=f_pill, fill=(248, 250, 252, 255))

    # Bottom row: 5 metric tiles
    bal = float(scoreboard["balance_usd"])
    day_usd = float(scoreboard["day_pnl_usd"])
    day_pct = float(scoreboard["day_pnl_pct"])
    run_pct = float(scoreboard["running_pnl_pct"])
    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))

    run_rgb = (74, 222, 128) if run_pct > 0 else ((252, 165, 165) if run_pct < 0 else (226, 232, 240))

    if lang == "en":
        tiles = [
            ("BALANCE", f"${bal:.2f}", (248, 250, 252)),
            ("TODAY P/L", f"{_fmt_signed_pct(day_pct)}", day_val_rgb),
            ("TODAY $", f"{_fmt_signed_usd(day_usd)}", day_val_rgb),
            ("TRADES", f"{taken}/{max_t}", (250, 204, 21)),
            ("RUNNING", f"{_fmt_signed_pct(run_pct)}", run_rgb),
        ]
    else:
        tiles = [
            ("SALDO", f"${bal:.2f}", (248, 250, 252)),
            ("HOY %", f"{_fmt_signed_pct(day_pct)}", day_val_rgb),
            ("HOY $", f"{_fmt_signed_usd(day_usd)}", day_val_rgb),
            ("OPERAC.", f"{taken}/{max_t}", (250, 204, 21)),
            ("TOTAL", f"{_fmt_signed_pct(run_pct)}", run_rgb),
        ]

    f_lbl = zlc._load_font(16, bold=True)
    f_val = zlc._load_font(30, bold=True)
    margin_x = 20
    gap_x = 12
    tile_w = (W - 2 * margin_x - (len(tiles) - 1) * gap_x) // len(tiles)
    ty0, ty1 = 46, 128

    for idx, (lbl, val, val_rgb) in enumerate(tiles):
        tx0 = margin_x + idx * (tile_w + gap_x)
        tx1 = tx0 + tile_w
        draw.rounded_rectangle(
            [tx0, ty0, tx1, ty1],
            radius=12,
            fill=(17, 24, 39, 235),
            outline=(51, 65, 85, 220),
            width=2,
        )
        lbb = draw.textbbox((0, 0), lbl, font=f_lbl)
        lx = tx0 + (tile_w - (lbb[2] - lbb[0])) // 2
        draw.text((lx, ty0 + 8), lbl, font=f_lbl, fill=(148, 163, 184, 240))

        vbb = draw.textbbox((0, 0), val, font=f_val)
        vx = tx0 + (tile_w - (vbb[2] - vbb[0])) // 2
        draw.text((vx, ty0 + 34), val, font=f_val, fill=(*val_rgb, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def render_challenge_frame_overlay(
    *,
    headline: str,
    scoreboard: dict[str, Any],
    top_label: str,
    bottom_label: str,
    lang: str = "es",
    template: dict[str, Any],
    out_png: Path,
) -> Path:
    """Render 1080x1920 RGBA studio frame for challenge episodes with safe-zone DEMO disclosure."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    # Header
    draw.rectangle([0, 0, W, CHAL_HEADER_H], fill=template["header_bg"])
    draw.rectangle([0, CHAL_HEADER_H - 4, W, CHAL_HEADER_H], fill=(*template["accent_rgb"], 240))

    day_n = int(scoreboard["day_number"])
    pill_text = (
        f"$500 DEMO CHALLENGE · DAY {day_n} · ZURI"
        if lang == "en"
        else f"RETO DEMO $500 · DÍA {day_n} · ZURI"
    )
    pill_font = zlc._load_font(22, bold=True)
    pbb = draw.textbbox((0, 0), pill_text, font=pill_font)
    pw = (pbb[2] - pbb[0]) + 56
    ph = 36
    px0 = (W - pw) // 2
    py0 = 16
    draw.rounded_rectangle(
        [px0, py0, px0 + pw, py0 + ph],
        radius=18,
        fill=template["pill_fill"],
        outline=template["pill_border"],
        width=2,
    )
    draw.ellipse([px0 + 16, py0 + 11, px0 + 30, py0 + 25], fill=(239, 68, 68, 255))
    draw.text((px0 + 38, py0 + 6), pill_text, font=pill_font, fill=template["pill_text"])

    head_font = zlc._load_font(38, bold=True)
    h_lines = zlc._wrap_headline(draw, headline, head_font, W - 96)
    if len(h_lines) > 1:
        head_font = zlc._load_font(34, bold=True)
        h_lines = zlc._wrap_headline(draw, headline, head_font, W - 96)[:2]
    y_head = 84 if len(h_lines) == 1 else 66
    for idx, line in enumerate(h_lines):
        bb = draw.textbbox((0, 0), line, font=head_font)
        lx = (W - (bb[2] - bb[0])) // 2
        ly = y_head + idx * 42
        col = template["headline_top"] if idx == 0 else template["headline_bot"]
        draw.text((lx + 2, ly + 2), line, font=head_font, fill=(0, 0, 0, 225))
        draw.text((lx, ly), line, font=head_font, fill=col)

    # Chart panel badges
    badge_font = zlc._load_font(20, bold=True)
    if top_label:
        tbb = draw.textbbox((0, 0), top_label, font=badge_font)
        tw = (tbb[2] - tbb[0]) + 28
        draw.rounded_rectangle(
            [20, CHAL_TOP_PANEL_Y + 10, 20 + tw, CHAL_TOP_PANEL_Y + 42],
            radius=10,
            fill=(7, 9, 14, 225),
            outline=(*template["accent_rgb"], 225),
            width=2,
        )
        draw.text((34, CHAL_TOP_PANEL_Y + 15), top_label, font=badge_font, fill=(241, 245, 249, 255))

    if bottom_label:
        bbb = draw.textbbox((0, 0), bottom_label, font=badge_font)
        bw = (bbb[2] - bbb[0]) + 28
        draw.rounded_rectangle(
            [20, CHAL_BOTTOM_PANEL_Y + 10, 20 + bw, CHAL_BOTTOM_PANEL_Y + 42],
            radius=10,
            fill=(7, 9, 14, 225),
            outline=(*template["secondary_rgb"], 225),
            width=2,
        )
        draw.text((34, CHAL_BOTTOM_PANEL_Y + 15), bottom_label, font=badge_font, fill=(241, 245, 249, 255))

    # Dark backdrop behind scoreboard band (visible during slide-in first 0.8s)
    draw.rectangle(
        [0, CHAL_SCOREBOARD_Y, W, CHAL_SCOREBOARD_Y + CHAL_SCOREBOARD_H],
        fill=(9, 13, 22, 248),
    )

    # Stage backdrop + PiP bezel (keeps exact zlc.REACT_PIP_* geometry for verification)
    draw.rectangle([0, CHAL_STAGE_Y, W, H], fill=(7, 9, 14, 244))
    draw.rectangle([0, CHAL_STAGE_Y, W, CHAL_STAGE_Y + 3], fill=(*template["accent_rgb"], 220))
    px, py, pw_pip, ph_pip = zlc.REACT_PIP_X, zlc.REACT_PIP_Y, zlc.REACT_PIP_W, zlc.REACT_PIP_H
    draw.rectangle([px, py, px + pw_pip, py + ph_pip], fill=(0, 0, 0, 0))
    draw.rounded_rectangle(
        [px - 3, py - 3, px + pw_pip + 3, py + ph_pip + 3],
        radius=16,
        outline=(*template["accent_rgb"], 240),
        width=4,
    )

    # Safe-zone persistent disclosure badge right below caption zone (y=1616..1652 < 1660)
    disc_txt = DEMO_DISCLAIMER_EN if lang == "en" else DEMO_DISCLAIMER_ES
    disc_font = zlc._load_font(20, bold=True)
    dbb = draw.textbbox((0, 0), disc_txt, font=disc_font)
    dw = (dbb[2] - dbb[0]) + 32
    dx = 374
    dy = 1618
    draw.rounded_rectangle(
        [dx, dy, dx + dw, dy + 34],
        radius=10,
        fill=(15, 23, 42, 235),
        outline=(*template["secondary_rgb"], 210),
        width=2,
    )
    draw.text((dx + 16, dy + 6), disc_txt, font=disc_font, fill=(241, 245, 249, 250))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png)
    return out_png


def _panel_chains_for_height(panel_key: str, panel_h: int) -> tuple[str, str]:
    rx, ry, rw, rh = zlc.LIVE_STREAM_PANELS[panel_key]
    base = (
        f"crop=iw*{rw:.4f}:ih*{rh:.4f}:iw*{rx:.4f}:ih*{ry:.4f},"
        f"scale={W}:{panel_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{panel_h}"
    )
    zw, zh = rw * 0.88, rh * 0.88
    zx = rx + (rw - zw) * 0.65
    zy = ry + (rh - zh) * 0.50
    zoom = (
        f"crop=iw*{zw:.4f}:ih*{zh:.4f}:iw*{zx:.4f}:ih*{zy:.4f},"
        f"scale={W}:{panel_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={W}:{panel_h}"
    )
    return base, zoom


def render_challenge_body_mp4(
    *,
    video_src: Path,
    dur_s: float,
    top_panel: str,
    bottom_panel: str,
    frame_png: Path,
    scoreboard_png: Path,
    hook_png: Path,
    teaser_png: Path,
    ass_path: Path,
    reaction_pip_video: Path,
    template: dict[str, Any],
    work: Path,
    out_mp4: Path,
    audio_end_fade_s: float = 0.28,
) -> Path:
    """Composite 9:16 challenge Short with cold open at 0s, animated scoreboard slide-in, live charts, moving PiP, captions, and loop teaser."""
    speech_dur = max(1.0, float(dur_s))
    total_dur = speech_dur  # loop ending: zero end-hold freeze

    sfx_events: list[tuple[float, str, float | None]] = []
    for t_mark in (6.0, 20.0, 34.0):
        if t_mark < speech_dur - 3.5:
            sfx_events.append((t_mark, "whoosh", -26.0))
    sfx_wav = afx.build_sfx_track(total_dur, sfx_events, work / "sfx_track.wav")

    top_base, top_zoom = _panel_chains_for_height(top_panel, CHAL_TOP_PANEL_H)
    bot_base, bot_zoom = _panel_chains_for_height(bottom_panel, CHAL_BOTTOM_PANEL_H)
    prog_hex = template["progress_hex"]

    fade_d = max(0.18, min(0.50, float(audio_end_fade_s)))
    fade_st = max(0.0, speech_dur - fade_d)

    cmd: list[str] = [
        "ffmpeg", "-y",
        "-i", str(video_src),
        "-stream_loop", "-1", "-i", str(reaction_pip_video),
        "-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(frame_png),
        "-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(scoreboard_png),
        "-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(hook_png),
        "-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(teaser_png),
        "-i", str(sfx_wav),
    ]

    # Cold open flash at 0.0s..2.6s; scoreboard slides in from right over 0.35s..0.80s; loop teaser at tail
    hook_ov = "[v_prog][4:v]overlay=0:0:enable='between(t,0.0,2.60)'[v_h];"
    teaser_start = max(0.0, speech_dur - 2.4)
    teaser_ov = f"[v_h][5:v]overlay=0:0:enable='gte(t,{teaser_start:.3f})'[v_t];"

    # Smooth quadratic ease-out slide-in right as the cold-open flash exits (t=2.60..3.05s)
    sb_x_expr = "if(lt(t,2.60),W,if(lt(t,3.05),W*(1-pow((t-2.60)/0.45,2)),0))"
    sb_ov = f"[v_frame][3:v]overlay=x='{sb_x_expr}':y={CHAL_SCOREBOARD_Y}[v_sb];"

    prog_bar = (
        f"color=c={prog_hex}:s={W}x6:r={FPS}:d={total_dur:.3f}[pbar];"
        rf"[v_sb][pbar]overlay=x='-W + W*min(1,t/{max(0.1, total_dur):.3f})':y={CHAL_SCOREBOARD_Y + CHAL_SCOREBOARD_H - 6}[v_prog];"
    )

    ass_esc = zlc._escape_ass_path(ass_path)
    vf = (
        f"color=c=#07090E:s={W}x{H}:r={FPS}:d={total_dur:.3f}[base];"
        f"[0:v]trim=0:{speech_dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
        f"split=4[vt1][vt2][vb1][vb2];"
        f"[vt1]{top_base}[vtop_b];"
        f"[vt2]{top_zoom}[vtop_z];"
        f"[vtop_b][vtop_z]overlay=0:0:enable='between(mod(t,14),6.0,8.2)'[vtop];"
        f"[vb1]{bot_base}[vbot_b];"
        f"[vb2]{bot_zoom}[vbot_z];"
        f"[vbot_b][vbot_z]overlay=0:0:enable='between(mod(t,14),11.0,13.2)'[vbot];"
        f"[base][vtop]overlay=0:{CHAL_TOP_PANEL_Y}[c1];"
        f"[c1][vbot]overlay=0:{CHAL_BOTTOM_PANEL_Y}[c2];"
        f"[1:v]trim=0:{total_dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
        f"scale={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={zlc.REACT_PIP_W}:{zlc.REACT_PIP_H}[vpip];"
        f"[c2][vpip]overlay={zlc.REACT_PIP_X}:{zlc.REACT_PIP_Y}[c3];"
        f"[c3][2:v]overlay=0:0[v_frame];"
        f"{sb_ov}"
        f"{prog_bar}"
        f"{hook_ov}"
        f"{teaser_ov}"
        f"[v_t]ass='{ass_esc}',format=yuv420p[vout]"
    )

    af = (
        f"[0:a]atrim=0:{speech_dur:.3f},asetpts=PTS-STARTPTS,"
        f"highpass=f=85,acompressor=threshold=-18dB:ratio=3:attack=5:release=80,"
        f"loudnorm=I=-14:TP=-1.5:LRA=9,"
        f"afade=t=out:st={fade_st:.3f}:d={fade_d:.3f},"
        f"atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[voice];"
        f"[6:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,volume=0.70,"
        f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[sfx];"
        f"[voice][sfx]amix=inputs=2:duration=first:dropout_transition=0[aout]"
    )

    cmd.extend([
        "-filter_complex", f"{vf};{af}",
        "-map", "[vout]",
        "-map", "[aout]",
        "-t", f"{total_dur:.3f}",
        "-r", str(FPS),
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ])
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    zlc._run(cmd, timeout=360)
    return out_mp4


def _resolve_cta_url(lang: str) -> str:
    if lang == "en":
        if (REPO_ROOT / "site" / "start" / "index.html").is_file():
            return START_URL_EN
        return "https://andygold777.github.io/mercado930/"
    if (REPO_ROOT / "site" / "empieza" / "index.html").is_file():
        return EMPIEZA_URL_ES
    return "https://andygold777.github.io/mercado930/"


def build_challenge_youtube_metadata_es(
    clip_spec: dict[str, Any],
    scoreboard: dict[str, Any],
    *,
    publish_date: dt.date | None = None,
) -> dict[str, Any]:
    """Build compliant Spanish YouTube Shorts metadata for a VG Sniper Demo Challenge episode."""
    vid = str(clip_spec.get("video_id") or "").strip()
    start_s = float(clip_spec.get("start_s", 0.0))
    end_s = float(clip_spec.get("end_s", 0.0))
    clip_key = f"{vid}:{int(round(start_s))}-{int(round(end_s))}"
    day_n = int(scoreboard["day_number"])
    day_usd = float(scoreboard["day_pnl_usd"])
    day_pct = float(scoreboard["day_pnl_pct"])
    run_pct = float(scoreboard["running_pnl_pct"])
    bal = float(scoreboard["balance_usd"])
    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))

    custom_title = str(clip_spec.get("title_es") or "").strip()
    if custom_title:
        title = custom_title
    else:
        title = f"Reto demo $500 con las reglas de Zuri — Día {day_n} ({_fmt_signed_pct(day_pct)}) #Shorts"
    if len(title) > 95:
        title = title[:92].rstrip() + "..."

    lesson = str(clip_spec.get("lesson_es") or "").strip()
    apply_tmrw = str(clip_spec.get("apply_tomorrow_es") or "").strip()
    teaser = str(clip_spec.get("next_teaser_es") or scoreboard.get("loop_teaser_es") or "").strip()
    cta_url = _resolve_cta_url("es")

    lines = [
        f"Reto demo $500 con las reglas de Zuri — Día {day_n} ({scoreboard['date_label_es']})",
        f"Marcador real del día: {_fmt_signed_usd(day_usd)} ({_fmt_signed_pct(day_pct)}) | Operaciones: {taken}/{max_t} | Estado: {scoreboard['rule_status_es']}",
        f"Saldo demo acumulado: ${bal:.2f} ({_fmt_signed_pct(run_pct)} desde el inicio con $500).",
        "",
    ]
    if lesson:
        lines.append(f"Regla aplicada hoy: {lesson}.")
    if apply_tmrw:
        lines.append(f"Para mañana a las 9:30 NY: {apply_tmrw}.")
    if teaser:
        lines.append(teaser)
    lines.extend([
        "",
        f"Empieza en 3 pasos con Coach Zuri (enlace en el perfil):\n{cta_url}",
        "",
        f"Sesión en vivo de Coach Zuri (@vectorgames_):\nhttps://www.youtube.com/watch?v={vid}",
        "",
        "Guía gratis: las 5 reglas de Zuri, en el Telegram del perfil",
        "",
        AFFILIATE_DISCLOSURE_ES,
        DEMO_DISCLAIMER_ES,
        "#Shorts #Mercado930 #VectorGames #RetoDemo500 #US30 #NAS100 #AperturaNY",
    ])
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
        "tags": [
            "Mercado 930",
            "Vector Games",
            "Coach Zuri",
            "Reto demo 500",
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
    """Build compliant English TikTok metadata for the VG Sniper Demo Challenge EN variant."""
    day_n = int(scoreboard["day_number"])
    day_usd = float(scoreboard["day_pnl_usd"])
    day_pct = float(scoreboard["day_pnl_pct"])
    run_pct = float(scoreboard["running_pnl_pct"])
    bal = float(scoreboard["balance_usd"])
    taken = int(scoreboard["trades_taken"])
    max_t = int(scoreboard.get("max_trades_per_day", MAX_TRADES_PER_DAY))

    title_en = str(clip_spec.get("title_en") or "").strip()
    if not title_en:
        title_en = f"$500 Demo Challenge With Zuri's Rules — Day {day_n} ({_fmt_signed_pct(day_pct)})"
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
        "title": title_en[:100],
        "caption": caption,
        "cta_url": cta_url,
    }


def render_challenge_episode(
    *,
    spec: dict[str, Any],
    scoreboard: dict[str, Any],
    jumpcut_mp4: Path,
    timeline_map: list[tuple[float, float, float, float]],
    body_dur_s: float,
    pingpong_pip: Path,
    raw_pip_src: Path,
    template: dict[str, Any],
    work: Path,
    out_dir: Path,
    frames_dir: Path,
    lang: str = "es",
) -> dict[str, Any]:
    """Render one challenge episode MP4 (ES or EN) and run technical verification."""
    video_id = str(spec["video_id"])
    top_panel = str(spec["top_panel"])
    bottom_panel = str(spec["bottom_panel"])
    day_n = int(scoreboard["day_number"])

    _tp_raw = zlc.PANEL_LABELS.get(top_panel, top_panel.upper())
    _bp_raw = zlc.PANEL_LABELS.get(bottom_panel, bottom_panel.upper())
    top_lbl = str(_tp_raw.get(lang) or next(iter(_tp_raw.values()))) if isinstance(_tp_raw, dict) else str(_tp_raw)
    bot_lbl = str(_bp_raw.get(lang) or next(iter(_bp_raw.values()))) if isinstance(_bp_raw, dict) else str(_bp_raw)

    if lang == "en":
        caps_raw = spec.get("captions_en") or []
        hook_txt = str(spec.get("hook_en") or scoreboard["cold_open_en"]).strip()
        teaser_txt = str(spec.get("next_teaser_en") or scoreboard["loop_teaser_en"]).strip()
        cta_txt = "3-STEP GUIDE IN PROFILE · DEMO ONLY"
        badge = f"DAY {day_n} · DEMO $500"
        sub_work = work / "en"
    else:
        caps_raw = spec.get("captions_es") or []
        hook_txt = str(spec.get("hook_es") or scoreboard["cold_open_es"]).strip()
        teaser_txt = str(spec.get("next_teaser_es") or scoreboard["loop_teaser_es"]).strip()
        cta_txt = "GUÍA EN 3 PASOS EN EL PERFIL · DEMO"
        badge = f"DÍA {day_n} · DEMO $500"
        sub_work = work / "es"

    sub_work.mkdir(parents=True, exist_ok=True)
    mapped_caps = me.remap_captions_for_jump_cuts(caps_raw, timeline_map)
    cues = me.build_cues_from_editorial_captions(mapped_caps)
    comp_issues = me.find_incomplete_caption_issues([str(c.get("text_es") or "") for c in cues])
    if comp_issues:
        raise RuntimeError(f"Challenge ({lang}) failed caption-completeness gate: {comp_issues}")

    ass_path = me.build_multiclip_ass(
        cues,
        sub_work / f"captions_{lang}.ass",
        template=template,
        max_end_s=body_dur_s,
    )
    frame_png = render_challenge_frame_overlay(
        headline=hook_txt,
        scoreboard=scoreboard,
        top_label=top_lbl,
        bottom_label=bot_lbl,
        lang=lang,
        template=template,
        out_png=sub_work / f"frame_{lang}.png",
    )
    scoreboard_png = render_scoreboard_card_png(
        scoreboard,
        lang=lang,
        template=template,
        out_png=sub_work / f"scoreboard_{lang}.png",
    )
    hook_png = me.render_hook_flash_png(hook_txt, badge, template, sub_work / f"hook_{lang}.png")
    teaser_png = me.render_end_teaser_png(teaser_txt, cta_txt, template, sub_work / f"teaser_{lang}.png")

    out_name = f"mercado930_reto_demo500_dia{day_n}_{video_id}_{lang}_{template['id']}.mp4"
    final_mp4 = out_dir / out_name
    render_challenge_body_mp4(
        video_src=jumpcut_mp4,
        dur_s=body_dur_s,
        top_panel=top_panel,
        bottom_panel=bottom_panel,
        frame_png=frame_png,
        scoreboard_png=scoreboard_png,
        hook_png=hook_png,
        teaser_png=teaser_png,
        ass_path=ass_path,
        reaction_pip_video=pingpong_pip,
        template=template,
        work=sub_work,
        out_mp4=final_mp4,
        audio_end_fade_s=float(spec.get("audio_end_fade_s", 0.28)),
    )

    verify = me.verify_rendered_clip(
        final_mp4,
        frames_dir=frames_dir / lang,
        pip_check_offset_s=3.5,
        pip_end_limit_s=max(5.0, body_dur_s - 0.5),
        ignore_tail_silence_s=2.2,
        max_body_silence_s=0.80,
        raw_pip_path=raw_pip_src,
    )
    if not verify["passed"]:
        raise RuntimeError(f"Challenge ({lang}) failed final verification: {verify['issues']}")

    return {
        "lang": lang,
        "mp4": str(final_mp4),
        "verification": verify,
        "hook": hook_txt,
        "teaser": teaser_txt,
        "scoreboard": scoreboard,
    }
