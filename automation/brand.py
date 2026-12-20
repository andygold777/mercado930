"""Shared Vector Games / Mercado 930 brand tokens, links, and font helpers."""
from __future__ import annotations

from pathlib import Path

from PIL import ImageFont

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parent
FONT_DIR = REPO_DIR / "bot" / "assets" / "fonts"
LOGO_PATH = REPO_DIR / "bot" / "assets" / "logo.jpg"
if not LOGO_PATH.exists():
    LOGO_PATH = REPO_DIR / "site" / "assets" / "logo.jpg"

# French Vintage Art Deco × Retro Strategy Game
PARCHMENT = "#F6EFE1"
PARCHMENT_DEEP = "#EFE4CF"
IVORY = "#FFFDF7"
NAVY = "#0E1A26"
NAVY_SOFT = "#162433"
EMERALD = "#112A23"
EMERALD_MID = "#1F5E4E"
TERRACOTTA = "#B54634"
GOLD = "#C49A45"
GOLD_BRIGHT = "#E8C97A"
GOLD_DARK = "#9A7330"
TAUPE = "#6B6052"
CREAM = "#F4E8D0"
INK = "#243140"

SITE_ES = "https://andygold777.github.io/mercado930/es/"
SITE_EN = "https://andygold777.github.io/mercado930/"
CALC_ES = "https://andygold777.github.io/mercado930/es/calculadora.html"
CALC_EN = "https://andygold777.github.io/mercado930/calculator.html"
TELEGRAM = "@mercado930"
TELEGRAM_URL = "https://t.me/mercado930"
YOUTUBE = "https://youtube.com/@vectorgames_"
CRUCIAL = "https://dashboard.crucialmarkets.com/r/401491"
WHOP = "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera"

DISCLAIMER_ES = "Educativo. No es consejo financiero. Puedes perder capital."
DISCLAIMER_EN = "Educational only. Not financial advice. You can lose capital."
PAMM_RISK_ES = "~15%/mes aprox. Sin garantía. Puedes perder parte o todo el capital."
PAMM_RISK_EN = "~15%/mo approx. Not guaranteed. You can lose part or all of your capital."

RADIUS_CARD = 28
RADIUS_BADGE = 18
RADIUS_PILL = 999


def _first(paths: list) -> str:
    for p in paths:
        if Path(p).exists():
            return str(p)
    raise RuntimeError("no usable font found")


def _display() -> str:
    return _first([
        FONT_DIR / "PlayfairDisplay-VariableFont_wght.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    ])


def _sc() -> str:
    return _first([
        FONT_DIR / "CormorantSC-Bold.ttf",
        FONT_DIR / "CormorantSC-SemiBold.ttf",
        _display(),
    ])


def _text() -> str:
    return _first([
        FONT_DIR / "EBGaramond-VariableFont_wght.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    ])


def _sans() -> str:
    return _first([
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ])


def _sans_bold() -> str:
    return _first([
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ])


def _mono() -> str:
    return _first([
        "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        _sans_bold(),
    ])


_FONT_CACHE: dict = {}


def font(kind: str, size: int, weight: int | None = None):
    key = (kind, size, weight)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    path = {
        "display": _display,
        "sc": _sc,
        "text": _text,
        "sans": _sans,
        "sansb": _sans_bold,
        "mono": _mono,
    }[kind]()
    face = ImageFont.truetype(path, size)
    if weight is not None:
        try:
            face.set_variation_by_axes([weight])
        except Exception:
            pass
    _FONT_CACHE[key] = face
    return face


def hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
