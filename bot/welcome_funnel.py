#!/usr/bin/env python3
"""Mercado 930 Telegram /start 3-step welcome funnel.

Standalone long-poll bot. Standard library only (urllib). No heavy deps.

Usage:
  MERCADO930_BOT_TOKEN=... python3 bot/welcome_funnel.py
  python3 bot/welcome_funnel.py --dry-run          # print the 3 steps, send nothing
  python3 bot/welcome_funnel.py --once             # drain pending updates once, then exit

Callbacks: step_1, step_2, step_3
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

TOKEN_ENV = "MERCADO930_BOT_TOKEN"
API_ROOT = "https://api.telegram.org"

CALC_STEP1 = (
    "https://andygold777.github.io/mercado930/es/calculadora/"
    "?utm_source=telegram&utm_medium=welcome_bot&utm_campaign=step1_calc"
)
WHOP_URL = "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera"
CRUCIAL_URL = "https://dashboard.crucialmarkets.com/r/401491"
CHANNEL_URL = "https://t.me/mercado930"
CHANNEL_HANDLE = "@mercado930"

CALLBACK_STEPS = ("step_1", "step_2", "step_3")

DISCLAIMER_ES = "Solo educativo. No es asesoría financiera. Puedes perder capital."

BANNED_RE_WORDS = ("guild", "quest", "raid", "gremio", "en bio")


def bot_token() -> str:
    return (os.environ.get(TOKEN_ENV) or os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()


def _assert_clean_spanish(text: str) -> None:
    low = (text or "").lower()
    for bad in BANNED_RE_WORDS:
        if bad in low:
            raise ValueError(f"banned copy in welcome funnel: {bad}")
    if "garantiz" in low and "no garantiza" not in low and "sin garantía" not in low:
        raise ValueError("profit-guarantee wording is not allowed")


def step_1_message() -> dict[str, Any]:
    text = (
        "Bienvenido a Mercado 930.\n\n"
        "Paso 1 de 3 — Regla del 1%\n"
        "Antes de la apertura de las 9:30 NY, el riesgo máximo por operación es el 1% "
        "del capital real. El stop se define primero; el lotaje se calcula después.\n\n"
        "Abre la calculadora de lotaje y deja el riesgo en 1%.\n\n"
        f"{DISCLAIMER_ES}"
    )
    _assert_clean_spanish(text)
    return {
        "step": "step_1",
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Abrir calculadora 1%", "url": CALC_STEP1}],
                [{"text": "Siguiente: confirmar SPX", "callback_data": "step_2"}],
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


def extract_start_command(text: str | None) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    first = raw.split()[0]
    return first == "/start" or first.startswith("/start@")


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
    if extract_start_command(message.get("text")):
        payload = build_step("step_1")
        payload["chat_id"] = chat_id
        payload["kind"] = "start"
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


def send_step(chat_id: int | str, step: str, token: str | None = None) -> dict[str, Any]:
    payload = build_step(step)
    return telegram_api(
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": payload["text"],
            "reply_markup": payload["reply_markup"],
            "disable_web_page_preview": True,
        },
        token=token,
    )


def handle_update(update: dict[str, Any], token: str | None = None, dry_run: bool = False) -> dict[str, Any] | None:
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
    send_step(planned["chat_id"], planned["step"], token=token)
    return planned


def get_updates(offset: int | None, token: str, timeout: int = 25) -> list[dict[str, Any]]:
    params = {"timeout": timeout, "allowed_updates": json.dumps(["message", "callback_query"])}
    if offset is not None:
        params["offset"] = offset
    url = f"{API_ROOT}/bot{token}/getUpdates?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout + 15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError(f"getUpdates error: {data}")
    result = data.get("result") or []
    return result if isinstance(result, list) else []


def poll_forever(token: str, once: bool = False) -> int:
    offset = None
    while True:
        try:
            updates = get_updates(offset, token, timeout=1 if once else 25)
        except Exception as exc:
            print(f"poll error: {exc}", file=sys.stderr)
            if once:
                return 1
            time.sleep(3)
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
