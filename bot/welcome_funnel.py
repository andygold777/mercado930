#!/usr/bin/env python3
"""Mercado 930 Telegram /start 3-step welcome funnel + /lotaje calculator.

Standalone long-poll bot. Standard library only (urllib). No heavy deps.

Usage:
  MERCADO930_BOT_TOKEN=... python3 bot/welcome_funnel.py
  python3 bot/welcome_funnel.py --dry-run          # print the 3 steps, send nothing
  python3 bot/welcome_funnel.py --once             # drain pending updates once, then exit

Callbacks: step_1, step_2, step_3, lotaje, lot:*
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import math
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import click_tracker as clicks  # noqa: E402
import checklist_funnel as checklist  # noqa: E402
import referral_guide as referrals  # noqa: E402

TOKEN_ENV = "MERCADO930_BOT_TOKEN"
API_ROOT = "https://api.telegram.org"

CALC_STEP1 = (
    "https://207-246-95-46.sslip.io/go/calc_es"
    "?src=telegram&utm_source=telegram&utm_medium=welcome_bot&utm_campaign=start_funnel&utm_content=tg_start_calc"
)
EMPIEZA_START_URL = (
    "https://207-246-95-46.sslip.io/go/empieza"
    "?src=telegram&utm_source=telegram&utm_medium=welcome_bot&utm_campaign=start_funnel&utm_content=tg_start_empieza"
)
CRUCIAL_START_URL = (
    "https://207-246-95-46.sslip.io/go/cm"
    "?src=telegram&utm_source=telegram&utm_medium=welcome_bot&utm_campaign=start_funnel&utm_content=tg_start_crucial"
)
VGLIVE_START_URL = (
    "https://207-246-95-46.sslip.io/go/vglive"
    "?src=telegram&utm_source=telegram&utm_medium=welcome_bot&utm_campaign=start_funnel&utm_content=tg_start_vglive"
)
EMPIEZA_FOLLOWUP_URL = (
    "https://207-246-95-46.sslip.io/go/empieza"
    "?src=telegram_24h&utm_source=telegram&utm_medium=followup_24h&utm_campaign=start_funnel&utm_content=tg_24h_empieza"
)
CRUCIAL_FOLLOWUP_URL = (
    "https://207-246-95-46.sslip.io/go/cm"
    "?src=telegram_24h&utm_source=telegram&utm_medium=followup_24h&utm_campaign=start_funnel&utm_content=tg_24h_crucial"
)
VGLIVE_FOLLOWUP_URL = (
    "https://207-246-95-46.sslip.io/go/vglive"
    "?src=telegram_24h&utm_source=telegram&utm_medium=followup_24h&utm_campaign=start_funnel&utm_content=tg_24h_vglive"
)
CALC_FOLLOWUP_URL = (
    "https://207-246-95-46.sslip.io/go/calc_es"
    "?src=telegram_24h&utm_source=telegram&utm_medium=followup_24h&utm_campaign=start_funnel&utm_content=tg_24h_calc"
)
EMPIEZA_PINNED_URL = (
    "https://207-246-95-46.sslip.io/go/empieza"
    "?src=telegram_pin&utm_source=telegram&utm_medium=pinned&utm_campaign=start_funnel&utm_content=tg_pinned_empieza"
)
FOLLOWUP_DELAY_HOURS = 24
WHOP_URL = "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera"
CRUCIAL_URL = "https://dashboard.crucialmarkets.com/r/401491"
CHANNEL_URL = "https://t.me/mercado930"
CHANNEL_HANDLE = "@mercado930"
CALC_ES = "https://andygold777.github.io/mercado930/es/calculadora/"

CALLBACK_STEPS = ("step_1", "step_2", "step_3")

DISCLAIMER_ES = "Solo educativo. No es asesoría financiera. Puedes perder capital."
DISCLAIMER_SHORT = "Solo educativo."

BANNED_RE_WORDS = ("guild", "quest", "raid", "gremio", "en bio")

INSTRUMENT_ALIASES = {
    "SPX": "SPX500",
    "SPX500": "SPX500",
    "NAS100": "NAS100",
    "US100": "NAS100",
    "US30": "US30",
}
DEFAULT_INSTRUMENT = "SPX"
DEFAULT_RISK_PCT = 1.0
VALUE_PER_POINT = 1.0
LOT_STEP = 0.01
MIN_LOT = 0.01

BALANCE_PRESETS = (1000, 5000, 10000, 25000)
INSTRUMENT_PRESETS = ("SPX", "NAS100", "US30")
STOP_PRESETS = (10, 20, 25, 50)


def bot_token() -> str:
    return (os.environ.get(TOKEN_ENV) or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()


def _assert_clean_spanish(text: str) -> None:
    low = (text or "").lower()
    for bad in BANNED_RE_WORDS:
        if bad in low:
            raise ValueError(f"banned copy in welcome funnel: {bad}")
    if "garantiz" in low and "no garantiza" not in low and "sin garantía" not in low:
        raise ValueError("profit-guarantee wording is not allowed")


def _round(n: float, digits: int) -> float:
    factor = 10 ** digits
    return round((n + sys.float_info.epsilon) * factor) / factor


def floor_to_step(n: float, step: float) -> float:
    return _round(math.floor(n / step + 1e-9) * step, 8)


def normalize_instrument(raw: str | None) -> str:
    key = (raw or DEFAULT_INSTRUMENT).strip().upper()
    if key not in INSTRUMENT_ALIASES:
        raise ValueError("instrument")
    return key if key != "SPX500" else "SPX"


def calculator_instrument(label: str) -> str:
    return INSTRUMENT_ALIASES[normalize_instrument(label)]


def calculate_lotaje(
    balance: float,
    stop_pts: float,
    instrument: str = DEFAULT_INSTRUMENT,
    risk_pct: float = DEFAULT_RISK_PCT,
    value_per_unit: float = VALUE_PER_POINT,
) -> dict[str, Any]:
    """Match site/assets/calculator.js: 1% risk, $1 per point, floor to 0.01 lot."""
    label = normalize_instrument(instrument)
    spec = calculator_instrument(label)
    bal = float(balance)
    risk = float(risk_pct)
    stop = float(stop_pts)
    vpu = float(value_per_unit)
    if not math.isfinite(bal) or bal <= 0:
        return {"ok": False, "error": "balance"}
    if not math.isfinite(risk) or risk <= 0 or risk > 100:
        return {"ok": False, "error": "riskPct"}
    if not math.isfinite(stop) or stop <= 0:
        return {"ok": False, "error": "stop"}
    if not math.isfinite(vpu) or vpu <= 0:
        return {"ok": False, "error": "valuePerUnit"}
    risk_amount = bal * risk / 100.0
    raw_lots = risk_amount / (stop * vpu)
    lots = floor_to_step(raw_lots, LOT_STEP)
    below_min = lots < MIN_LOT - 1e-12
    if below_min:
        lots = 0.0
    per_unit_at_lots = lots * vpu
    loss_at_stop = lots * stop * vpu
    max_risk_per_point = risk_amount / stop
    return {
        "ok": True,
        "instrument": label,
        "calculator_instrument": spec,
        "balance": _round(bal, 2),
        "risk_pct": _round(risk, 4),
        "stop": _round(stop, 4),
        "risk_amount": _round(risk_amount, 2),
        "max_risk_per_point": _round(max_risk_per_point, 4),
        "value_per_unit_per_lot": _round(vpu, 4),
        "raw_lots": _round(raw_lots, 6),
        "lots": _round(lots, 2),
        "below_min": below_min,
        "per_unit_at_lots": _round(per_unit_at_lots, 4),
        "loss_at_stop": _round(loss_at_stop, 2),
    }


def parse_lotaje_args(text: str | None) -> dict[str, Any] | None:
    """Parse /lotaje, /lotaje 5000 20 SPX, /lotaje 10000 25 NAS100 1."""
    raw = (text or "").strip()
    if not raw:
        return None
    parts = raw.split()
    cmd = parts[0]
    if not (cmd == "/lotaje" or cmd.startswith("/lotaje@")):
        return None
    args = parts[1:]
    if not args:
        return {"mode": "interactive"}
    if len(args) < 2:
        return {"mode": "error", "error": "usage"}
    try:
        balance = float(args[0].replace(",", "."))
        stop = float(args[1].replace(",", "."))
    except ValueError:
        return {"mode": "error", "error": "numbers"}
    instrument = DEFAULT_INSTRUMENT
    risk_pct = DEFAULT_RISK_PCT
    rest = args[2:]
    if rest:
        third = rest[0]
        if third.replace(",", ".").replace("%", "").replace(".", "", 1).isdigit() or _is_number(third):
            risk_pct = float(third.replace("%", "").replace(",", "."))
            if len(rest) > 1:
                instrument = rest[1]
        else:
            instrument = third
            if len(rest) > 1:
                risk_token = rest[1].replace("%", "").replace(",", ".")
                if not _is_number(risk_token):
                    return {"mode": "error", "error": "risk"}
                risk_pct = float(risk_token)
    try:
        normalize_instrument(instrument)
    except ValueError:
        return {"mode": "error", "error": "instrument"}
    result = calculate_lotaje(balance, stop, instrument, risk_pct)
    if not result.get("ok"):
        return {"mode": "error", "error": result.get("error") or "calc"}
    result["mode"] = "direct"
    return result


def _is_number(token: str) -> bool:
    try:
        float(str(token).replace("%", "").replace(",", "."))
        return True
    except ValueError:
        return False


def extract_command(text: str | None, name: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    first = raw.split()[0]
    return first == f"/{name}" or first.startswith(f"/{name}@")


def extract_start_command(text: str | None) -> bool:
    return extract_command(text, "start")


def extract_lotaje_command(text: str | None) -> bool:
    return extract_command(text, "lotaje")


def lotaje_links(src: str = "lotaje", hook_id: str = "", video_id: str = "") -> dict[str, str]:
    return {
        "calc": clicks.tracked_url("calc_es", src=src, hook_id=hook_id, video_id=video_id, utm_medium=src),
        "vg": clicks.tracked_url("vg", src=src, hook_id=hook_id, video_id=video_id, utm_medium=src),
        "cm": clicks.tracked_url("cm", src=src, hook_id=hook_id, video_id=video_id, utm_medium=src),
    }


def lotaje_result_markup(src: str = "lotaje") -> dict[str, Any]:
    links = lotaje_links(src=src)
    return {
        "inline_keyboard": [
            [{"text": "Calculadora web 1%", "url": links["calc"]}],
            [{"text": "Vector Games", "url": links["vg"]}],
            [{"text": "Crucial Markets", "url": links["cm"]}],
            [{"text": "Calcular de nuevo", "callback_data": "lotaje"}],
        ]
    }


def format_lotaje_result(result: dict[str, Any]) -> str:
    text = (
        f"Lotaje educativo · {result['instrument']}\n\n"
        f"Capital: {result['balance']:.2f} USD\n"
        f"Riesgo: {result['risk_pct']:g}% = {result['risk_amount']:.2f} USD\n"
        f"Stop: {result['stop']:g} puntos\n"
        f"Riesgo máximo por punto: {result['max_risk_per_point']:.4f} USD\n"
        f"Lotaje: {result['lots']:.2f}\n"
        f"Pérdida al stop con ese lotaje: {result['loss_at_stop']:.2f} USD\n\n"
        "El valor del punto por lote se toma como 1 USD, igual que la calculadora web. "
        "Confirma el contrato en tu boleta. El stop se marca primero; el lotaje sale después.\n\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    return text


def lotaje_usage_text() -> str:
    text = (
        "Uso: /lotaje <capital> <stop_puntos> [SPX|NAS100|US30] [% riesgo]\n"
        "Ejemplos: /lotaje 5000 20 SPX\n"
        "/lotaje 10000 25 NAS100 1\n"
        "Sin números, /lotaje abre el flujo con botones.\n\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    return text


def lotaje_balance_message() -> dict[str, Any]:
    text = (
        "Calculadora /lotaje · regla del 1%\n\n"
        "Elige el capital real de la cuenta. El riesgo por defecto es 1%.\n\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    rows = [[{"text": f"{n} USD", "callback_data": f"lot:b:{n}"} for n in BALANCE_PRESETS[:2]]]
    rows.append([{"text": f"{n} USD", "callback_data": f"lot:b:{n}"} for n in BALANCE_PRESETS[2:]])
    return {"kind": "lotaje", "step": "lotaje", "text": text, "reply_markup": {"inline_keyboard": rows}}


def lotaje_instrument_message(balance: str) -> dict[str, Any]:
    text = (
        f"Capital: {balance} USD · riesgo 1%\n\n"
        "Elige el índice: SPX, NAS100 o US30.\n\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    row = [{"text": name, "callback_data": f"lot:i:{balance}:{name}"} for name in INSTRUMENT_PRESETS]
    return {"kind": "lotaje", "step": "lotaje", "text": text, "reply_markup": {"inline_keyboard": [row]}}


def lotaje_stop_message(balance: str, instrument: str) -> dict[str, Any]:
    text = (
        f"Capital: {balance} USD · {instrument} · riesgo 1%\n\n"
        "Elige la distancia del stop en puntos.\n\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    rows = [[
        {"text": f"{pts} pts", "callback_data": f"lot:s:{balance}:{instrument}:{pts}"}
        for pts in STOP_PRESETS[:2]
    ], [
        {"text": f"{pts} pts", "callback_data": f"lot:s:{balance}:{instrument}:{pts}"}
        for pts in STOP_PRESETS[2:]
    ]]
    return {"kind": "lotaje", "step": "lotaje", "text": text, "reply_markup": {"inline_keyboard": rows}}


def lotaje_computed_message(balance: float, stop: float, instrument: str, risk_pct: float = 1.0) -> dict[str, Any]:
    result = calculate_lotaje(balance, stop, instrument, risk_pct)
    if not result.get("ok"):
        return {
            "kind": "lotaje",
            "step": "lotaje",
            "text": lotaje_usage_text(),
            "reply_markup": {"inline_keyboard": [[{"text": "Empezar /lotaje", "callback_data": "lotaje"}]]},
        }
    return {
        "kind": "lotaje",
        "step": "lotaje",
        "text": format_lotaje_result(result),
        "reply_markup": lotaje_result_markup(),
        "result": result,
    }


def parse_lot_callback(data: str) -> dict[str, Any] | None:
    raw = (data or "").strip()
    if raw == "lotaje":
        return lotaje_balance_message()
    if not raw.startswith("lot:"):
        return None
    parts = raw.split(":")
    if len(parts) == 3 and parts[1] == "b":
        return lotaje_instrument_message(parts[2])
    if len(parts) == 4 and parts[1] == "i":
        return lotaje_stop_message(parts[2], parts[3])
    if len(parts) == 5 and parts[1] == "s":
        try:
            return lotaje_computed_message(float(parts[2]), float(parts[4]), parts[3], 1.0)
        except ValueError:
            return lotaje_balance_message()
    return None


def step_1_message() -> dict[str, Any]:
    text = (
        "Bienvenido a Mercado 930.\n\n"
        "Empieza a operar la apertura de las 9:30 NY con Coach Zuri en 3 pasos:\n"
        "1) Mira el en vivo diario de las 9:30 NY en YouTube (@vectorgames_).\n"
        "2) Abre tu cuenta en Crucial Markets (puedes empezar en demo).\n"
        "3) Explora VG Live / SiFi en Whop y calcula tu riesgo máximo del 1% antes de entrar.\n\n"
        "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti.\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    return {
        "step": "step_1",
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Guía de 3 pasos (/empieza)", "url": EMPIEZA_START_URL}],
                [{"text": "Abrir Crucial Markets", "url": CRUCIAL_START_URL}],
                [{"text": "VG Live / SiFi (Whop)", "url": VGLIVE_START_URL}],
                [
                    {"text": "Calculadora 1%", "url": CALC_STEP1},
                    {"text": "Calcular /lotaje", "callback_data": "lotaje"},
                ],
                [{"text": "Guía gratis: 5 reglas de Coach Zuri", "callback_data": referrals.GUIDE_CALLBACK}],
                [{"text": "Ver regla de confirmación SPX", "callback_data": "step_2"}],
            ]
        },
    }


def pinned_channel_message() -> dict[str, Any]:
    """Single-link pinned message for @mercado930 pointing to /empieza/."""
    text = (
        "Empieza a operar con Coach Zuri en 3 pasos (apertura 9:30 NY):\n"
        "1) En vivo diario en @vectorgames_\n"
        "2) Cuenta en Crucial Markets (empieza en demo si prefieres)\n"
        "3) VG Live / SiFi en Whop + calculadora gratuita del 1%\n\n"
        f"Todo en un solo enlace: {EMPIEZA_PINNED_URL}\n\n"
        "Guía gratis: las 5 reglas de Coach Zuri para la apertura de las 9:30 NY. "
        "Escribe a @mercado930_bot con /guia e invita a 1 persona nueva al canal para recibirla.\n\n"
        "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti.\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    return {
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Abrir guía de 3 pasos", "url": EMPIEZA_PINNED_URL}],
                [{"text": "Recibir la guía gratis", "url": "https://t.me/mercado930_bot?start=guia"}],
                [{"text": "Usar bot /start y /lotaje", "url": "https://t.me/mercado930_bot?start=empieza"}],
            ]
        },
    }


def step_2_message() -> dict[str, Any]:
    text = (
        "Paso 2 de 3 — Confirmar SPX a las 9:30 NY\n\n"
        "SPX no se lee solo. En la apertura, compara la dirección de SPX con NAS100 y US30. "
        "Si un índice marca un lado y los otros no acompañan, esa vela suele ser trampa, "
        "no una entrada.\n\n"
        "En la clase del Coach Zuri, las herramientas ATM y VG se usan como filtro visual "
        "de confirmación, nunca como promesa de resultado. Primero el mapa, después el clic.\n\n"
        "Cero garantías de ganancia. El 1% de riesgo sigue aplicando.\n\n"
        f"{DISCLAIMER_ES}"
    )
    _assert_clean_spanish(text)
    return {
        "step": "step_2",
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Volver al paso 1", "callback_data": "step_1"}],
                [{"text": "Siguiente: sesión en vivo", "callback_data": "step_3"}],
            ]
        },
    }


def step_3_message() -> dict[str, Any]:
    text = (
        "Paso 3 de 3 — Mapa diario y sesión en vivo\n\n"
        "El canal @mercado930 publica el mapa educativo antes de las 9:30 NY. "
        "También puedes seguir la sesión en vivo gratuita del Coach Zuri y revisar "
        "las herramientas con calma, en demo, antes de arriesgar capital.\n\n"
        "Los botones de Whop y Crucial Markets son enlaces de afiliado. "
        "Mercado 930 puede recibir una comisión sin costo extra para ti.\n\n"
        f"{DISCLAIMER_ES}"
    )
    _assert_clean_spanish(text)
    return {
        "step": "step_3",
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Sesión en vivo / Vector Games", "url": WHOP_URL}],
                [{"text": "Abrir Crucial Markets", "url": CRUCIAL_URL}],
                [{"text": "Entrar a @mercado930", "url": CHANNEL_URL}],
                [{"text": "Repetir desde el paso 1", "callback_data": "step_1"}],
            ]
        },
    }


STEP_BUILDERS = {
    "step_1": step_1_message,
    "step_2": step_2_message,
    "step_3": step_3_message,
}


def build_step(step: str) -> dict[str, Any]:
    key = (step or "step_1").strip()
    if key not in STEP_BUILDERS:
        key = "step_1"
    return STEP_BUILDERS[key]()


VG_FUNNEL_URL = "https://whop.com/vglive/?a=andreshiguera"
AFFILIATE_DISCLOSURE_ES = (
    "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti."
)
FUNNEL_EVENTS_PATH = HERE / "cache" / "telegram_funnel_events.jsonl"
DEFAULT_EVENTS_DB = HERE / "cache" / "telegram_events.sqlite"
VPS_EVENTS_DB = Path("/var/lib/mercado930/telegram_events.sqlite")
DEFAULT_USER_SALT = "mercado930-tg-user-salt-v1"


def resolve_events_db_path(override: str | Path | None = None) -> Path:
    if override:
        return Path(override)
    env = (os.environ.get("TG_EVENTS_DB_PATH") or "").strip()
    if env:
        return Path(env)
    if VPS_EVENTS_DB.parent.exists() and os.access(str(VPS_EVENTS_DB.parent), os.W_OK):
        return VPS_EVENTS_DB
    return DEFAULT_EVENTS_DB


def hash_user_id(user_or_chat_id: int | str | None, salt: str | None = None) -> str:
    raw = str(user_or_chat_id or "").strip()
    if not raw:
        return ""
    effective_salt = (
        salt if salt is not None else (os.environ.get("TG_USER_ID_SALT") or DEFAULT_USER_SALT)
    )
    return hashlib.sha256(f"{effective_salt}:{raw}".encode("utf-8")).hexdigest()[:16]


def _connect_events_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bot_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            event_type TEXT NOT NULL,
            keyword TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            user_id_hash TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_events_ts ON bot_events(ts)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_events_kw ON bot_events(keyword)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS start_followups (
            chat_id INTEGER PRIMARY KEY,
            started_at TEXT NOT NULL,
            due_at TEXT NOT NULL,
            sent_at TEXT,
            last_error TEXT
        )
        """
    )
    conn.commit()
    return conn


