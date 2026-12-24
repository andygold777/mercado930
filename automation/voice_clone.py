#!/usr/bin/env python3
"""Plug-and-play TTS adapter + dynamic daily Beat 1 builder.

ElevenLabs is used when ELEVENLABS_API_KEY and the matching voice id are set.
Otherwise the adapter falls back to the male Edge voices:
  ES  es-MX-JorgeNeural
  EN  en-US-AndrewNeural
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

VOICE_ES = "es-MX-JorgeNeural"
VOICE_EN = "en-US-AndrewNeural"
ELEVEN_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"

CHANNEL_VG_COACH_ES = "vg_coach_es"
CHANNEL_MERCADO930_ES = "mercado930_es"
CHANNEL_ANDREW_EN = "andrew_en"

VG_MARKERS = re.compile(r"\b(vg|coach(?:\s+zuri)?|vector games|atm)\b", re.IGNORECASE)
EN_STOP = re.compile(
    r"\b(the|you|your|this|that|with|from|have|which|because|they|their|educational only)\b",
    re.IGNORECASE,
)
ES_STOP = re.compile(
    r"\b(el|la|los|las|para|antes|después|riesgo|apertura|solo educativo)\b",
    re.IGNORECASE,
)
BANNED = re.compile(r"\b(guild|quest|raid|gremio|en bio)\b", re.IGNORECASE)


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def normalize_lang(lang: str | None) -> str:
    value = (lang or "es").strip().lower()
    return "en" if value in ("en", "eng", "english") else "es"


def normalize_channel(channel: str | None, lang: str | None = None) -> str:
    raw = (channel or "").strip().lower().lstrip("@")
    if raw in (CHANNEL_ANDREW_EN, "andrewtradesdaily", "en"):
        return CHANNEL_ANDREW_EN
    if raw in (CHANNEL_VG_COACH_ES, "vg", "coach"):
        return CHANNEL_VG_COACH_ES
    if raw in (CHANNEL_MERCADO930_ES, "mercado930", "es"):
        return CHANNEL_MERCADO930_ES
    return CHANNEL_ANDREW_EN if normalize_lang(lang) == "en" else CHANNEL_MERCADO930_ES


def fallback_voice(lang: str) -> str:
    return VOICE_EN if normalize_lang(lang) == "en" else VOICE_ES


def elevenlabs_voice_id(lang: str) -> str:
    if normalize_lang(lang) == "en":
        return _env("ELEVENLABS_VOICE_ID_EN")
    return _env("ELEVENLABS_VOICE_ID_ES")


def elevenlabs_configured(lang: str) -> bool:
    return bool(_env("ELEVENLABS_API_KEY") and elevenlabs_voice_id(lang))


def resolve_tts_engine(lang: str) -> dict[str, Any]:
    lang_key = normalize_lang(lang)
    if elevenlabs_configured(lang_key):
        return {
            "engine": "elevenlabs",
            "voice": elevenlabs_voice_id(lang_key),
            "fallback": False,
            "lang": lang_key,
        }
    return {
        "engine": "edge-tts",
        "voice": fallback_voice(lang_key),
        "fallback": True,
        "lang": lang_key,
    }


def _elevenlabs_tts(text: str, lang: str, out_mp3: Path) -> Path:
    voice_id = elevenlabs_voice_id(lang)
    url = ELEVEN_URL.format(voice_id=voice_id) + "?output_format=mp3_44100_128"
    body = json.dumps({
        "text": text,
        "model_id": "eleven_multilingual_v2",
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "xi-api-key": _env("ELEVENLABS_API_KEY"),
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            audio = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"ElevenLabs TTS failed: {detail[:400]}") from exc
    if not audio:
        raise RuntimeError("ElevenLabs TTS returned empty audio")
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(audio)
    return out_mp3


async def _edge_tts(text: str, voice: str, out_mp3: Path) -> Path:
    import edge_tts

    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(out_mp3))
    return out_mp3


def synthesize_speech(text: str, lang: str, out_mp3: str | Path) -> dict[str, Any]:
    """Write speech to out_mp3. ElevenLabs first, Edge male voices as fallback."""
    dest = Path(out_mp3)
    plan = resolve_tts_engine(lang)
    spoken = (text or "").strip()
    if not spoken:
        raise ValueError("empty TTS text")
    if plan["engine"] == "elevenlabs":
        try:
            _elevenlabs_tts(spoken, plan["lang"], dest)
            plan["path"] = str(dest)
            return plan
        except Exception as exc:
            plan = {
                "engine": "edge-tts",
                "voice": fallback_voice(plan["lang"]),
                "fallback": True,
                "lang": plan["lang"],
                "elevenlabs_error": str(exc),
            }
    asyncio.run(_edge_tts(spoken, plan["voice"], dest))
    plan["path"] = str(dest)
    return plan


def _session_get(session: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = session.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _clean_move(raw: str) -> str:
    text = re.sub(r"\s+", " ", raw or "").strip()
    return text[:80]


def _assert_channel_copy(text: str, lang: str, channel: str) -> None:
    if BANNED.search(text or ""):
        raise ValueError(f"banned copy in Beat 1: {BANNED.search(text).group(0)}")
    if "en bio" in (text or "").lower():
        raise ValueError("Spanish Beat 1 must never say en bio")
    if channel == CHANNEL_MERCADO930_ES and VG_MARKERS.search(text or ""):
        raise ValueError("mercado930_es Beat 1 must not mention VG, ATM, or Coach")
    if lang == "es" and EN_STOP.search(text or ""):
        raise ValueError(f"English leak in Spanish Beat 1: {EN_STOP.search(text).group(0)}")
    if lang == "en" and ES_STOP.search(text or "") and not re.search(r"\b(SPX|NAS100|US30)\b", text or ""):
        # Allow tickers; reject Spanish function words.
        if ES_STOP.search(text or ""):
            raise ValueError(f"Spanish leak in English Beat 1: {ES_STOP.search(text).group(0)}")


def fallback_beat1(lang: str, channel: str) -> str:
    if lang == "en" or channel == CHANNEL_ANDREW_EN:
        return "Nine thirty New York. Lock the one percent risk rule before you click. Educational only."
    if channel == CHANNEL_VG_COACH_ES:
        return (
            "Nueve y treinta en Nueva York. Confirma el mapa con calma antes de entrar. "
            "Solo educativo."
        )
    return (
        "Nueve y treinta en Nueva York. Marca el 1% de riesgo antes de entrar. "
        "Solo educativo."
    )


def build_dynamic_daily_hook(session_data: dict[str, Any] | None, lang: str, channel: str) -> str:
    """Crisp Beat 1 line from today's extracted move / news / ATM-VG update."""
    session = session_data if isinstance(session_data, dict) else {}
    lang_key = normalize_lang(lang)
    channel_key = normalize_channel(channel, lang_key)
    if lang_key == "en":
        channel_key = CHANNEL_ANDREW_EN
    elif channel_key == CHANNEL_ANDREW_EN:
        lang_key = "en"

    move = _clean_move(_session_get(
        session, "market_move", "move", "spx_move", "headline_move", "change", "session_move",
    ))
    news = _clean_move(_session_get(
        session, "news", "macro_news", "announcement", "event", "news_headline",
    ))
    tool = _clean_move(_session_get(
        session, "tool_update", "atm_vg_update", "vg_update", "atm_update", "tool",
    ))
    ticker = _clean_move(_session_get(session, "ticker", "asset", "symbol")) or "SPX"

    line = ""
    if lang_key == "en":
        if move:
            line = f"{ticker} just printed {move} into the nine thirty New York open. Educational only."
        elif news:
            line = f"Nine thirty New York, and {news} is the print on the calendar. Educational only."
        elif tool and channel_key != CHANNEL_MERCADO930_ES:
            line = f"Nine thirty New York. Today's class flagged a {tool} update. Educational only."
        else:
            line = fallback_beat1("en", CHANNEL_ANDREW_EN)
    else:
        if move:
            line = (
                f"{ticker} marcó {move} hacia la apertura de las 9:30 NY. "
                "Solo educativo."
            )
        elif news:
            line = (
                f"A las 9:30 NY el dato del día es {news}. "
                "Solo educativo."
            )
        elif tool and channel_key == CHANNEL_VG_COACH_ES:
            line = (
                f"En la clase de hoy quedó una actualización de {tool}. "
                "Confirma antes de las 9:30 NY. Solo educativo."
            )
        else:
            line = fallback_beat1("es", channel_key)

    # mercado930_es never carries VG/Coach/ATM tool language, even if session_data has it.
    if channel_key == CHANNEL_MERCADO930_ES and VG_MARKERS.search(line):
        line = fallback_beat1("es", CHANNEL_MERCADO930_ES)

    _assert_channel_copy(line, lang_key, channel_key)
    return line


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Voice clone adapter + dynamic Beat 1")
    parser.add_argument("--text", default="")
    parser.add_argument("--lang", default="es", choices=("es", "en"))
    parser.add_argument("--channel", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--session-json", default="")
    parser.add_argument("--print-engine", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.print_engine:
        print(json.dumps(resolve_tts_engine(args.lang), indent=2))
        return 0
    if args.session_json:
        session = json.loads(Path(args.session_json).read_text(encoding="utf-8"))
        print(build_dynamic_daily_hook(session, args.lang, args.channel or args.lang))
        return 0
    if args.text and args.out:
        print(json.dumps(synthesize_speech(args.text, args.lang, args.out), indent=2))
        return 0
    print(json.dumps(resolve_tts_engine(args.lang), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
