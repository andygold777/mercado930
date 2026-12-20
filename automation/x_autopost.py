#!/usr/bin/env python3
"""
Mercado 930 / Vector Games — automated X poster.

Generates a 1200×675 French Vintage Art Deco × retro strategy-game card with
Pillow, rotates Spanish copy across five game pillars, and publishes via
X API v2 + OAuth 1.0a. Zero paid APIs.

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
import random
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
    NAVY_SOFT,
    PAMM_RISK_ES,
    PARCHMENT,
    PARCHMENT_DEEP,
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
MEDIA_UPLOAD = "https://upload.twitter.com/1.1/media/upload.json"
TWEET_URL = "https://api.twitter.com/2/tweets"
URL_RE = re.compile(r"https?://[^\s]+")

SLOTS = ("morning", "midday", "evening", "weekend")
SLOT_CLOCK = {
    "morning": (8, 45, {0, 1, 2, 3, 4}),
    "midday": (13, 30, {0, 1, 2, 3, 4}),
    "evening": (18, 30, {0, 1, 2, 3, 4}),
    "weekend": (11, 0, {5}),
}
PILLARS = ("boss", "powerup", "afk", "shield", "recap")
WEEKDAY_PILLARS = ("boss", "powerup", "afk", "shield")

QUESTS = {
    "boss": [("01", "Lee el mapa NY"), ("02", "Marca US30 / NAS100 / oro"), ("03", "Espera la campana 9:30")],
    "powerup": [("01", "Deposita hasta $10,000"), ("02", "Crédito 400% al instante"), ("03", "Opera con 5× · riesgo 1%")],
    "afk": [("01", "Modo AFK / PAMM"), ("02", "~15%/mes aprox."), ("03", "Puedes perder capital")],
    "shield": [("01", "Riesgo ≤ 1% por trade"), ("02", "Calcula el lote exacto"), ("03", "Playbook Vector Games")],
    "recap": [("01", "¿Respetaste el Shield?"), ("02", "¿Leíste el mapa diario?"), ("03", "Lunes: LVL 9:30 otra vez")],
}

PILLAR_META = {
    "boss": {
        "badge": "LVL 9:30",
        "hud": "BOSS FIGHT",
        "kicker": "APERTURA NY  ·  LEVEL START",
        "pills": ["US30", "NAS100", "XAU/USD", "9:30 NY"],
    },
    "powerup": {
        "badge": "5× POWER-UP",
        "hud": "BONUS 400%",
        "kicker": "CRUCIAL MARKETS  ·  5× CAPITAL",
        "pills": ["HASTA $10K", "400% CRÉDITO", "5× DESDE DÍA 1"],
    },
    "afk": {
        "badge": "AFK MODE",
        "hud": "PAMM AUTO-PLAY",
        "kicker": "HANDS-FREE  ·  ~15%/MES APROX.",
        "pills": ["AUTO-PLAY", "~15%/MES", "RIESGO REAL"],
    },
    "shield": {
        "badge": "1% SHIELD",
        "hud": "LOT CALCULATOR",
        "kicker": "PROTEGE TU HP  ·  PLAYBOOK",
        "pills": ["RIESGO ≤1%", "LOTAJE", "VECTOR GAMES"],
    },
    "recap": {
        "badge": "SCORE RECAP",
        "hud": "WEEKEND RAID",
        "kicker": "CIERRE DE SEMANA  ·  GUILD",
        "pills": ["MAPA", "SHIELD", "GREMIO"],
    },
}

# Deterministic copy variants. Keep every tweet ≤ 280 with t.co URL weighting.
COPY = {
    "boss": [
        {
            "headline": "El boss de las 9:30 ya está en el mapa",
            "sub": "US30 · NAS100 · oro · EUR/USD antes de la campana",
            "tweet": (
                "⚔️ LVL 9:30 · BOSS FIGHT\n\n"
                "El mapa de apertura ya está en el tablero.\n"
                "US30, NAS100, SPX500, oro y EUR/USD.\n\n"
                "Entra al gremio antes de la campana:\n"
                f"{SITE_ES}\n"
                f"{TELEGRAM}"
            ),
        },
        {
            "headline": "Level start: lee el mapa, luego ataca",
            "sub": "Pre-market NY · niveles · noticias USD",
            "tweet": (
                "🗺️ BOSS FIGHT 9:30 NY\n\n"
                "Primero el mapa. Después el click.\n"
                "Niveles + noticias USD en @mercado930.\n\n"
                f"{SITE_ES}\n"
                "Disciplina primero. El dinero llega después."
            ),
        },
        {
            "headline": "La campana de NY es el start del raid",
            "sub": "No entres a ciegas al primer spike",
            "tweet": (
                "🔔 LVL 9:30 cargando…\n\n"
                "El raid de NY empieza en la campana.\n"
                "Espera confirmación. Protege el HP.\n\n"
                f"Mapa: {SITE_ES}\n"
                f"Guild: {TELEGRAM}"
            ),
        },
        {
            "headline": "Pre-market: farmea niveles, no FOMO",
            "sub": "Dow · Nasdaq · S&P · oro · euro",
            "tweet": (
                "🎯 PRE-MARKET MAP · LVL 9:30\n\n"
                "Farmea niveles, no FOMO.\n"
                "US30 / NAS100 / oro / EURUSD.\n\n"
                f"{SITE_ES}\n"
                f"{TELEGRAM} · Vector Games"
            ),
        },
        {
            "headline": "Daily quest: mapa listo antes del open",
            "sub": "Mercado 930 · NY open playbook",
            "tweet": (
                "📜 DAILY QUEST · NY OPEN\n\n"
                "Quest de hoy: mapa antes de 9:30.\n"
                "Sin mapa, no hay raid limpio.\n\n"
                f"{SITE_ES}\n"
                f"Canal: {TELEGRAM}"
            ),
        },
    ],
    "powerup": [
        {
            "headline": "5× Power-Up: opera con más capital",
            "sub": "Cuenta 400% · depósito hasta $10,000",
            "tweet": (
                "⚡ 5× POWER-UP\n\n"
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
                "💎 POWER-UP 5× DESBLOQUEADO\n\n"
                "Hasta $10,000 de depósito.\n"
                "400% de crédito al instante.\n"
                "5× buying power desde el día 1.\n\n"
                f"{CRUCIAL}\n"
                "El bonus no elimina el riesgo."
            ),
        },
        {
            "headline": "Activa el 5× antes del próximo raid",
            "sub": "Depósito tope $10k · crédito 400%",
            "tweet": (
                "🕹️ LOADOUT: 5× POWER-UP\n\n"
                "Pide la cuenta 400% y entra con 5× capital.\n"
                "Tope de depósito: $10,000.\n\n"
                f"{CRUCIAL}\n"
                f"{DISCLAIMER_ES}"
            ),
        },
        {
            "headline": "Más HP de cuenta, misma disciplina",
            "sub": "5× capital · 1% Shield sigue activo",
            "tweet": (
                "🛡️ 5× POWER-UP + 1% SHIELD\n\n"
                "Más capital no es permiso para subir el riesgo.\n"
                "Cuenta 400% + lotaje al 1%.\n\n"
                f"{CRUCIAL}\n"
                f"Calc: {CALC_ES}"
            ),
        },
    ],
    "afk": [
        {
            "headline": "AFK Mode: el gestor opera por ti",
            "sub": "PAMM · ~15% mensual aprox. · hands-free",
            "tweet": (
                "🕹️ AFK MODE · PAMM\n\n"
                "~15% mensual aprox., hands-free.\n"
                "Un gestor opera; tú no.\n"
                f"{PAMM_RISK_ES}\n\n"
                f"{CRUCIAL}"
            ),
        },
        {
            "headline": "Auto-Play PAMM, con riesgo real",
            "sub": "Sin operar tú · puedes perder capital",
            "tweet": (
                "⏸️ AUTO-PLAY / PAMM TRADER\n\n"
                "Modo AFK: un manager opera la cuenta.\n"
                "~15%/mes aprox. No hay garantía.\n"
                "Puedes perder parte o todo el capital.\n\n"
                f"{CRUCIAL}"
            ),
        },
        {
            "headline": "Si no puedes raidear, mira el AFK",
            "sub": "PAMM hands-free · lee el riesgo",
            "tweet": (
                "🌙 AFK MODE · MERCADO 930\n\n"
                "PAMM Trader: hands-free, ~15% mensual aprox.\n"
                "Resultados no garantizados. Riesgo de pérdida total.\n\n"
                f"{CRUCIAL}\n"
                f"{TELEGRAM}"
            ),
        },
        {
            "headline": "Hands-free no significa risk-free",
            "sub": "PAMM · disclaimer limpio · ~15% aprox.",
            "tweet": (
                "📜 AFK PLAYBOOK\n\n"
                "PAMM ≈ auto-play. ~15%/mes aprox.\n"
                "El pasado no garantiza el futuro.\n"
                "Puedes perder capital.\n\n"
                f"{CRUCIAL}"
            ),
        },
    ],
    "shield": [
        {
            "headline": "1% Shield: protege el HP de la cuenta",
            "sub": "Calculadora de lotaje + playbook VG",
            "tweet": (
                "🛡️ 1% SHIELD\n\n"
                "Arriesga ≤1% por trade. Calcula el lote antes del click.\n"
                "Playbook: Vector Games / Coach Zuri.\n\n"
                f"Calc: {CALC_ES}\n"
                f"Gremio: {WHOP}"
            ),
        },
        {
            "headline": "Sin Shield, el raid te borra la cuenta",
            "sub": "Lotaje exacto · riesgo 1% · NAS100/US30",
            "tweet": (
                "❤️ HP CHECK · 1% SHIELD\n\n"
                "Balance + stop = lote exacto.\n"
                "Si el riesgo pasa de 1%, no entras.\n\n"
                f"{CALC_ES}\n"
                f"{YOUTUBE}"
            ),
        },
        {
            "headline": "El gremio farmea disciplina, no lotes locos",
            "sub": "Vector Games · Coach Zuri · 1% rule",
            "tweet": (
                "🏰 THE GUILD · VECTOR GAMES\n\n"
                "Playbook del Coach Zuri + 1% Shield.\n"
                "Indicadores no borran el riesgo.\n\n"
                f"{WHOP}\n"
                f"Calc: {CALC_ES}"
            ),
        },
        {
            "headline": "Calcula el lote como si fuera armadura",
            "sub": "1% Shield · calculadora gratis",
            "tweet": (
                "⚔️ EQUIP: 1% SHIELD\n\n"
                "La calculadora de lotaje es tu armadura.\n"
                "Úsala antes de cada raid de NY.\n\n"
                f"{CALC_ES}\n"
                f"{SITE_ES}"
            ),
        },
    ],
    "recap": [
        {
            "headline": "Weekend recap: score de la semana",
            "sub": "Mapa · Shield · gremio Vector Games",
            "tweet": (
                "🏆 WEEKEND SCORE RECAP\n\n"
                "La semana cerró. Revisa mapa, 1% Shield y el playbook.\n\n"
                f"{SITE_ES}\n"
                f"YouTube: {YOUTUBE}\n"
                f"{TELEGRAM}"
            ),
        },
        {
            "headline": "Guarda el loot: disciplina > PnL",
            "sub": "Cierre de semana · Mercado 930",
            "tweet": (
                "📦 WEEKEND LOOT CHECK\n\n"
                "¿Respetaste el 1% Shield?\n"
                "¿Leíste el mapa antes de 9:30?\n\n"
                f"{SITE_ES}\n"
                f"{TELEGRAM} · Vector Games"
            ),
        },
        {
            "headline": "El gremio se reúne el fin de semana",
            "sub": "Coach Zuri · Vector Games · recap",
            "tweet": (
                "🏰 GUILD HALL · WEEKEND\n\n"
                "Repasa el playbook del Coach Zuri.\n"
                "La próxima LVL 9:30 llega el lunes.\n\n"
                f"{YOUTUBE}\n"
                f"{WHOP}"
            ),
        },
        {
            "headline": "Scoreboard: mapa, shield, power-up",
            "sub": "Recap semanal · sin humo",
            "tweet": (
                "📊 SCOREBOARD SEMANAL\n\n"
                "Mapa NY · 1% Shield · 5× Power-Up · AFK Mode.\n"
                "Educativo. El riesgo sigue ahí.\n\n"
                f"{SITE_ES}\n"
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
    # Morning stays on the daily boss fight; other slots rotate the remaining pillars
    # plus a weekly boss remix so every pillar still appears.
    if slot == "morning":
        return "boss"
    pool = ("powerup", "afk", "shield", "boss")
    return pool[(week + day + slot_i) % len(pool)]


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
    item["hud"] = meta["hud"]
    item["kicker"] = meta["kicker"]
    item["pills"] = list(meta["pills"])
    item["xp"] = 38 + (week * 7 + day + slot_i * 11) % 55
    item["level"] = 9 if pillar == "boss" else 1 + (week + day) % 12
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
    """Render a 1200×675 rounded strategy-game HUD card."""
    rng = random.Random(now.toordinal() * 10 + SLOTS.index(copy["slot"]))
    canvas = Image.new("RGB", (W, H), NAVY)
    # parchment playfield with grain
    field = Image.new("RGB", (W, H), PARCHMENT)
    noise = Image.effect_noise((W, H), 16).convert("L")
    field = Image.blend(field, Image.merge("RGB", (noise, noise, noise)), 0.04)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([18, 18, W - 19, H - 19], radius=RADIUS_CARD, fill=255)
    canvas.paste(field, (0, 0), mask)

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)

    # outer gold hairline
    d.rounded_rectangle([18, 18, W - 19, H - 19], radius=RADIUS_CARD, outline=GOLD, width=3)
    d.rounded_rectangle([28, 28, W - 29, H - 29], radius=RADIUS_CARD - 6, outline=GOLD_DARK, width=1)

    # top HUD bar
    d.rounded_rectangle([40, 40, W - 41, 118], radius=RADIUS_BADGE, fill=NAVY)
    d.rounded_rectangle([40, 40, W - 41, 118], radius=RADIUS_BADGE, outline=GOLD, width=2)

    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    _paste_logo(canvas, (54, 52), 54)
    draw = ImageDraw.Draw(canvas)

    draw.text((122, 58), "MERCADO 930", font=font("display", 28, 800), fill=IVORY)
    draw.text((122, 90), "VECTOR GAMES  ·  STRATEGY DESK", font=font("sansb", 13), fill=GOLD_BRIGHT)

    # LVL badge
    badge = copy["badge"]
    bf = font("sansb", 16)
    bw = int(draw.textlength(badge, font=bf) + 28)
    bx1 = W - 56 - bw
    draw.rounded_rectangle([bx1, 58, W - 56, 100], radius=16, fill=TERRACOTTA)
    draw.text((bx1 + bw / 2, 79), badge, font=bf, fill=IVORY, anchor="mm")

    # HUD chips + XP bar
    hud = copy["hud"]
    draw.rounded_rectangle([48, 136, 250, 176], radius=14, fill=EMERALD)
    draw.text((149, 156), hud, font=font("sansb", 14), fill=GOLD_BRIGHT, anchor="mm")

    xp = int(copy["xp"])
    bar_x0, bar_x1, bar_y0, bar_y1 = 268, 860, 146, 166
    draw.rounded_rectangle([bar_x0, bar_y0, bar_x1, bar_y1], radius=10, fill=PARCHMENT_DEEP)
    fill_x = bar_x0 + int((bar_x1 - bar_x0) * xp / 100)
    draw.rounded_rectangle([bar_x0, bar_y0, max(bar_x0 + 16, fill_x), bar_y1], radius=10, fill=GOLD)
    draw.text((872, 156), f"XP {xp}%", font=font("mono", 14), fill=NAVY, anchor="lm")

    hp_label = "HP 1% SHIELD"
    draw.rounded_rectangle([1000, 136, 1152, 176], radius=14, fill=NAVY_SOFT)
    draw.text((1076, 156), hp_label, font=font("sansb", 12), fill=GOLD_BRIGHT, anchor="mm")

    # kicker + headline
    draw.text((56, 200), copy["kicker"], font=font("sansb", 15), fill=GOLD_DARK)
    headline_font = font("display", 46, 800)
    lines = _wrap(draw, copy["headline"], headline_font, 1088)
    if len(lines) > 2:
        headline_font = font("display", 38, 800)
        lines = _wrap(draw, copy["headline"], headline_font, 1088)
    y = 228
    for line in lines[:3]:
        draw.text((56, y), line, font=headline_font, fill=NAVY)
        y += 54 if headline_font.size >= 44 else 46

    draw.text((56, y + 6), copy["sub"], font=font("text", 24, 560), fill=TAUPE)

    # quest board fills the playfield so the card reads as a strategy HUD
    qy0 = min(max(y + 44, 348), 368)
    qy1 = qy0 + 108
    draw.rounded_rectangle([48, qy0, W - 49, qy1], radius=18, fill=IVORY, outline=GOLD, width=2)
    draw.text((68, qy0 + 10), "QUEST LOG", font=font("sansb", 13), fill=GOLD_DARK)
    quests = QUESTS.get(copy["pillar"], QUESTS["boss"])
    for i, (num, label) in enumerate(quests):
        qx = 68 + i * 370
        draw.rounded_rectangle([qx, qy0 + 36, qx + 52, qy0 + 84], radius=12, fill=NAVY)
        draw.text((qx + 26, qy0 + 60), num, font=font("sansb", 16), fill=GOLD_BRIGHT, anchor="mm")
        draw.text((qx + 64, qy0 + 60), label, font=font("sansb", 16), fill=NAVY, anchor="lm")

    # stat pills sit fully below the quest board
    py = qy1 + 14
    px = 56
    for pill in copy["pills"]:
        pf = font("sansb", 15)
        pw = int(draw.textlength(pill, font=pf) + 28)
        draw.rounded_rectangle([px, py, px + pw, py + 38], radius=19, fill=IVORY, outline=GOLD, width=2)
        draw.text((px + pw / 2, py + 19), pill, font=pf, fill=NAVY, anchor="mm")
        px += pw + 12

    # decorative diamonds
    for i in range(5):
        cx = 980 + i * 28
        cy = 518
        r = 5
        col = GOLD if i <= (now.weekday() % 5) else PARCHMENT_DEEP
        draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=col)

    # footer
    draw.rounded_rectangle([40, 560, W - 41, 636], radius=16, fill=NAVY)
    draw.text((60, 598), f"{TELEGRAM}   ·   Mercado 930", font=font("sansb", 18), fill=IVORY, anchor="lm")
    stamp = now.strftime("%a %d %b").upper()
    draw.text((W - 60, 598), stamp, font=font("sansb", 16), fill=GOLD_BRIGHT, anchor="rm")

    # tiny sparkle so cards don't look cloned
    for _ in range(8):
        sx, sy = rng.randint(60, W - 60), rng.randint(190, 480)
        draw.ellipse([sx, sy, sx + 2, sy + 2], fill=GOLD)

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
    # keep a local copy of what went live
    save_dry_run(copy, work_png, now, out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