def summarize_bot_events(
    db_path: str | Path | None = None,
    days: int = 7,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Read SQLite bot_events counts for the last N days (only command/keyword + hashed user id)."""
    target = resolve_events_db_path(db_path)
    if not target.exists():
        return {
            "available": False,
            "total": 0,
            "unique_users": 0,
            "by_keyword": {},
            "by_event_type": {},
            "path": str(target),
        }
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=max(1, int(days)))
    conn = _connect_events_db(target)
    try:
        rows = conn.execute(
            "SELECT ts, event_type, keyword, user_id_hash FROM bot_events ORDER BY id ASC"
        ).fetchall()
    finally:
        conn.close()
    by_keyword: dict[str, int] = {}
    by_event_type: dict[str, int] = {}
    users: set[str] = set()
    total = 0
    for row in rows:
        raw_ts = str(row["ts"] or "").strip()
        try:
            stamp = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if stamp < cutoff:
                continue
        except ValueError:
            pass
        kw = str(row["keyword"] or "START").upper()
        et = str(row["event_type"] or "command").lower()
        uh = str(row["user_id_hash"] or "").strip()
        by_keyword[kw] = by_keyword.get(kw, 0) + 1
        by_event_type[et] = by_event_type.get(et, 0) + 1
        if uh:
            users.add(uh)
        total += 1
    return {
        "available": True,
        "total": total,
        "unique_users": len(users),
        "by_keyword": dict(sorted(by_keyword.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_event_type": dict(sorted(by_event_type.items(), key=lambda kv: (-kv[1], kv[0]))),
        "path": str(target),
    }

KEYWORD_ALIASES: dict[str, str] = {
    "riesgo": "RIESGO",
    "risk": "RIESGO",
    "calculadora": "CALCULADORA",
    "calc": "CALCULADORA",
    "vg": "VG",
    "vectorgames": "VG",
    "crucial": "CRUCIAL",
    "crucialmarkets": "CRUCIAL",
}


def extract_funnel_keyword(text: str | None) -> str | None:
    """Extract a conversion funnel keyword from /start <kw> or a direct user keyword message."""
    raw = (text or "").strip()
    if not raw:
        return None
    parts = raw.split()
    first = parts[0].lower()
    if first == "/start" or first.startswith("/start@"):
        if len(parts) >= 2:
            arg = parts[1].strip().lower()
            if arg in KEYWORD_ALIASES:
                return KEYWORD_ALIASES[arg]
        return None
    if len(parts) == 1:
        cleaned = first.strip(".,!?:;¡¿#")
        if cleaned in KEYWORD_ALIASES:
            return KEYWORD_ALIASES[cleaned]
    return None


def _record_funnel_event(
    keyword: str,
    chat_id: int | str | None,
    source: str = "keyword",
    event_type: str = "keyword",
    db_path: str | Path | None = None,
) -> None:
    """Persist command/keyword event to SQLite with hashed user id (never raw message text)."""
    stamp = datetime.now(timezone.utc).isoformat()
    norm_kw = str(keyword or "START").strip().upper()[:40]
    norm_src = str(source or "keyword").strip().lower()[:40]
    norm_type = str(event_type or "keyword").strip().lower()[:40]
    uid_hash = hash_user_id(chat_id)
    try:
        conn = _connect_events_db(resolve_events_db_path(db_path))
        try:
            conn.execute(
                """
                INSERT INTO bot_events (ts, event_type, keyword, source, user_id_hash)
                VALUES (?, ?, ?, ?, ?)
                """,
                (stamp, norm_type, norm_kw, norm_src, uid_hash),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    target_raw = (os.environ.get("TG_FUNNEL_EVENTS_PATH") or "").strip()
    if target_raw:
        try:
            target = Path(target_raw)
            target.parent.mkdir(parents=True, exist_ok=True)
            row = {
                "ts": stamp,
                "event_type": norm_type,
                "keyword": norm_kw,
                "source": norm_src,
                "chat_id_hash": uid_hash,
            }
            with target.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        except Exception:
            pass




def schedule_start_followup(
    chat_id: int | str | None,
    *,
    chat_type: str = "private",
    now: datetime | None = None,
    db_path: str | Path | None = None,
    delay_hours: int = FOLLOWUP_DELAY_HOURS,
) -> bool:
    """Queue a single 24h follow-up ONLY for private users who explicitly ran /start."""
    if str(chat_type or "").strip().lower() != "private":
        return False
    try:
        cid = int(chat_id)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    if cid <= 0:
        return False
    base = now or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    started_iso = base.isoformat()
    due_iso = (base + timedelta(hours=max(1, int(delay_hours)))).isoformat()
    try:
        conn = _connect_events_db(resolve_events_db_path(db_path))
        try:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO start_followups (chat_id, started_at, due_at)
                VALUES (?, ?, ?)
                """,
                (cid, started_iso, due_iso),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()
    except Exception:
        return False


def build_followup_24h_message() -> dict[str, Any]:
    """Short, honest 24h check-in sent once to users who ran /start."""
    text = (
        "Hola, paso a revisar cómo te fue con la apertura de las 9:30 NY.\n\n"
        "Si todavía no has configurado tus herramientas, aquí tienes la guía de 3 pasos "
        "(en vivo de Coach Zuri, cuenta demo o real en Crucial Markets, VG Live / SiFi y "
        "la calculadora del 1%) para avanzar a tu ritmo.\n\n"
        "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti.\n"
        f"{DISCLAIMER_SHORT}"
    )
    _assert_clean_spanish(text)
    return {
        "kind": "followup_24h",
        "step": "followup_24h",
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Guía de 3 pasos (/empieza)", "url": EMPIEZA_FOLLOWUP_URL}],
                [{"text": "Abrir Crucial Markets", "url": CRUCIAL_FOLLOWUP_URL}],
                [{"text": "VG Live / SiFi (Whop)", "url": VGLIVE_FOLLOWUP_URL}],
                [{"text": "Calculadora 1%", "url": CALC_FOLLOWUP_URL}],
            ]
        },
    }


