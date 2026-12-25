#!/usr/bin/env python3
"""SQLite-backed 3-day educational checklist drip for @mercado930_bot.

Enrollment:
  /start calc_es_<risk_bucket>
  /start calc_en_<risk_bucket>
  /checklist

Steps:
  Day 0  — 9:30 NY pre-market checklist + tracked Vector Games link
  +24h   — 1% risk sizing and stop-loss discipline + tracked Crucial Markets link
  +72h   — Coach Zuri discipline spotlight + tracked Vector Games link

/stop opts the chat out. step_sent is persisted so restarts never duplicate.
"""
from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
import sys

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import click_tracker as clicks  # noqa: E402

DEFAULT_PROD_DB = Path("/var/lib/mercado930/funnel.sqlite3")
DEFAULT_LOCAL_DB = HERE / "cache" / "funnel.sqlite3"
DRIP_INTERVAL_S = 15 * 60
STEP1_DELAY = timedelta(hours=24)
STEP2_DELAY = timedelta(hours=72)

WHOP_URL = "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera"
CRUCIAL_URL = "https://dashboard.crucialmarkets.com/r/401491"
BOT_URL = "https://t.me/mercado930_bot"
CHANNEL_URL = "https://t.me/mercado930"

DISCLAIMER_ES = "Solo educativo."
DISCLAIMER_EN = "Educational only."

START_RE = re.compile(
    r"^/start(?:@\w+)?(?:\s+(calc_(es|en)_([A-Za-z0-9_]+)))?\s*$",
    re.I,
)
CHECKLIST_RE = re.compile(r"^/checklist(?:@\w+)?\s*$", re.I)
STOP_RE = re.compile(r"^/stop(?:@\w+)?\s*$", re.I)
BUCKET_RE = re.compile(r"^[0-9]+(?:_[0-9]+)?pct$")

BANNED = ("guild", "quest", "raid", "gremio", "en bio")


