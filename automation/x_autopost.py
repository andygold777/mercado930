#!/usr/bin/env python3
"""
Mercado 930 / Vector Games — automated X poster.

Generates a 1200×675 French Vintage Art Deco card with Pillow, rotates Spanish
copy across five game pillars, and publishes via X API v2 + OAuth 1.0a.
Zero paid APIs.

Usage:
  python3 automation/x_autopost.py --dry-run --slot morning
  python3 automation/x_autopost.py --scheduled
  python3 automation/x_autopost.py --slot midday
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from brand import (  # noqa: E402
    CALC_ES,
    CRUCIAL,
    DISCLAIMER_ES,
    EMERALD,
    GOLD,
    GOLD_BRIGHT,
    GOLD_DARK,
    IVORY,
    LOGO_PATH,
    NAVY,
    PAMM_RISK_ES,
    PARCHMENT,
    RADIUS_BADGE,
    RADIUS_CARD,
    SITE_ES,
    TAUPE,
    TELEGRAM,
    TERRACOTTA,
    WHOP,
    YOUTUBE,
    font,
)
from oauth1 import oauth1_header  # noqa: E402

ET = ZoneInfo("America/New_York")
W, H = 1200, 675
OUT_DIR = REPO / "output" / "x"
TRACKER_BASE = "https://207-246-95-46.sslip.io"
EMPIEZA = f"{TRACKER_BASE}/go/empieza?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost"
CALC_ES = f"{TRACKER_BASE}/go/calc_es?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost"
CRUCIAL = f"{TRACKER_BASE}/go/cm?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost"
WHOP = f"{TRACKER_BASE}/go/vg?src=x&utm_source=x&utm_medium=social&utm_campaign=x_autopost"

MEDIA_UPLOAD = "https://upload.twitter.com/1.1/media/upload.json"
TWEET_URL = "https://api.twitter.com/2/tweets"
URL_RE = re.compile(r"https?://[^\s]+")
BANNED_COPY_RE = re.compile(
    r"gremio|guild(?:\s*hall)?|quest(?:\s*log)?|\braid\b|weekend\s*raid",
    re.IGNORECASE,
)

SLOTS = ("morning", "midday", "evening", "weekend")
SLOT_CLOCK = {
    "morning": (8, 45, {0, 1, 2, 3, 4}),
    "midday": (13, 30, {0, 1, 2, 3, 4}),
    "evening": (18, 30, {0, 1, 2, 3, 4}),
    "weekend": (11, 0, {5}),
}
PILLARS = ("boss", "powerup", "afk", "shield", "recap")
WEEKDAY_PILLARS = ("boss", "powerup", "afk", "shield")

HIGHLIGHTS = {
    "boss": [
        "Lee el mapa de Nueva York",
        "US30 · NAS100 · oro en el tablero",
        "Espera la campana de las 9:30",
    ],
    "powerup": [
        "Depósito hasta $10,000",
        "Crédito 400% al instante",
        "Opera con 5× desde el día 1",
    ],
    "afk": [
        "Un gestor opera la cuenta PAMM",
        "~15%/mes aprox. · sin garantía",
        "Puedes perder capital",
    ],
    "shield": [
        "Riesgo máximo 1% por trade",
        "Calcula el lote exacto",
        "Playbook del Coach Zuri",
    ],
    "recap": [
        "Revisa el mapa de la semana",
        "¿Respetaste el Escudo 1%?",
        "Lunes: Nivel 9:30 otra vez",
    ],
}

PILLAR_META = {
    "boss": {
        "badge": "NIVEL 9:30",
        "kicker": "APERTURA NY",
    },
    "powerup": {
        "badge": "MODO 5×",
        "kicker": "CUENTA 400%",
    },
    "afk": {
        "badge": "PILOTO AUTOMÁTICO",
        "kicker": "PAMM  ·  ~15%/MES APROX.",
    },
    "shield": {
        "badge": "ESCUDO 1%",
        "kicker": "CALCULADORA DE LOTAJE",
    },
    "recap": {
        "badge": "COACH ZURI",
        "kicker": "PLAYBOOK  ·  VECTOR GAMES",
    },
}

# Deterministic copy variants. Keep every tweet ≤ 280 with t.co URL weighting.
COPY = {
    "boss": [
        {
            "headline": "La campana de las 9:30 abre el nivel",
            "sub": "US30 · NAS100 · oro · EUR/USD en el mapa",
            "tweet": (
                "NIVEL 9:30\n\n"
                "El mapa de apertura ya está listo.\n"
                "US30, NAS100, oro y EUR/USD.\n\n"
                "Léelo antes de entrar:\n"
                f"{EMPIEZA}"
            ),
        },
        {
            "headline": "Primero el mapa. Después el click.",
            "sub": "Pre-market NY · niveles · noticias USD",
            "tweet": (
                "NIVEL 9:30 · APERTURA NY\n\n"
                "Primero el mapa. Después el click.\n"
                "Niveles y noticias USD en @mercado930.\n\n"
                f"{EMPIEZA}\n"
                "Disciplina primero."
            ),
        },
        {
            "headline": "No entres a ciegas al primer spike",
            "sub": "Espera confirmación en la apertura de NY",
            "tweet": (
                "NIVEL 9:30 cargando.\n\n"
                "La apertura de NY empieza en la campana.\n"
                "Espera confirmación. Cuida el 1%.\n\n"
                f"Mapa: {EMPIEZA}"
            ),
        },
        {
            "headline": "Marca niveles. Deja el FOMO fuera.",
            "sub": "Dow · Nasdaq · S&P · oro · euro",
            "tweet": (
                "PRE-MARKET · NIVEL 9:30\n\n"
                "Marca niveles. Deja el FOMO fuera.\n"
                "US30 / NAS100 / oro / EURUSD.\n\n"
                f"{EMPIEZA}\n"
                f"{TELEGRAM} · Vector Games"
            ),
        },
        {
            "headline": "Mapa listo antes de las 9:30",
            "sub": "Mercado 930 · playbook de apertura NY",
            "tweet": (
                "NIVEL 9:30 · MAPA DEL DÍA\n\n"
                "Sin mapa, no hay entrada limpia.\n"
                "Ábrelo antes de la campana.\n\n"
                f"{EMPIEZA}"
            ),
        },
    ],
    "powerup": [
        {
            "headline": "Modo 5×: opera con más capital",
            "sub": "Cuenta 400% · depósito hasta $10,000",
            "tweet": (
                "MODO 5×\n\n"
                "Cuenta 400%: deposita hasta $10,000 y recibe crédito instantáneo del 400%.\n"
                "Operas con 5× capital desde el día uno.\n\n"
                f"{CRUCIAL}\n"
                f"{DISCLAIMER_ES}"
            ),
        },
        {
            "headline": "Bonus 400% = 5× desde el día uno",
            "sub": "Crucial Markets · crédito instantáneo",
            "tweet": (
                "MODO 5× DESBLOQUEADO\n\n"
                "Hasta $10,000 de depósito.\n"
                "400% de crédito al instante.\n"
                "5× capital desde el día 1.\n\n"
                f"{CRUCIAL}\n"
                "El bonus no elimina el riesgo."
            ),
        },
        {
            "headline": "Activa el 5× antes de la próxima sesión",
            "sub": "Depósito tope $10k · crédito 400%",
            "tweet": (
                "MODO 5× · CUENTA 400%\n\n"
                "Pide la cuenta 400% y entra con 5× capital.\n"
                "Tope de depósito: $10,000.\n\n"
                f"{CRUCIAL}\n"
                f"{DISCLAIMER_ES}"
            ),
        },
        {
            "headline": "Más capital, misma disciplina",
            "sub": "5× capital · el Escudo 1% sigue activo",
            "tweet": (
                "MODO 5× + ESCUDO 1%\n\n"
                "Más capital no es permiso para subir el riesgo.\n"
                "Cuenta 400% + lotaje al 1%.\n\n"
                f"{CRUCIAL}\n"
                f"Calc: {CALC_ES}"
            ),
        },
    ],
    "afk": [
        {
            "headline": "Piloto automático: el gestor opera por ti",
            "sub": "PAMM · ~15% mensual aprox. · tú no operas",
            "tweet": (
                "PILOTO AUTOMÁTICO · PAMM\n\n"
                "~15% mensual aprox. Un gestor opera; tú no.\n"
                f"{PAMM_RISK_ES}\n\n"
                f"{CRUCIAL}"
            ),
        },
        {
            "headline": "PAMM en piloto, con riesgo real",
            "sub": "Sin operar tú · puedes perder capital",
            "tweet": (
                "PILOTO AUTOMÁTICO\n\n"
                "Un manager opera la cuenta.\n"
                "~15%/mes aprox. No hay garantía.\n"
                "Puedes perder parte o todo el capital.\n\n"
                f"{CRUCIAL}"
            ),
        },
        {
            "headline": "Si no puedes sentarte al mercado, mira el PAMM",
            "sub": "Piloto automático · lee el riesgo",
            "tweet": (
                "PILOTO AUTOMÁTICO · MERCADO 930\n\n"
                "PAMM: ~15% mensual aprox.\n"
                "Resultados no garantizados. Riesgo de pérdida total.\n\n"
                f"{CRUCIAL}"
            ),
        },
        {
            "headline": "Piloto automático no significa riesgo cero",
            "sub": "PAMM · aviso claro · ~15% aprox.",
            "tweet": (
                "PILOTO AUTOMÁTICO\n\n"
                "PAMM ≈ un gestor al mando. ~15%/mes aprox.\n"
                "El pasado no garantiza el futuro.\n"
                "Puedes perder capital.\n\n"
                f"{CRUCIAL}"
            ),
        },
    ],
    "shield": [
        {
            "headline": "Escudo 1%: protege la cuenta",
            "sub": "Calculadora de lotaje + playbook VG",
            "tweet": (
                "ESCUDO 1%\n\n"
                "Arriesga máximo 1% por trade. Calcula el lote antes del click.\n"
                "Playbook: Vector Games / Coach Zuri.\n\n"
                f"Calc: {CALC_ES}\n"
                f"{WHOP}"
            ),
        },
        {
            "headline": "Sin el 1%, un mal trade se come la cuenta",
            "sub": "Lotaje exacto · riesgo 1% · NAS100/US30",
            "tweet": (
                "ESCUDO 1%\n\n"
                "Balance + stop = lote exacto.\n"
                "Si el riesgo pasa de 1%, no entras.\n\n"
                f"{CALC_ES}\n"
                f"{YOUTUBE}"
            ),
        },
        {
            "headline": "El playbook pide disciplina, no lotes locos",
            "sub": "Vector Games · Coach Zuri · regla del 1%",
            "tweet": (
                "PLAYBOOK DEL COACH ZURI\n\n"
                "Vector Games + Escudo 1%.\n"
                "Los indicadores no borran el riesgo.\n\n"
                f"{WHOP}\n"
                f"Calc: {CALC_ES}"
            ),
        },
        {
            "headline": "Calcula el lote antes de cada entrada",
            "sub": "Escudo 1% · calculadora gratis",
            "tweet": (
                "ESCUDO 1%\n\n"
                "La calculadora de lotaje va antes del click.\n"
                "Úsala en cada apertura de NY.\n\n"
                f"{CALC_ES}\n"
                f"{EMPIEZA}"
            ),
        },
    ],
    "recap": [
        {
            "headline": "Cierre de semana: el score ya está",
            "sub": "Mapa · Escudo 1% · Vector Games",
            "tweet": (
                "RECAP DEL FINDE\n\n"
                "La semana cerró. Revisa mapa, Escudo 1% y el playbook.\n\n"
                f"{EMPIEZA}\n"
                f"YouTube: {YOUTUBE}"
            ),
        },
        {
            "headline": "Disciplina > PnL. Guarda eso.",
            "sub": "Cierre de semana · Mercado 930",
            "tweet": (
                "CHECK DEL FINDE\n\n"
                "¿Respetaste el Escudo 1%?\n"
                "¿Leíste el mapa antes de las 9:30?\n\n"
                f"{EMPIEZA}\n"
                f"{TELEGRAM} · Vector Games"
            ),
        },
        {
            "headline": "Fin de semana: playbook del Coach Zuri",
            "sub": "Coach Zuri · Vector Games · recap",
            "tweet": (
                "PLAYBOOK DEL COACH ZURI\n\n"
                "Repasa el video y el playbook.\n"
                "El próximo Nivel 9:30 llega el lunes.\n\n"
                f"{YOUTUBE}\n"
                f"{WHOP}"
            ),
        },
        {
            "headline": "Scoreboard: mapa, escudo, modo 5×",
            "sub": "Recap semanal · sin humo",
            "tweet": (
                "SCOREBOARD SEMANAL\n\n"
                "Mapa NY · Escudo 1% · Modo 5× · Piloto automático.\n"
                "Educativo. El riesgo sigue ahí.\n\n"
                f"{EMPIEZA}\n"
                f"{CRUCIAL}"
            ),
        },
    ],
}


def log(msg: str) -> None:
    print(f"[x_autopost] {msg}", file=sys.stderr)


def tweet_length(text: str) -> int:
    """X counts every URL as 23 characters (t.co)."""
    def repl(_m):
        return "x" * 23
    return len(URL_RE.sub(repl, text))


def secrets_present() -> bool:
    keys = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")
    return all(os.environ.get(k, "").strip() for k in keys)


def match_scheduled_slot(now: dt.datetime, window_before: int = 10, window_after: int = 50) -> str | None:
    """Return the slot whose ET clock is near `now`, else None."""
    for name, (hour, minute, days) in SLOT_CLOCK.items():
        if now.weekday() not in days:
            continue
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        delta_min = (now - target).total_seconds() / 60.0
        if -window_before <= delta_min <= window_after:
            return name
    return None


def pick_pillar(now: dt.datetime, slot: str) -> str:
    if slot == "weekend" or now.weekday() >= 5:
        return "recap"
    week = now.isocalendar().week
    day = now.weekday()
    slot_i = {"morning": 0, "midday": 1, "evening": 2}.get(slot, 0)
    # Morning stays on the NY open; other slots rotate the remaining pillars
    # plus a weekly Nivel 9:30 remix so every pillar still appears.
    if slot == "morning":
        return "boss"
    pool = ("powerup", "afk", "shield", "boss")
    return pool[(week + day + slot_i) % len(pool)]


def public_copy_blobs() -> list[str]:
    """All user-facing X strings, for tests and copy QA."""
    blobs: list[str] = ["MERCADO 930 · VECTOR GAMES", TELEGRAM]
    for pillar, variants in COPY.items():
        meta = PILLAR_META[pillar]
        blobs.extend([meta["badge"], meta["kicker"]])
        blobs.extend(HIGHLIGHTS[pillar])
        for item in variants:
            blobs.extend([item["headline"], item["sub"], item["tweet"]])
    return blobs


def banned_copy_hits(text: str) -> list[str]:
    return [m.group(0) for m in BANNED_COPY_RE.finditer(text or "")]


def pick_copy(now: dt.datetime, slot: str, pillar: str | None = None) -> dict:
    pillar = pillar or pick_pillar(now, slot)
    variants = COPY[pillar]
    week = now.isocalendar().week
    day = now.timetuple().tm_yday
    slot_i = SLOTS.index(slot) if slot in SLOTS else 0
    idx = (week * 3 + day + slot_i) % len(variants)
    item = dict(variants[idx])
    item["pillar"] = pillar
    item["variant"] = idx
    item["slot"] = slot
    meta = PILLAR_META[pillar]
    item["badge"] = meta["badge"]
    item["kicker"] = meta["kicker"]
    item["highlights"] = list(HIGHLIGHTS[pillar])
    text = item["tweet"].strip()
    if tweet_length(text) > 280:
        raise ValueError(f"tweet exceeds 280 chars ({tweet_length(text)}): {pillar} v{idx}")
    item["tweet"] = text
    return item


def _wrap(draw: ImageDraw.ImageDraw, text: str, face, max_w: int) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if draw.textlength(trial, font=face) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [text]


def _paste_logo(base: Image.Image, xy: tuple[int, int], size: int) -> None:
    try:
        logo = Image.open(LOGO_PATH).convert("RGB").resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=size // 5, fill=255)
        base.paste(logo, xy, mask)
    except Exception:
        d = ImageDraw.Draw(base)
        d.rounded_rectangle([xy[0], xy[1], xy[0] + size, xy[1] + size], radius=size // 5, fill=EMERALD)


def render_card(copy: dict, now: dt.datetime, out_path: Path) -> Path:
    """Render a 1200×675 rounded Art Deco card with a clean game-desk hierarchy."""
    canvas = Image.new("RGB", (W, H), NAVY)
    field = Image.new("RGB", (W, H), PARCHMENT)
    noise = Image.effect_noise((W, H), 16).convert("L")
    field = Image.blend(field, Image.merge("RGB", (noise, noise, noise)), 0.04)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([18, 18, W - 19, H - 19], radius=RADIUS_CARD, fill=255)
    canvas.paste(field, (0, 0), mask)

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rounded_rectangle([18, 18, W - 19, H - 19], radius=RADIUS_CARD, outline=GOLD, width=3)
    d.rounded_rectangle([28, 28, W - 29, H - 29], radius=RADIUS_CARD - 6, outline=GOLD_DARK, width=1)
    d.rounded_rectangle([44, 42, W - 45, 128], radius=RADIUS_BADGE, fill=NAVY)
    d.rounded_rectangle([44, 42, W - 45, 128], radius=RADIUS_BADGE, outline=GOLD, width=2)

    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    _paste_logo(canvas, (60, 56), 58)
    draw = ImageDraw.Draw(canvas)

    draw.text((134, 62), "MERCADO 930 · VECTOR GAMES", font=font("display", 28, 800), fill=IVORY)
    draw.text((134, 96), copy.get("kicker") or "APERTURA NY", font=font("sansb", 15), fill=GOLD_BRIGHT)

    badge = copy["badge"]
    bf = font("sansb", 18)
    bw = int(draw.textlength(badge, font=bf) + 36)
    bx1 = W - 64 - bw
    draw.rounded_rectangle([bx1, 64, W - 64, 108], radius=22, fill=TERRACOTTA)
    draw.text((bx1 + bw / 2, 86), badge, font=bf, fill=IVORY, anchor="mm")

    headline_font = font("display", 52, 800)
    lines = _wrap(draw, copy["headline"], headline_font, 1088)
    if len(lines) > 2:
        headline_font = font("display", 42, 800)
        lines = _wrap(draw, copy["headline"], headline_font, 1088)
    y = 160
    for line in lines[:2]:
        draw.text((56, y), line, font=headline_font, fill=NAVY)
        y += 62 if headline_font.size >= 50 else 50

    draw.text((56, y + 8), copy["sub"], font=font("text", 26, 560), fill=TAUPE)

    highlights = list(copy.get("highlights") or HIGHLIGHTS.get(copy["pillar"], HIGHLIGHTS["boss"]))[:3]
    box_top = 300
    box_bot = 536
    draw.rounded_rectangle([48, box_top, W - 49, box_bot], radius=22, fill=IVORY, outline=GOLD, width=2)
    row_h = (box_bot - box_top - 28) / max(1, len(highlights))
    for i, label in enumerate(highlights):
        ry = box_top + 18 + i * row_h
        cy = ry + row_h / 2 - 4
        draw.ellipse([72, cy - 16, 104, cy + 16], fill=NAVY)
        draw.text((88, cy), str(i + 1), font=font("sansb", 18), fill=GOLD_BRIGHT, anchor="mm")
        draw.text((124, cy), label, font=font("sansb", 28), fill=NAVY, anchor="lm")

    draw.rounded_rectangle([44, 564, W - 45, 636], radius=16, fill=NAVY)
    draw.text((64, 600), TELEGRAM, font=font("sansb", 20), fill=IVORY, anchor="lm")
    stamp = now.strftime("%d %b %Y").upper()
    draw.text((W - 64, 600), stamp, font=font("sansb", 18), fill=GOLD_BRIGHT, anchor="rm")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "PNG", optimize=True)
    return out_path


def _oauth_headers(method: str, url: str) -> dict:
    return {
        "Authorization": oauth1_header(
            method,
            url,
            os.environ["X_API_KEY"].strip(),
            os.environ["X_API_SECRET"].strip(),
            os.environ["X_ACCESS_TOKEN"].strip(),
            os.environ["X_ACCESS_TOKEN_SECRET"].strip(),
        ),
        "User-Agent": "mercado930-x-autopost/1.0",
    }


def upload_media(png_path: Path) -> str:
    boundary = "----mercado930" + os.urandom(8).hex()
    data = Path(png_path).read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="media"; filename="{Path(png_path).name}"\r\n'
        f"Content-Type: image/png\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")
    headers = _oauth_headers("POST", MEDIA_UPLOAD)
    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    req = urllib.request.Request(MEDIA_UPLOAD, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"X media upload failed ({e.code}): {detail}") from e
    media_id = str(payload.get("media_id_string") or payload.get("media_id") or "")
    if not media_id:
        raise RuntimeError(f"X media upload returned no id: {payload}")
    return media_id


def create_tweet(text: str, media_id: str | None = None) -> dict:
    body = {"text": text}
    if media_id:
        body["media"] = {"media_ids": [media_id]}
    raw = json.dumps(body).encode("utf-8")
    headers = _oauth_headers("POST", TWEET_URL)
    headers["Content-Type"] = "application/json"
    req = urllib.request.Request(TWEET_URL, data=raw, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"X tweet failed ({e.code}): {detail}") from e


def save_dry_run(copy: dict, png_path: Path, now: dt.datetime, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%d-%H%M")
    stem = f"{stamp}-{copy['slot']}-{copy['pillar']}"
    png_dest = out_dir / f"{stem}.png"
    txt_dest = out_dir / f"{stem}.txt"
    latest_png = out_dir / "latest.png"
    latest_txt = out_dir / "latest.txt"
    png_bytes = Path(png_path).read_bytes()
    png_dest.write_bytes(png_bytes)
    latest_png.write_bytes(png_bytes)
    txt_dest.write_text(copy["tweet"] + "\n", encoding="utf-8")
    latest_txt.write_text(copy["tweet"] + "\n", encoding="utf-8")
    meta = {
        "slot": copy["slot"],
        "pillar": copy["pillar"],
        "variant": copy["variant"],
        "headline": copy["headline"],
        "badge": copy["badge"],
        "highlights": copy.get("highlights") or [],
        "tweet_length": tweet_length(copy["tweet"]),
        "png": str(png_dest),
        "txt": str(txt_dest),
        "dry_run": True,
    }
    (out_dir / "latest.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta


def resolve_slot(args, now: dt.datetime) -> str | None:
    if args.scheduled:
        return match_scheduled_slot(now)
    slot = (args.slot or "auto").strip().lower()
    if slot == "auto":
        matched = match_scheduled_slot(now)
        if matched:
            return matched
        if now.weekday() == 5:
            return "weekend"
        if now.weekday() == 6:
            return "weekend"
        hour = now.hour
        if hour < 12:
            return "morning"
        if hour < 16:
            return "midday"
        return "evening"
    if slot not in SLOTS:
        raise SystemExit(f"unknown slot: {slot}")
    return slot


def parse_args(argv: list[str] | None = None):
    p = argparse.ArgumentParser(description="Mercado 930 X auto-poster")
    p.add_argument("--slot", default="auto", choices=["auto", *SLOTS])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--scheduled", action="store_true", help="Exit 0 unless ET clock matches a slot")
    p.add_argument("--out-dir", default=str(OUT_DIR))
    p.add_argument("--now", default="", help="Override ET timestamp ISO for tests")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.now:
        now = dt.datetime.fromisoformat(args.now)
        if now.tzinfo is None:
            now = now.replace(tzinfo=ET)
        else:
            now = now.astimezone(ET)
    else:
        now = dt.datetime.now(ET)

    slot = resolve_slot(args, now)
    if slot is None:
        log(f"scheduled skip: {now:%Y-%m-%d %H:%M %Z} is outside posting windows")
        return 0

    copy = pick_copy(now, slot)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_png = out_dir / "_work_card.png"
    render_card(copy, now, work_png)

    dry = bool(args.dry_run) or not secrets_present()
    if dry:
        reason = "--dry-run" if args.dry_run else "X secrets missing"
        meta = save_dry_run(copy, work_png, now, out_dir)
        log(f"dry-run ({reason}): {meta['png']}")
        print(copy["tweet"])
        print(f"PNG {meta['png']}  chars={meta['tweet_length']}  pillar={copy['pillar']}")
        return 0

    media_id = upload_media(work_png)
    result = create_tweet(copy["tweet"], media_id)
    tweet_id = ((result.get("data") or {}).get("id")) or ""
    log(f"posted tweet {tweet_id} slot={slot} pillar={copy['pillar']}")
    print(json.dumps(result, ensure_ascii=False))
    save_dry_run(copy, work_png, now, out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