def process_due_followups(
    token: str | None = None,
    *,
    now: datetime | None = None,
    db_path: str | Path | None = None,
    dry_run: bool = False,
    limit: int = 20,
) -> int:
    """Send due 24h follow-ups once to private users who started the bot. Returns count sent."""
    base = now or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    now_iso = base.isoformat()
    target_db = resolve_events_db_path(db_path)
    conn = _connect_events_db(target_db)
    sent = 0
    try:
        rows = conn.execute(
            """
            SELECT chat_id, started_at, due_at
            FROM start_followups
            WHERE sent_at IS NULL AND due_at <= ?
            ORDER BY due_at ASC
            LIMIT ?
            """,
            (now_iso, max(1, int(limit))),
        ).fetchall()
        if not rows:
            return 0
        payload = build_followup_24h_message()
        for row in rows:
            cid = int(row["chat_id"])
            if dry_run:
                sent += 1
                continue
            try:
                send_payload(cid, payload, token=token)
                conn.execute(
                    "UPDATE start_followups SET sent_at = ?, last_error = NULL WHERE chat_id = ?",
                    (now_iso, cid),
                )
                conn.commit()
                _record_funnel_event("FOLLOWUP_24H", cid, source="followup_24h", event_type="followup", db_path=target_db)
                sent += 1
            except urllib.error.HTTPError as exc:
                err_msg = f"HTTP {exc.code}"
                if exc.code in (400, 403):
                    conn.execute(
                        "UPDATE start_followups SET sent_at = ?, last_error = ? WHERE chat_id = ?",
                        (f"blocked:{now_iso}", err_msg, cid),
                    )
                else:
                    conn.execute(
                        "UPDATE start_followups SET last_error = ? WHERE chat_id = ?",
                        (err_msg, cid),
                    )
                conn.commit()
            except Exception as exc:
                conn.execute(
                    "UPDATE start_followups SET last_error = ? WHERE chat_id = ?",
                    (str(exc)[:200], cid),
                )
                conn.commit()
        return sent
    finally:
        conn.close()