def _now(now: datetime | None = None) -> datetime:
    stamp = now or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def resolve_funnel_db_path(override: str | Path | None = None) -> Path:
    if override:
        return Path(override)
    env = (os.environ.get("FUNNEL_DB_PATH") or "").strip()
    if env:
        return Path(env)
    click = (os.environ.get("CLICK_DB_PATH") or "").strip()
    if click:
        return Path(click).expanduser().resolve().parent / "funnel.sqlite3"
    prod_parent = DEFAULT_PROD_DB.parent
    if prod_parent.exists() and os.access(prod_parent, os.W_OK):
        return DEFAULT_PROD_DB
    return DEFAULT_LOCAL_DB


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS funnel_enrollments (
            chat_id TEXT PRIMARY KEY,
            lang TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            risk_bucket TEXT NOT NULL DEFAULT '1pct',
            enrolled_at TEXT NOT NULL,
            step_sent INTEGER NOT NULL DEFAULT -1,
            opted_out INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def _assert_copy(text: str, lang: str) -> None:
    low = (text or "").lower()
    for bad in BANNED:
        if bad in low:
            raise ValueError(f"banned copy in checklist funnel: {bad}")
    if "garantiz" in low and "no garantiza" not in low:
        raise ValueError("profit-guarantee wording is not allowed")
    if lang == "es":
        if DISCLAIMER_EN.lower() in low:
            raise ValueError("English disclaimer leaked into Spanish copy")
        if "educational only" in low:
            raise ValueError("English leak in Spanish copy")
    else:
        if "solo educativo" in low:
            raise ValueError("Spanish leak in English copy")


def risk_bucket_from_pct(pct: float | int | str | None) -> str:
    try:
        n = float(pct)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        n = 1.0
    if n <= 0:
        n = 1.0
    raw = f"{round(n * 100) / 100:g}"
    if "." in raw:
        raw = raw.replace(".", "_")
    return f"{raw}pct"


def parse_start_payload(text: str | None) -> dict[str, str] | None:
    raw = (text or "").strip()
    match = START_RE.match(raw)
    if not match:
        return None
    payload = match.group(1) or ""
    if not payload:
        return {"kind": "start_plain"}
    lang = (match.group(2) or "es").lower()
    bucket = (match.group(3) or "1pct").lower()
    if not BUCKET_RE.match(bucket):
        bucket = "1pct"
    return {
        "kind": "calc",
        "lang": "en" if lang == "en" else "es",
        "risk_bucket": bucket,
        "source": f"calc_{lang}_{bucket}",
    }


def is_checklist_command(text: str | None) -> bool:
    return bool(CHECKLIST_RE.match((text or "").strip()))


def is_stop_command(text: str | None) -> bool:
    return bool(STOP_RE.match((text or "").strip()))


def tracked_links(lang: str, source: str) -> dict[str, str]:
    medium = source or "checklist"
    return {
        "vg": clicks.tracked_url("vg", src=medium, utm_medium=medium, utm_content=source or "checklist"),
        "cm": clicks.tracked_url("cm", src=medium, utm_medium=medium, utm_content=source or "checklist"),
        "calc": clicks.tracked_url(
            "calc_en" if lang == "en" else "calc_es",
            src=medium,
            utm_medium=medium,
            utm_content=source or "checklist",
        ),
    }


def step_message(step: int, lang: str, source: str = "", risk_bucket: str = "1pct") -> dict[str, Any]:
    lang = "en" if lang == "en" else "es"
    links = tracked_links(lang, source or f"calc_{lang}_{risk_bucket}")
    if lang == "es":
        if step <= 0:
            text = (
                "Checklist 9:30 NY · pre-mercado\n\n"
                "1. Marca máximo y mínimo de la preapertura.\n"
                "2. Espera la vela de las 9:30 NY. No persigas el primer impulso.\n"
                "3. Confirma SPX con NAS100 y US30.\n"
                "4. Define el stop antes del lotaje. Riesgo de referencia: 1% del capital real.\n"
                "5. Si ATM o VG no acompañan, no hay entrada educativa que revisar.\n\n"
                f"Riesgo elegido en la calculadora: {risk_bucket.replace('_', '.').replace('pct', '%')}.\n"
                f"Herramientas Vector Games:\n{links['vg']}\n\n"
                f"{DISCLAIMER_ES}\n"
                "Para dejar de recibir estos mensajes, envía /stop."
            )
        elif step == 1:
            text = (
                "Guía de tamaño al 1% y disciplina de stop\n\n"
                "El stop se marca primero. El lotaje sale después, para que la pérdida "
                "en el stop no supere el 1% del capital real.\n"
                "Si el lotaje queda bajo el mínimo, se reduce el stop o se omite el escenario.\n"
                "Más poder de compra no es más presupuesto de riesgo.\n\n"
                f"Calculadora:\n{links['calc']}\n"
                f"Crucial Markets:\n{links['cm']}\n\n"
                f"{DISCLAIMER_ES}\n"
                "Para dejar de recibir estos mensajes, envía /stop."
            )
        else:
            text = (
                "Coach Zuri · disciplina de la apertura\n\n"
                "La sesión de las 9:30 NY se estudia como rutina: mapa, confirmación y tamaño. "
                "El Coach Zuri insiste en esperar el cierre de la vela y en no mover el stop "
                "después de entrar.\n"
                "La disciplina se practica en demo antes de arriesgar capital.\n\n"
                f"Vector Games:\n{links['vg']}\n"
                f"Canal:\n{CHANNEL_URL}\n\n"
                f"{DISCLAIMER_ES}\n"
                "Para dejar de recibir estos mensajes, envía /stop."
            )
    else:
        if step <= 0:
            text = (
                "9:30 NY pre-market checklist\n\n"
                "1. Mark the pre-market high and low.\n"
                "2. Wait for the 9:30 NY candle. Do not chase the first impulse.\n"
                "3. Confirm SPX with NAS100 and US30.\n"
                "4. Set the stop before the lot size. Reference risk: 1% of real equity.\n"
                "5. If ATM or VG do not confirm, there is no educational entry to review.\n\n"
                f"Risk selected on the calculator: {risk_bucket.replace('_', '.').replace('pct', '%')}.\n"
                f"Vector Games tools:\n{links['vg']}\n\n"
                f"{DISCLAIMER_EN}\n"
                "To stop these messages, send /stop."
            )
        elif step == 1:
            text = (
                "1% risk sizing and stop-loss discipline\n\n"
                "Mark the stop first. Size the position after, so loss at the stop stays "
                "inside 1% of real equity.\n"
                "If the calculated size is below the minimum lot, tighten the stop or skip the setup.\n"
                "Extra buying power is not extra risk budget.\n\n"
                f"Calculator:\n{links['calc']}\n"
                f"Crucial Markets:\n{links['cm']}\n\n"
                f"{DISCLAIMER_EN}\n"
                "To stop these messages, send /stop."
            )
        else:
            text = (
                "Coach Zuri · open discipline\n\n"
                "The 9:30 NY session is studied as a routine: map, confirmation, and size. "
                "Coach Zuri stresses waiting for the candle close and leaving the stop in place.\n"
                "Practice the routine on a demo account before risking capital.\n\n"
                f"Vector Games:\n{links['vg']}\n"
                f"Channel:\n{CHANNEL_URL}\n\n"
                f"{DISCLAIMER_EN}\n"
                "To stop these messages, send /stop."
            )
    _assert_copy(text, lang)
    return {
        "kind": "checklist",
        "step": f"drip_{max(0, step)}",
        "text": text,
        "lang": lang,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Vector Games" if lang == "en" else "Vector Games", "url": links["vg"] if step != 1 else links["cm"]}],
            ]
        },
    }