def build_keyword_reply(keyword: str) -> dict[str, Any]:
    """Build a calm, compliant reply delivering the free resource first, then Crucial Markets & VG."""
    kw = KEYWORD_ALIASES.get((keyword or "").strip().lower(), (keyword or "RIESGO").strip().upper())
    if kw == "RIESGO":
        text = (
            "Aquí tienes la calculadora gratuita del 1% de riesgo para SPX, NAS100 y US30:\n"
            f"{CALC_ES}\n\n"
            "Cómo usarla antes de las 9:30 NY: ingresa tu balance, fija 1% máximo y calcula tu lote "
            "antes de hacer clic.\n\n"
            "Cuando quieras profundizar con calma (sin prisa y empezando en demo):\n"
            f"• Vector Games (sesiones en vivo con Coach Zuri): {VG_FUNNEL_URL}\n"
            f"• Crucial Markets (broker con riesgo controlado): {CRUCIAL_URL}\n"
            f"• Canal diario: {CHANNEL_URL}\n\n"
            f"{AFFILIATE_DISCLOSURE_ES}\n"
            f"{DISCLAIMER_SHORT}"
        )
    elif kw == "CALCULADORA":
        text = (
            "Aquí tienes la calculadora gratuita del 1% y el acceso directo al canal diario:\n"
            f"• Calculadora 1%: {CALC_ES}\n"
            f"• Canal Telegram: {CHANNEL_URL}\n\n"
            "Si además quieres revisar las herramientas que usamos en la apertura de Nueva York "
            "(siempre con gestión de riesgo y sin promesas):\n"
            f"• Vector Games: {VG_FUNNEL_URL}\n"
            f"• Crucial Markets: {CRUCIAL_URL}\n\n"
            f"{AFFILIATE_DISCLOSURE_ES}\n"
            f"{DISCLAIMER_SHORT}"
        )
    elif kw == "VG":
        text = (
            "Vector Games — sesiones en vivo de apertura 9:30 NY con Coach Zuri:\n"
            f"{VG_FUNNEL_URL}\n\n"
            "Antes de entrar, te recomiendo empezar con la calculadora gratuita del 1% y practicar "
            "el control de riesgo en demo:\n"
            f"• Calculadora 1% gratis: {CALC_ES}\n"
            f"• Crucial Markets (cuenta con riesgo controlado): {CRUCIAL_URL}\n\n"
            f"{AFFILIATE_DISCLOSURE_ES}\n"
            f"{DISCLAIMER_SHORT}"
        )
    else:  # CRUCIAL
        text = (
            "Crucial Markets — cómo empezar con riesgo controlado (máximo 1% por operación):\n"
            f"{CRUCIAL_URL}\n\n"
            "Te recomiendo abrir primero en demo, calcular cada lote con la calculadora gratuita "
            "y seguir el análisis educativo en vivo:\n"
            f"• Calculadora 1% gratis: {CALC_ES}\n"
            f"• Vector Games (sesiones en vivo): {VG_FUNNEL_URL}\n\n"
            f"{AFFILIATE_DISCLOSURE_ES}\n"
            f"{DISCLAIMER_SHORT}"
        )
    _assert_clean_spanish(text)
    return {
        "kind": "keyword",
        "step": f"kw_{kw.lower()}",
        "keyword": kw,
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Calculadora 1% gratis", "url": CALC_ES}],
                [{"text": "Vector Games (VG)", "url": VG_FUNNEL_URL}],
                [{"text": "Crucial Markets", "url": CRUCIAL_URL}],
                [{"text": "Canal @mercado930", "url": CHANNEL_URL}],
            ]
        },
    }


def _maybe_record_click(slug: str, src: str, hook_id: str = "", video_id: str = "") -> None:
    try:
        clicks.record_click(slug, src, hook_id=hook_id, video_id=video_id)
    except Exception:
        pass


def route_update(update: dict[str, Any]) -> dict[str, Any] | None:
    """Return a planned reply for a Telegram update, or None if ignored."""
    if not isinstance(update, dict):
        return None
    callback = update.get("callback_query")
    if isinstance(callback, dict):
        data = str(callback.get("data") or "").strip()
        message = callback.get("message") or {}
        chat = (message.get("chat") or {}) if isinstance(message, dict) else {}
        chat_id = chat.get("id")
        from_user = callback.get("from") or {}
        user_id = from_user.get("id") if isinstance(from_user, dict) else None
        chat_type = str(chat.get("type") or "")
        if data.startswith("clk:"):
            slug = data.split(":", 1)[1].strip()
            dest = clicks.resolve_destination(slug)
            if dest and chat_id is not None:
                _maybe_record_click(slug, src="telegram_callback")
                payload = {
                    "kind": "callback",
                    "step": "clk",
                    "chat_id": user_id or chat_id,
                    "callback_query_id": callback.get("id"),
                    "text": f"Enlace educativo:\n{dest}\n\n{DISCLAIMER_SHORT}",
                    "reply_markup": {"inline_keyboard": [[{"text": "Abrir enlace", "url": dest}]]},
                }
                return payload
            return None
        lot_payload = parse_lot_callback(data)
        if lot_payload and chat_id is not None:
            target = chat_id
            if chat_type == "channel" and user_id is not None:
                target = user_id
            lot_payload["chat_id"] = target
            lot_payload["callback_query_id"] = callback.get("id")
            lot_payload["kind"] = "callback"
            return lot_payload
        if data in CALLBACK_STEPS and chat_id is not None:
            payload = build_step(data)
            payload["chat_id"] = chat_id
            payload["callback_query_id"] = callback.get("id")
            payload["kind"] = "callback"
            return payload
        return None
    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        return None
    chat_id = (message.get("chat") or {}).get("id")
    if chat_id is None:
        return None
    text = message.get("text")
    funnel_kw = extract_funnel_keyword(text)
    if funnel_kw:
        chat_type = str((message.get("chat") or {}).get("type") or "private")
        _record_funnel_event(funnel_kw, (message.get("from") or {}).get("id") or chat_id, source="start_or_keyword", event_type="keyword")
        if extract_start_command(text):
            schedule_start_followup(chat_id, chat_type=chat_type)
        payload = build_keyword_reply(funnel_kw)
        payload["chat_id"] = chat_id
        return payload
    checklist_payload = checklist.route_checklist_update(update)
    if checklist_payload:
        return checklist_payload
    if extract_start_command(text):
        chat_type = str((message.get("chat") or {}).get("type") or "private")
        _record_funnel_event("START", (message.get("from") or {}).get("id") or chat_id, source="start", event_type="command")
        schedule_start_followup(chat_id, chat_type=chat_type)
        payload = build_step("step_1")
        payload["chat_id"] = chat_id
        payload["kind"] = "start"
        return payload
    if extract_lotaje_command(text):
        sender_id = (message.get("from") or {}).get("id") or chat_id
        _record_funnel_event("LOTAJE", sender_id, source="command", event_type="command")
        parsed = parse_lotaje_args(text)
        if not parsed or parsed.get("mode") == "interactive":
            payload = lotaje_balance_message()
        elif parsed.get("mode") == "error":
            payload = {
                "kind": "lotaje",
                "step": "lotaje",
                "text": lotaje_usage_text(),
                "reply_markup": {"inline_keyboard": [[{"text": "Empezar /lotaje", "callback_data": "lotaje"}]]},
            }
        else:
            payload = {
                "kind": "lotaje",
                "step": "lotaje",
                "text": format_lotaje_result(parsed),
                "reply_markup": lotaje_result_markup(),
                "result": parsed,
            }
        payload["chat_id"] = chat_id
        payload["kind"] = payload.get("kind") or "lotaje"
        return payload
    return None