def stop_confirmation(lang: str) -> str:
    if lang == "en":
        text = "You are opted out of the 9:30 NY checklist. Educational only."
    else:
        text = "Quedaste fuera del checklist 9:30 NY. Solo educativo."
    _assert_copy(text, "en" if lang == "en" else "es")
    return text


def already_enrolled_text(lang: str) -> str:
    if lang == "en":
        text = "You are already on the 9:30 NY checklist. Educational only. Send /stop to opt out."
    else:
        text = "Ya estás en el checklist 9:30 NY. Solo educativo. Envía /stop para salir."
    _assert_copy(text, "en" if lang == "en" else "es")
    return text


def get_enrollment(chat_id: int | str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    path = resolve_funnel_db_path(db_path)
    if not path.exists():
        return None
    conn = _connect(path)
    try:
        row = conn.execute(
            "SELECT chat_id, lang, source, risk_bucket, enrolled_at, step_sent, opted_out, updated_at "
            "FROM funnel_enrollments WHERE chat_id = ?",
            (str(chat_id),),
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def enroll_chat(
    chat_id: int | str,
    *,
    lang: str = "es",
    source: str = "",
    risk_bucket: str = "1pct",
    db_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Insert or refresh an enrollment. Idempotent for an active chat."""
    path = resolve_funnel_db_path(db_path)
    stamp = _now(now).isoformat()
    lang = "en" if lang == "en" else "es"
    bucket = risk_bucket if BUCKET_RE.match(risk_bucket or "") else "1pct"
    src = (source or f"calc_{lang}_{bucket}")[:120]
    conn = _connect(path)
    try:
        existing = conn.execute(
            "SELECT chat_id, lang, source, risk_bucket, enrolled_at, step_sent, opted_out "
            "FROM funnel_enrollments WHERE chat_id = ?",
            (str(chat_id),),
        ).fetchone()
        if existing and int(existing["opted_out"] or 0) == 0:
            row = dict(existing)
            row["created"] = False
            row["resent_step0"] = False
            return row
        if existing:
            conn.execute(
                """
                UPDATE funnel_enrollments
                SET lang = ?, source = ?, risk_bucket = ?, enrolled_at = ?,
                    step_sent = -1, opted_out = 0, updated_at = ?
                WHERE chat_id = ?
                """,
                (lang, src, bucket, stamp, stamp, str(chat_id)),
            )
        else:
            conn.execute(
                """
                INSERT INTO funnel_enrollments
                    (chat_id, lang, source, risk_bucket, enrolled_at, step_sent, opted_out, updated_at)
                VALUES (?, ?, ?, ?, ?, -1, 0, ?)
                """,
                (str(chat_id), lang, src, bucket, stamp, stamp),
            )
        conn.commit()
        row = conn.execute(
            "SELECT chat_id, lang, source, risk_bucket, enrolled_at, step_sent, opted_out, updated_at "
            "FROM funnel_enrollments WHERE chat_id = ?",
            (str(chat_id),),
        ).fetchone()
    finally:
        conn.close()
    out = dict(row)
    out["created"] = True
    out["resent_step0"] = True
    return out


def mark_step_sent(
    chat_id: int | str,
    step: int,
    db_path: str | Path | None = None,
    now: datetime | None = None,
) -> None:
    path = resolve_funnel_db_path(db_path)
    stamp = _now(now).isoformat()
    conn = _connect(path)
    try:
        conn.execute(
            "UPDATE funnel_enrollments SET step_sent = ?, updated_at = ? WHERE chat_id = ?",
            (int(step), stamp, str(chat_id)),
        )
        conn.commit()
    finally:
        conn.close()


def opt_out_chat(
    chat_id: int | str,
    db_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    path = resolve_funnel_db_path(db_path)
    stamp = _now(now).isoformat()
    conn = _connect(path)
    try:
        existing = conn.execute(
            "SELECT lang FROM funnel_enrollments WHERE chat_id = ?",
            (str(chat_id),),
        ).fetchone()
        lang = "es"
        if existing:
            lang = "en" if existing["lang"] == "en" else "es"
            conn.execute(
                "UPDATE funnel_enrollments SET opted_out = 1, updated_at = ? WHERE chat_id = ?",
                (stamp, str(chat_id)),
            )
        else:
            conn.execute(
                """
                INSERT INTO funnel_enrollments
                    (chat_id, lang, source, risk_bucket, enrolled_at, step_sent, opted_out, updated_at)
                VALUES (?, 'es', 'stop', '1pct', ?, -1, 1, ?)
                """,
                (str(chat_id), stamp, stamp),
            )
        conn.commit()
    finally:
        conn.close()
    return {"chat_id": str(chat_id), "lang": lang, "opted_out": 1, "text": stop_confirmation(lang)}


def _parse_enrolled_at(value: str) -> datetime:
    raw = (value or "").strip()
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def due_drip_messages(
    db_path: str | Path | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return pending step 1 / step 2 payloads. Does not mark them sent."""
    path = resolve_funnel_db_path(db_path)
    if not path.exists():
        return []
    current = _now(now)
    conn = _connect(path)
    try:
        rows = conn.execute(
            "SELECT chat_id, lang, source, risk_bucket, enrolled_at, step_sent, opted_out "
            "FROM funnel_enrollments WHERE opted_out = 0"
        ).fetchall()
    finally:
        conn.close()
    due: list[dict[str, Any]] = []
    for row in rows:
        enrolled = _parse_enrolled_at(str(row["enrolled_at"]))
        step_sent = int(row["step_sent"])
        lang = "en" if row["lang"] == "en" else "es"
        nxt = None
        # After downtime, send the next unsent step only. Step 2 waits for a later tick.
        if step_sent < 0:
            nxt = 0
        elif step_sent < 1 and current >= enrolled + STEP1_DELAY:
            nxt = 1
        elif step_sent == 1 and current >= enrolled + STEP2_DELAY:
            nxt = 2
        if nxt is None:
            continue
        payload = step_message(nxt, lang, source=str(row["source"] or ""), risk_bucket=str(row["risk_bucket"] or "1pct"))
        payload["chat_id"] = row["chat_id"]
        payload["drip_step"] = nxt
        due.append(payload)
    return due


def run_drip(
    *,
    db_path: str | Path | None = None,
    now: datetime | None = None,
    sender: Callable[[Any, dict[str, Any]], Any] | None = None,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Send due drip steps and persist step_sent. Safe to call from tests."""
    sent: list[dict[str, Any]] = []
    for payload in due_drip_messages(db_path=db_path, now=now):
        if not dry_run and sender is not None:
            sender(payload["chat_id"], payload)
        if not dry_run:
            mark_step_sent(payload["chat_id"], int(payload["drip_step"]), db_path=db_path, now=now)
        sent.append(payload)
    return sent


def route_checklist_update(
    update: dict[str, Any],
    *,
    db_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Handle /start calc_*, /checklist, and /stop. Return a planned reply or None."""
    if not isinstance(update, dict):
        return None
    message = update.get("message") or update.get("edited_message")
    if not isinstance(message, dict):
        return None
    chat_id = (message.get("chat") or {}).get("id")
    if chat_id is None:
        return None
    text = message.get("text")
    if is_stop_command(text):
        result = opt_out_chat(chat_id, db_path=db_path, now=now)
        return {
            "kind": "stop",
            "step": "stop",
            "chat_id": chat_id,
            "lang": result["lang"],
            "text": result["text"],
        }
    parsed = parse_start_payload(text)
    lang = "es"
    source = "checklist"
    bucket = "1pct"
    enroll = False
    if parsed and parsed.get("kind") == "calc":
        enroll = True
        lang = parsed["lang"]
        source = parsed["source"]
        bucket = parsed["risk_bucket"]
    elif is_checklist_command(text):
        enroll = True
        existing = get_enrollment(chat_id, db_path=db_path)
        if existing and int(existing.get("opted_out") or 0) == 0:
            lang = "en" if existing.get("lang") == "en" else "es"
        source = "checklist"
    if not enroll:
        return None
    row = enroll_chat(
        chat_id,
        lang=lang,
        source=source,
        risk_bucket=bucket,
        db_path=db_path,
        now=now,
    )
    try:
        step_sent = int(row.get("step_sent"))
    except (TypeError, ValueError):
        step_sent = -1
    if not row.get("created") and step_sent >= 0:
        return {
            "kind": "checklist",
            "step": "already",
            "chat_id": chat_id,
            "lang": row.get("lang") or lang,
            "text": already_enrolled_text("en" if row.get("lang") == "en" else "es"),
        }
    payload = step_message(0, lang, source=source, risk_bucket=bucket)
    payload["chat_id"] = chat_id
    payload["enrolled"] = True
    mark_step_sent(chat_id, 0, db_path=db_path, now=now)
    return payload