def telegram_api(method: str, payload: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    tok = (token or bot_token()).strip()
    if not tok:
        raise RuntimeError(f"{TOKEN_ENV} is not set")
    url = f"{API_ROOT}/bot{tok}/{method}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"Telegram {method} failed: {detail}") from exc
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} error: {data}")
    return data


def send_payload(chat_id: int | str, payload: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "chat_id": chat_id,
        "text": payload["text"],
        "disable_web_page_preview": True,
    }
    if payload.get("reply_markup"):
        body["reply_markup"] = payload["reply_markup"]
    return telegram_api("sendMessage", body, token=token)


def send_step(chat_id: int | str, step: str, token: str | None = None) -> dict[str, Any]:
    payload = build_step(step)
    return send_payload(chat_id, payload, token=token)


def handle_update(update: dict[str, Any], token: str | None = None, dry_run: bool = False) -> dict[str, Any] | None:
    referral_result = referrals.handle(update, token=token, dry_run=dry_run)
    if referral_result is not None:
        return referral_result
    planned = route_update(update)
    if not planned:
        return None
    if dry_run:
        return planned
    if planned.get("callback_query_id"):
        try:
            telegram_api(
                "answerCallbackQuery",
                {"callback_query_id": planned["callback_query_id"]},
                token=token,
            )
        except Exception:
            pass
    send_payload(planned["chat_id"], planned, token=token)
    return planned


def get_updates(offset: int | None, token: str, timeout: int = 25) -> list[dict[str, Any]]:
    params = {"timeout": timeout, "allowed_updates": json.dumps(["message", "callback_query", "chat_member"])}
    if offset is not None:
        params["offset"] = offset
    url = f"{API_ROOT}/bot{token}/getUpdates?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, method="GET", headers={"Connection": "close"})
    with urllib.request.urlopen(req, timeout=timeout + 15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError(f"getUpdates error: {data}")
    result = data.get("result") or []
    return result if isinstance(result, list) else []


def _is_connection_reset(exc: BaseException) -> bool:
    if isinstance(exc, ConnectionResetError):
        return True
    reason = getattr(exc, "reason", None)
    if isinstance(reason, ConnectionResetError):
        return True
    if getattr(reason, "errno", None) == errno.ECONNRESET:
        return True
    if getattr(exc, "errno", None) == errno.ECONNRESET:
        return True
    msg = str(exc).lower()
    return "errno 104" in msg or "connection reset by peer" in msg or "remotedisconnected" in msg


def poll_backoff_seconds(consecutive_errors: int, *, reset_error: bool = False) -> float:
    base = 2.0 if reset_error else 3.0
    exp = min(max(1, int(consecutive_errors)), 5)
    return min(60.0, base * (2 ** (exp - 1)))


def poll_forever(token: str, once: bool = False) -> int:
    try:
        with referrals.db():
            pass
    except Exception as exc:
        print(f"referral db error: {referrals.safe_error(exc, token)}", file=sys.stderr)
    offset = None
    last_drip = 0.0
    consecutive_errors = 0
    while True:
        now_mono = time.monotonic()
        if now_mono - last_drip >= checklist.DRIP_INTERVAL_S or last_drip == 0.0:
            try:
                checklist.run_drip(sender=lambda chat_id, payload: send_payload(chat_id, payload, token=token))
                process_due_followups(token=token)
                referrals.retry_pending(token=token)
            except Exception as exc:
                print(f"drip error: {exc}", file=sys.stderr)
            last_drip = now_mono
        try:
            updates = get_updates(offset, token, timeout=1 if once else 25)
            consecutive_errors = 0
        except Exception as exc:
            consecutive_errors += 1
            is_reset = _is_connection_reset(exc)
            wait_s = poll_backoff_seconds(consecutive_errors, reset_error=is_reset)
            tag = "poll reset (Errno 104)" if is_reset else "poll error"
            print(f"{tag}: {exc} (backoff {wait_s:.0f}s, attempt {consecutive_errors})", file=sys.stderr)
            if once:
                return 1
            time.sleep(wait_s)
            continue
        for update in updates:
            uid = update.get("update_id")
            if isinstance(uid, int):
                offset = uid + 1
            try:
                handle_update(update, token=token, dry_run=False)
            except Exception as exc:
                print(f"handle error: {exc}", file=sys.stderr)
        if once:
            return 0


def dry_run_print() -> None:
    for key in CALLBACK_STEPS:
        step = build_step(key)
        print(f"=== {key} ===")
        print(step["text"])
        print(json.dumps(step["reply_markup"], ensure_ascii=False, indent=2))
        print()
    sample = calculate_lotaje(5000, 20, "SPX", 1)
    print("=== /lotaje 5000 20 SPX ===")
    print(format_lotaje_result(sample))
    print(json.dumps(lotaje_result_markup(), ensure_ascii=False, indent=2))
    print()
    flow = lotaje_balance_message()
    print("=== /lotaje ===")
    print(flow["text"])
    print(json.dumps(flow["reply_markup"], ensure_ascii=False, indent=2))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Mercado 930 Telegram welcome funnel")
    parser.add_argument("--dry-run", action="store_true", help="Print the 3 steps and exit")
    parser.add_argument("--once", action="store_true", help="Process pending updates once")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.dry_run:
        dry_run_print()
        return 0
    token = bot_token()
    if not token:
        print(f"{TOKEN_ENV} missing", file=sys.stderr)
        return 2
    return poll_forever(token, once=args.once)


if __name__ == "__main__":
    sys.exit(main())
