#!/usr/bin/env python3
"""
Mercado 930 — vintage Parisian editorial cover card (1200x1320 PNG) for Telegram.

render_card(lang, now_et, quotes, events, cal_status, out_path) -> out_path

Only dependency beyond the stdlib: Pillow (pip install -r requirements.txt).
Fonts are bundled in assets/fonts (OFL) with system fallbacks.
"""
from __future__ import annotations

import datetime as dt
import math
import random
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parent
FONT_DIR = BASE_DIR / "assets" / "fonts"
LOGO_PATH = BASE_DIR / "assets" / "logo.jpg"
AST = ZoneInfo("America/Puerto_Rico")
ET = ZoneInfo("America/New_York")

W, H = 1200, 1320
S = 2  # supersampling factor for crisp shapes; text is drawn at final resolution

# palette
CREAM = "#FBF6EC"
IVORY = "#FFFDF8"
GOLD = "#C59B49"
GOLD_DARK = "#9A7330"
GOLD_LIGHT = "#E3C98C"
NAVY = "#1B2A38"
SAGE = "#2B6A58"
SAGE_TINT = "#E6EFE8"
CORAL = "#B84A39"
CORAL_TINT = "#F7E7E1"
TAUPE = "#6E655A"
TRACK = "#E9E0CF"
RIBBON = "#F3EAD6"
RIBBON_LINE = "#D9C49A"

ORDER = ["US30", "NAS100", "SPX500", "XAU/USD", "EUR/USD"]
NAMES = {
    "US30": {"es": "Dow Jones · futuros", "en": "Dow Jones · futures"},
    "NAS100": {"es": "Nasdaq 100 · futuros", "en": "Nasdaq 100 · futures"},
    "SPX500": {"es": "S&P 500 · futuros", "en": "S&P 500 · futures"},
    "XAU/USD": {"es": "Oro · spot", "en": "Gold · spot"},
    "EUR/USD": {"es": "Euro / Dólar", "en": "Euro / Dollar"},
}
DAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "es": ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"],
}
DAYS_SHORT = {"en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
              "es": ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]}
MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "es": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
}
ES_EVENTS = {
    "Core PCE Price Index m/m": "PCE subyacente m/m",
    "Core PCE Price Index y/y": "PCE subyacente a/a",
    "PCE Price Index m/m": "Precios PCE m/m",
    "Final GDP q/q": "PIB final t/t",
    "Advance GDP q/q": "PIB preliminar t/t",
    "Prelim GDP q/q": "PIB preliminar t/t",
    "CPI m/m": "IPC m/m",
    "CPI y/y": "IPC a/a",
    "Core CPI m/m": "IPC subyacente m/m",
    "Non-Farm Employment Change": "Nóminas no agrícolas (NFP)",
    "Unemployment Rate": "Tasa de desempleo",
    "Unemployment Claims": "Peticiones de subsidio por desempleo",
    "FOMC Statement": "Comunicado de la FOMC",
    "Federal Funds Rate": "Tasa de fondos federales",
    "FOMC Press Conference": "Rueda de prensa de la FOMC",
    "FOMC Meeting Minutes": "Minutas de la FOMC",
    "Retail Sales m/m": "Ventas minoristas m/m",
    "PPI m/m": "IPP m/m",
    "ISM Manufacturing PMI": "PMI manufacturero ISM",
    "ISM Services PMI": "PMI de servicios ISM",
    "JOLTS Job Openings": "Ofertas de empleo JOLTS",
    "ADP Non-Farm Employment Change": "Empleo ADP",
}


# ------------------------------------------------------------------ fonts
def _first(paths):
    for p in paths:
        if Path(p).exists():
            return str(p)
    raise RuntimeError("no usable font found")


SERIF_BOLD = lambda: _first([FONT_DIR / "PlayfairDisplay-VariableFont_wght.ttf",
                             "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
                             "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"])
SERIF_IT = lambda: _first([FONT_DIR / "PlayfairDisplay-Italic-VariableFont_wght.ttf",
                           "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
                           "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"])
SERIF_TEXT = lambda: _first([FONT_DIR / "EBGaramond-VariableFont_wght.ttf",
                             "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
                             "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"])
SC_BOLD = lambda: _first([FONT_DIR / "CormorantSC-Bold.ttf", SERIF_BOLD()])
SC_SEMI = lambda: _first([FONT_DIR / "CormorantSC-SemiBold.ttf", SERIF_BOLD()])
SANS = lambda: _first(["/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                       "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
SANS_BOLD = lambda: _first(["/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"])

_font_cache: dict = {}


def font(kind: str, size: int, weight: int | None = None):
    key = (kind, size, weight)
    if key in _font_cache:
        return _font_cache[key]
    path = {"display": SERIF_BOLD, "italic": SERIF_IT, "text": SERIF_TEXT, "sc": SC_BOLD,
            "scsemi": SC_SEMI, "sans": SANS, "sansb": SANS_BOLD}[kind]()
    f = ImageFont.truetype(path, size)
    if weight is not None:
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
    _font_cache[key] = f
    return f


# ------------------------------------------------------------------ drawing helpers
def text_w(d, s, f):
    return d.textlength(s, font=f)


def draw_tracked(d, xy, s, f, fill, tracking=0.0, anchor="la"):
    """Draw text with extra letter spacing. anchor: 'la' left, 'ma' centre, 'ra' right (top)."""
    widths = [d.textlength(ch, font=f) for ch in s]
    total = sum(widths) + tracking * max(0, len(s) - 1)
    x, y = xy
    if anchor[0] == "m":
        x -= total / 2
    elif anchor[0] == "r":
        x -= total
    for ch, w in zip(s, widths):
        d.text((x, y), ch, font=f, fill=fill, anchor="la")
        x += w + tracking
    return total


def tracked_w(d, s, f, tracking=0.0):
    return sum(d.textlength(ch, font=f) for ch in s) + tracking * max(0, len(s) - 1)


def diamond(d, cx, cy, r, fill):
    d.polygon([(cx, cy - r), (cx + r * 0.72, cy), (cx, cy + r), (cx - r * 0.72, cy)], fill=fill)


def ornament(d, cx, cy, half, color=GOLD, r=6):
    """—◆— style divider centred at (cx, cy)."""
    d.line([(cx - half, cy), (cx - r * 2.2, cy)], fill=color, width=2)
    d.line([(cx + r * 2.2, cy), (cx + half, cy)], fill=color, width=2)
    diamond(d, cx, cy, r, color)
    for sx in (-1, 1):
        d.ellipse([cx + sx * half - 3, cy - 3, cx + sx * half + 3, cy + 3], fill=color)


def rounded(d, box, radius, fill=None, outline=None, width=1):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


# ------------------------------------------------------------------ data helpers
def fmt_price(v, dec):
    return f"{v:,.{dec}f}"


def fmt_pct(p):
    if p is None:
        return "n/d"
    return f"{p:+.2f}%"


def range_state(q):
    """Returns (state, pos) where pos is the price position in the prior range (may be <0 or >1)."""
    price, hi, lo = q.get("price"), q.get("high"), q.get("low")
    if price is None or hi is None or lo is None or hi <= lo:
        return "na", 0.5
    pos = (price - lo) / (hi - lo)
    if price > hi:
        return "above", pos
    if price < lo:
        return "below", pos
    if pos >= 0.80:
        return "near_high", pos
    if pos <= 0.20:
        return "near_low", pos
    return "mid", pos


STATE_TAG = {
    "es": {"above": "Sobre techo", "below": "Bajo piso", "near_high": "Cerca del techo",
           "near_low": "Cerca del piso", "mid": "En rango", "na": "Sin lectura"},
    "en": {"above": "Above high", "below": "Below low", "near_high": "Near high",
           "near_low": "Near low", "mid": "In range", "na": "No data"},
}


def valid_quotes(quotes):
    by = {q.get("label"): q for q in quotes}
    out = []
    for lab in ORDER:
        q = by.get(lab) or {"label": lab, "error": True}
        out.append(q)
    return out


def usd_high(events):
    out = []
    for e in events or []:
        if e.get("country") != "USD" or str(e.get("impact", "")).lower() != "high":
            continue
        try:
            when = dt.datetime.fromisoformat(e["date"])
        except Exception:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=ET)
        out.append({**e, "when_et": when.astimezone(ET)})
    return sorted(out, key=lambda x: x["when_et"])


def usd_holidays_today(events, today):
    res = []
    for e in events or []:
        if e.get("country") == "USD" and str(e.get("impact", "")).lower() == "holiday":
            try:
                if dt.datetime.fromisoformat(e["date"]).astimezone(ET).date() == today:
                    res.append(e.get("title", "Holiday"))
            except Exception:
                pass
    return res


def ev_title(e, lang):
    t = e.get("title", "")
    return ES_EVENTS.get(t, t) if lang == "es" else t


def dual_time(when_et):
    ast = when_et.astimezone(AST)
    if ast.utcoffset() == when_et.utcoffset():
        return f"{when_et:%H:%M} ET/AST"
    return f"{when_et:%H:%M} ET · {ast:%H:%M} AST"


def short_date(d, lang):
    if lang == "es":
        return f"{DAYS_SHORT['es'][d.weekday()]} {d.day} {MONTHS['es'][d.month - 1]}"
    return f"{DAYS_SHORT['en'][d.weekday()]} {MONTHS['en'][d.month - 1]} {d.day}"


def pulse_line(quotes, lang, today_events, short=False):
    es = lang == "es"
    ok = [q for q in quotes if not q.get("error") and q.get("pct") is not None]
    idx = [q for q in ok if q["label"] in ("US30", "NAS100", "SPX500")]
    g = sum(1 for q in idx if q["pct"] > 0.05)
    r = sum(1 for q in idx if q["pct"] < -0.05)
    if len(idx) >= 2 and g == len(idx):
        mood = ("Índices en verde" if es else "Indices in the green") if short else (            "Apetito por riesgo: los índices llegan en verde" if es else "Risk-on: US indices head into the bell in green")
    elif len(idx) >= 2 and r == len(idx):
        mood = ("Índices en rojo" if es else "Indices in the red") if short else (            "Presión vendedora: los índices llegan en rojo" if es else "Risk-off: US indices head into the bell in red")
    else:
        mood = ("Pre-mercado mixto" if es else "Mixed pre-market") if short else (            "Pre-mercado mixto: sin dirección clara todavía" if es else "Mixed pre-market: no clear direction yet")
    brk = [q for q in ok if range_state(q)[0] in ("above", "below")]
    tail = ""
    if brk:
        b = max(brk, key=lambda q: abs(q["pct"] or 0))
        st = range_state(b)[0]
        if es:
            tail = f"{b['label']} {'sobre el techo' if st == 'above' else 'bajo el piso'} previo" if short else \
                f"{b['label']} ya está {'sobre el techo' if st == 'above' else 'bajo el piso'} previo"
        else:
            tail = f"{b['label']} {'above' if st == 'above' else 'below'} the prior {'high' if st == 'above' else 'low'}" if short else \
                f"{b['label']} is already {'above' if st == 'above' else 'below'} the prior {'high' if st == 'above' else 'low'}"
    elif ok:
        top = max(ok, key=lambda q: abs(q["pct"]))
        if abs(top["pct"]) >= 0.05:
            tail = (f"{top['label']} lidera con {fmt_pct(top['pct'])}" if es
                    else f"{top['label']} leads at {fmt_pct(top['pct'])}")
        else:
            tail = "rangos comprimidos antes de la campana" if es else "ranges compressed before the bell"
    if today_events:
        tail = ("carpeta roja USD hoy" if es else "red-folder USD news today") if not tail else \
            tail + (" · carpeta roja USD" if es else " · red-folder USD")
    return mood + ("  ·  " + tail if tail else "")


# ------------------------------------------------------------------ main renderer
def render_card(lang, now_et, quotes, events, cal_status, out_path):
    es = lang == "es"
    today = now_et.date()
    qs = valid_quotes(quotes)
    hi = usd_high(events) if events is not None else []
    todays_ev = [e for e in hi if e["when_et"].date() == today]
    holidays = usd_holidays_today(events, today) if events is not None else []

    # ---- background: parchment + soft vignette + grain
    base = Image.new("RGB", (W, H), CREAM)
    vign = Image.new("L", (W // 4, H // 4), 0)
    vd = ImageDraw.Draw(vign)
    vd.ellipse([-W // 16, -H // 16, W // 4 + W // 16, H // 4 + H // 16], fill=255)
    vign = vign.filter(ImageFilter.GaussianBlur(18)).resize((W, H), Image.BICUBIC)
    darker = Image.new("RGB", (W, H), "#F1E7D2")
    base = Image.composite(base, darker, vign)
    rnd = random.Random(930)
    noise = Image.effect_noise((W, H), 18).convert("L")
    base = Image.blend(base, Image.merge("RGB", (noise, noise, noise)), 0.035)

    big = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(big)

    def B(v):
        return int(round(v * S))

    # double gold hairline frame with corner flourishes
    bd.rounded_rectangle([B(22), B(22), B(W - 22), B(H - 22)], radius=B(18), outline=GOLD, width=B(3))
    bd.rounded_rectangle([B(32), B(32), B(W - 32), B(H - 32)], radius=B(12), outline=GOLD, width=B(1.2))
    for cx, cy, sx, sy in [(32, 32, 1, 1), (W - 32, 32, -1, 1), (32, H - 32, 1, -1), (W - 32, H - 32, -1, -1)]:
        L1, L2 = 46, 30
        bd.line([(B(cx + sx * 10), B(cy + sy * 10)), (B(cx + sx * L1), B(cy + sy * 10))], fill=GOLD_DARK, width=B(2))
        bd.line([(B(cx + sx * 10), B(cy + sy * 10)), (B(cx + sx * 10), B(cy + sy * L1))], fill=GOLD_DARK, width=B(2))
        bd.arc([B(cx + sx * 10 - (0 if sx > 0 else L2)), B(cy + sy * 10 - (0 if sy > 0 else L2)),
                B(cx + sx * 10 + (L2 if sx > 0 else 0)), B(cy + sy * 10 + (L2 if sy > 0 else 0))],
               0, 360, fill=GOLD, width=B(1.2))
        rr = B(4)
        px, py = B(cx + sx * 10), B(cy + sy * 10)
        bd.polygon([(px, py - rr), (px + rr, py), (px, py + rr), (px - rr, py)], fill=GOLD_DARK)

    # ================= layout constants
    MX = 64  # content side margin

    # ---- masthead logo crest
    logo_d = 150
    lx, ly = MX + 6, 50
    try:
        logo = Image.open(LOGO_PATH).convert("RGB")
        logo = logo.resize((logo_d * S, logo_d * S), Image.LANCZOS)
        mask = Image.new("L", (logo_d * S, logo_d * S), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, logo_d * S - 1, logo_d * S - 1], fill=255)
        big.paste(logo, (B(lx), B(ly)), mask)
    except Exception:
        bd.ellipse([B(lx), B(ly), B(lx + logo_d), B(ly + logo_d)], fill=IVORY)
    cx0, cy0 = lx + logo_d / 2, ly + logo_d / 2
    bd.ellipse([B(cx0 - logo_d / 2 - 1), B(cy0 - logo_d / 2 - 1), B(cx0 + logo_d / 2 + 1), B(cy0 + logo_d / 2 + 1)],
               outline=GOLD_DARK, width=B(2.5))
    bd.ellipse([B(cx0 - logo_d / 2 - 7), B(cy0 - logo_d / 2 - 7), B(cx0 + logo_d / 2 + 7), B(cy0 + logo_d / 2 + 7)],
               outline=GOLD, width=B(1.2))

    # ---- date pill (right)
    if es:
        pill_top = DAYS["es"][today.weekday()].upper()
        pill_main = f"{today.day} {MONTHS['es'][today.month - 1].upper()}"
        pill_bot = str(today.year)
    else:
        pill_top = DAYS["en"][today.weekday()].upper()
        pill_main = f"{MONTHS['en'][today.month - 1].upper()} {today.day}"
        pill_bot = str(today.year)
    pw, ph = 176, 124
    px1, py1 = W - MX - pw, 62
    rounded(bd, [B(px1), B(py1), B(px1 + pw), B(py1 + ph)], B(12), fill=IVORY, outline=GOLD, width=B(1.6))
    rounded(bd, [B(px1 + 6), B(py1 + 6), B(px1 + pw - 6), B(py1 + ph - 6)], B(8), outline=GOLD_LIGHT, width=B(1))

    # ---- pulse ribbon
    rib_y0, rib_y1 = 232, 304
    rounded(bd, [B(MX), B(rib_y0), B(W - MX), B(rib_y1)], B(10), fill=RIBBON, outline=RIBBON_LINE, width=B(1.2))

    # ---- asset cards
    card_y0 = 350
    card_h, gap = 118, 13
    rows_bottom = card_y0 + 5 * card_h + 4 * gap
    shadows = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadows)
    for i in range(5):
        y = card_y0 + i * (card_h + gap)
        sd.rounded_rectangle([B(MX + 2), B(y + 4), B(W - MX + 2), B(y + card_h + 5)], radius=B(16),
                             fill=(90, 70, 40, 38))
    radar_y0 = rows_bottom + 26
    radar_y1 = radar_y0 + 196
    sd.rounded_rectangle([B(MX + 2), B(radar_y0 + 4), B(W - MX + 2), B(radar_y1 + 5)], radius=B(16),
                         fill=(90, 70, 40, 38))
    shadows = shadows.filter(ImageFilter.GaussianBlur(B(4)))
    big.alpha_composite(shadows)

    for i in range(5):
        y = card_y0 + i * (card_h + gap)
        rounded(bd, [B(MX), B(y), B(W - MX), B(y + card_h)], B(16), fill=IVORY, outline="#D8C49B", width=B(1.4))
    rounded(bd, [B(MX), B(radar_y0), B(W - MX), B(radar_y1)], B(16), fill=IVORY, outline=GOLD, width=B(1.6))
    rounded(bd, [B(MX + 6), B(radar_y0 + 6), B(W - MX - 6), B(radar_y1 - 6)], B(11), outline=GOLD_LIGHT, width=B(1))

    # range tracks geometry
    TX0, TX1 = 560, 1064          # outer lane incl. breakout gutters
    GUT = 40
    RX0, RX1 = TX0 + GUT, TX1 - GUT   # prior low / prior high positions

    def marker_x(pos):
        # inside the range: map 0..1 onto RX0..RX1.
        # breakouts: the marker centre clears the end cap (>= 20 px out) and travels
        # further into the gutter the more extended the move is (full gutter at 35% of range).
        if pos < 0:
            return RX0 - (20 + (GUT - 22) * min(1.0, -pos / 0.35))
        if pos > 1:
            return RX1 + (20 + (GUT - 22) * min(1.0, (pos - 1) / 0.35))
        return RX0 + (RX1 - RX0) * pos

    for i, q in enumerate(qs):
        y = card_y0 + i * (card_h + gap)
        ty = y + 62
        state, pos = range_state(q) if not q.get("error") else ("na", 0.5)
        bd.rounded_rectangle([B(RX0), B(ty - 6), B(RX1), B(ty + 6)], radius=B(6), fill=TRACK, outline="#D9CCB2",
                             width=B(1))
        # breakout gutters: faint dashed guides beyond prior low / high
        for gx0, gx1 in ((TX0 + 4, RX0 - 4), (RX1 + 4, TX1 - 4)):
            gx = gx0
            while gx < gx1:
                bd.line([(B(gx), B(ty)), (B(min(gx + 5, gx1)), B(ty))], fill="#D9CCB2", width=B(1.5))
                gx += 10
        # quartile ticks
        for k in (0.25, 0.5, 0.75):
            tx = RX0 + (RX1 - RX0) * k
            bd.line([(B(tx), B(ty - 6)), (B(tx), B(ty + 6))], fill="#D3C5A8", width=B(1))
        if state != "na":
            mx = marker_x(pos)
            pct = q.get("pct")
            col = SAGE if (pct or 0) > 0.05 else CORAL if (pct or 0) < -0.05 else GOLD_DARK
            if state == "above":
                bd.line([(B(RX1), B(ty)), (B(mx), B(ty))], fill=GOLD, width=B(5))
            if state == "below":
                bd.line([(B(mx), B(ty)), (B(RX0), B(ty))], fill=GOLD, width=B(5))
            # glow + marker
            bd.ellipse([B(mx - 17), B(ty - 17), B(mx + 17), B(ty + 17)], fill="#F4E8CC")
            bd.ellipse([B(mx - 12), B(ty - 12), B(mx + 12), B(ty + 12)], fill=IVORY, outline=NAVY, width=B(2.2))
            bd.ellipse([B(mx - 6), B(ty - 6), B(mx + 6), B(ty + 6)], fill=col)

    base = Image.alpha_composite(base.convert("RGBA"), big.resize((W, H), Image.LANCZOS)).convert("RGB")
    d = ImageDraw.Draw(base)

    # ================= text (final resolution)
    # masthead title block
    tx = lx + logo_d + 40
    title = "MERCADO 930" if es else "MARKET 930"
    d.text((tx, 52), title, font=font("display", 66, 800), fill=NAVY, anchor="la")
    sub = "EDICIÓN DE APERTURA  ·  NUEVA YORK" if es else "OPENING EDITION  ·  NEW YORK"
    draw_tracked(d, (tx + 4, 146), sub, font("sc", 30), GOLD_DARK, tracking=3.2)

    # date pill text
    pcx = px1 + pw / 2
    draw_tracked(d, (pcx, py1 + 13), pill_top, font("scsemi", 24), TAUPE, tracking=2.5, anchor="ma")
    d.line([(px1 + 40, py1 + 42), (px1 + pw - 40, py1 + 42)], fill=GOLD_LIGHT, width=1)
    d.text((pcx, py1 + 44), pill_main, font=font("display", 36, 700), fill=NAVY, anchor="ma")
    draw_tracked(d, (pcx, py1 + 92), pill_bot, font("scsemi", 22), GOLD_DARK, tracking=3, anchor="ma")

    # pulse ribbon text
    label = "EL PULSO" if es else "THE PULSE"
    lf = font("sc", 30)
    lab_w = tracked_w(d, label, lf, 3)
    lx0 = MX + 26
    mid = (rib_y0 + rib_y1) / 2
    draw_tracked(d, (lx0, mid - 17), label, lf, GOLD_DARK, tracking=3)
    sepx = lx0 + lab_w + 22
    d.line([(sepx, rib_y0 + 16), (sepx, rib_y1 - 16)], fill=GOLD, width=2)
    avail = (W - MX - 26) - (sepx + 22)
    pulse = pulse_line(qs, lang, todays_ev)
    pf_size = 31
    while pf_size > 25 and text_w(d, pulse, font("text", pf_size, 560)) > avail:
        pf_size -= 1
    if text_w(d, pulse, font("text", pf_size, 560)) > avail:
        pulse = pulse_line(qs, lang, todays_ev, short=True)
        while pf_size > 22 and text_w(d, pulse, font("text", pf_size, 560)) > avail:
            pf_size -= 1
    while len(pulse) > 10 and text_w(d, pulse, font("text", pf_size, 560)) > avail:
        pulse = pulse[:-2].rstrip(" ·") + "…"
    d.text((sepx + 22, mid), pulse, font=font("text", pf_size, 560), fill=NAVY, anchor="lm")

    # section kicker above cards
    sess = next((q.get("session_date") for q in qs if not q.get("error") and q.get("session_date")), None)
    if isinstance(sess, str):
        try:
            sess = dt.date.fromisoformat(sess)
        except Exception:
            sess = None
    kick = ("NIVELES DE LA SESIÓN PREVIA" if es else "PRIOR SESSION LEVELS")
    if sess:
        kick += f"  ·  {short_date(sess, lang).upper()}"
    kw = tracked_w(d, kick, font("scsemi", 24), 3)
    ky = card_y0 - 20
    draw_tracked(d, (W / 2, ky - 14), kick, font("scsemi", 24), TAUPE, tracking=3, anchor="ma")
    for sx in (-1, 1):
        x_in = W / 2 + sx * (kw / 2 + 18)
        x_out = W / 2 + sx * (kw / 2 + 150)
        d.line([(x_in, ky), (x_out, ky)], fill=GOLD_LIGHT, width=1)
        diamond(d, x_out + sx * 6, ky, 3.5, GOLD)

    # asset rows
    for i, q in enumerate(qs):
        y = card_y0 + i * (card_h + gap)
        lab = q["label"]
        # left block
        d.text((MX + 30, y + 16), lab, font=font("display", 38, 750), fill=NAVY, anchor="la")
        lw = text_w(d, lab, font("display", 38, 750))
        d.text((MX + 30 + lw + 14, y + 34), NAMES.get(lab, {}).get(lang, ""), font=font("italic", 21, 500),
               fill=TAUPE, anchor="la")
        if q.get("error"):
            d.text((MX + 30, y + 70), "sin lectura" if es else "unavailable", font=font("text", 36, 500),
                   fill=TAUPE, anchor="la")
        else:
            dec = q.get("decimals", 2)
            price_s = fmt_price(q["price"], dec)
            pfnt = font("display", 44, 600)
            d.text((MX + 30, y + 64), price_s, font=pfnt, fill=NAVY, anchor="la")
            pw_ = text_w(d, price_s, pfnt)
            pct = q.get("pct")
            pct_s = fmt_pct(pct) if pct is not None else ("n/d" if es else "n/a")
            if pct is None or abs(pct) <= 0.05:
                fg, bg = TAUPE, "#EFE8DA"
            elif pct > 0:
                fg, bg = SAGE, SAGE_TINT
            else:
                fg, bg = CORAL, CORAL_TINT
            bf = font("sansb", 22)
            bw = text_w(d, pct_s, bf) + 26
            bx0 = MX + 30 + pw_ + 20
            by0 = y + 74
            d.rounded_rectangle([bx0, by0, bx0 + bw, by0 + 36], radius=18, fill=bg)
            d.text((bx0 + bw / 2, by0 + 18), pct_s, font=bf, fill=fg, anchor="mm")

        # right block: header + status tag
        state, pos = range_state(q) if not q.get("error") else ("na", 0.5)
        tag = STATE_TAG[lang][state]
        if state in ("above", "near_high"):
            tfg, tbg = SAGE, SAGE_TINT
        elif state in ("below", "near_low"):
            tfg, tbg = CORAL, CORAL_TINT
        else:
            tfg, tbg = TAUPE, "#EFE8DA"
        tf = font("sansb", 19)
        tw = text_w(d, tag.upper(), tf) + 24
        arrow = "▲ " if state == "above" else "▼ " if state == "below" else ""
        tw += text_w(d, arrow, tf)
        d.rounded_rectangle([TX1 - tw, y + 12, TX1, y + 40], radius=14, fill=tbg)
        d.text((TX1 - tw / 2, y + 26), arrow + tag.upper(), font=tf, fill=tfg, anchor="mm")

        # bar end labels
        ty = y + 62
        if not q.get("error") and state != "na":
            dec = q.get("decimals", 2)
            lo_s = ("Piso  " if es else "Low  ") + fmt_price(q["low"], dec)
            hi_s = ("Techo  " if es else "High  ") + fmt_price(q["high"], dec)
            d.text((RX0, y + 84), lo_s, font=font("sans", 21), fill=TAUPE, anchor="ma")
            d.text((RX1, y + 84), hi_s, font=font("sans", 21), fill=TAUPE, anchor="ma")
            # small end caps
            for ex in (RX0, RX1):
                d.line([(ex, ty - 12), (ex, ty + 12)], fill=GOLD_DARK, width=2)

    # ================= radar
    rcy = radar_y0 + 36
    rtitle = "RADAR DE VOLATILIDAD  ·  USD" if es else "VOLATILITY RADAR  ·  USD"
    rtw = tracked_w(d, rtitle, font("sc", 30), 3.5)
    draw_tracked(d, (W / 2, radar_y0 + 18), rtitle, font("sc", 30), GOLD_DARK, tracking=3.5, anchor="ma")
    for sx in (-1, 1):
        x_in = W / 2 + sx * (rtw / 2 + 22)
        x_out = W / 2 + sx * (rtw / 2 + 120)
        d.line([(x_in, rcy + 2), (x_out, rcy + 2)], fill=GOLD_LIGHT, width=1)
        diamond(d, x_out + sx * 6, rcy + 2, 4, GOLD)

    lines_y = radar_y0 + 72
    if events is None:
        d.text((W / 2, lines_y + 40), "Calendario no disponible — revisa las noticias antes de entrar." if es
               else "Calendar unavailable — check the news before entering.",
               font=font("text", 32, 560), fill=CORAL, anchor="mm")
    elif todays_ev:
        n = len(todays_ev)
        show = todays_ev[:2]
        multi = n > 1
        row_h = 44
        # pre-measure rows so multi-event rows share one left edge (aligned column block)
        prepared = []
        for e in show:
            t = dual_time(e["when_et"])
            name = ev_title(e, lang)
            extra = []
            if e.get("forecast"):
                extra.append(("pron. " if es else "fcst ") + e["forecast"])
            if e.get("previous"):
                extra.append(("ant. " if es else "prev. ") + e["previous"])
            parts_f = font("display", 33 if multi else 40, 700)
            tfnt = font("sansb", 25 if multi else 28)
            exf = font("text", 25, 500)
            fw, gap1, gap2 = 34, 18, 16
            tw_ = text_w(d, t, tfnt)
            nw = text_w(d, "·  " + name, parts_f)
            ex_s = ("(" + " · ".join(extra) + ")") if extra else ""
            ew = (text_w(d, ex_s, exf) + gap2) if ex_s else 0
            total = fw + gap1 + tw_ + gap2 + nw + ew
            if total > W - 2 * MX - 70 and ex_s:
                ex_s = ""
                total = fw + gap1 + tw_ + gap2 + nw
            prepared.append((t, name, ex_s, parts_f, tfnt, exf, tw_, nw, total))
        block_w = max(r_[8] for r_ in prepared)
        block_x = W / 2 - block_w / 2
        for j, e in enumerate(show):
            yy = (lines_y - 4 + j * row_h) if multi else (lines_y + 12)
            t, name, ex_s, parts_f, tfnt, exf, tw_, nw, total = prepared[j]
            fw, gap1, gap2 = 34, 18, 16
            fx = block_x if multi else W / 2 - total / 2
            cy = yy + 16
            fh = 26
            d.rounded_rectangle([fx, cy - fh / 2, fx + fw, cy + fh / 2], radius=4, fill=CORAL)
            d.rounded_rectangle([fx, cy - fh / 2 - 5, fx + 14, cy - fh / 2 + 4], radius=2, fill=CORAL)
            x = fx + fw + gap1
            d.text((x, cy), t, font=tfnt, fill=NAVY, anchor="lm")
            x += tw_ + gap2
            d.text((x, cy - 1), "·  " + name, font=parts_f, fill=CORAL, anchor="lm")
            x += nw + gap2
            if ex_s:
                d.text((x, cy + 1), ex_s, font=exf, fill=TAUPE, anchor="lm")
        note = ("Spreads y barridas en los primeros 5 minutos del dato: espera confirmación." if es
                else "Spreads and sweeps in the first 5 minutes after the release: wait for confirmation.")
        if n > 2:
            note = (f"+{n - 2} más de alto impacto hoy · " if es else f"+{n - 2} more high-impact today · ") + note
        nsize = 23
        while nsize > 16 and text_w(d, note, font("italic", nsize, 500)) > W - 2 * MX - 110:
            nsize -= 1
        nf = font("italic", nsize, 500)
        nw_ = text_w(d, note, nf)
        ny = radar_y1 - 34
        d.text((W / 2 + 8, ny), note, font=nf, fill=CORAL, anchor="mm")
        diamond(d, W / 2 - nw_ / 2 - 8, ny, 5, CORAL)
    else:
        nxt = [e for e in hi if e["when_et"].date() > today or (e["when_et"].date() == today and e["when_et"] > now_et)]
        main = "Día limpio de noticias USD" if es else "Clean day: no USD news"
        if holidays:
            main = ("Feriado en EE. UU.: " if es else "US holiday: ") + holidays[0]
        # sage check medallion
        my = lines_y + 38
        mw = text_w(d, main, font("display", 42, 700))
        total = mw + 58
        sx0 = W / 2 - total / 2
        d.ellipse([sx0, my - 22, sx0 + 44, my + 22], fill=SAGE)
        d.line([(sx0 + 12, my + 1), (sx0 + 19, my + 9), (sx0 + 33, my - 8)], fill=IVORY, width=4, joint="curve")
        d.text((sx0 + 58, my), main, font=font("display", 42, 700), fill=SAGE, anchor="lm")
        if nxt:
            e = nxt[0]
            sub = (("Próximo catalizador:  " if es else "Next catalyst:  ")
                   + f"{short_date(e['when_et'].date(), lang)} · {dual_time(e['when_et'])} · {ev_title(e, lang)}")
        else:
            sub = ("Sin más noticias USD de alto impacto esta semana — hoy manda la estructura del precio." if es
                   else "No further high-impact USD news this week — price structure leads today.")
        d.text((W / 2, radar_y1 - 42), sub, font=font("text", 28, 520), fill=TAUPE, anchor="mm")

    # ================= footer
    fy = radar_y1 + (H - 34 - radar_y1) / 2 + 2
    foot_tag = "Disciplina primero. El dinero llega después." if es else "Discipline first. Money follows."
    f1 = font("sc", 28)
    f2 = font("italic", 25, 500)
    a = "@mercado930"
    sep = "   ◆   "
    wa = text_w(d, a, f1)
    ws = text_w(d, sep, f1)
    wt = text_w(d, foot_tag, f2)
    total = wa + ws + wt
    x = W / 2 - total / 2
    d.text((x, fy), a, font=f1, fill=NAVY, anchor="lm")
    d.text((x + wa, fy), sep, font=f1, fill=GOLD, anchor="lm")
    d.text((x + wa + ws, fy + 1), foot_tag, font=f2, fill=TAUPE, anchor="lm")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    base.save(out_path, "PNG", optimize=True)
    return out_path


if __name__ == "__main__":
    import json
    import sys
    lang = sys.argv[1] if len(sys.argv) > 1 else "es"
    cache = BASE_DIR / "cache"
    quotes = []
    for lab in ORDER:
        p = cache / ("quote_" + lab.replace("/", "") + ".json")
        try:
            q = json.loads(p.read_text())["data"]
            quotes.append(q)
        except Exception:
            quotes.append({"label": lab, "error": True})
    try:
        events = json.loads((cache / "ff_calendar.json").read_text())["data"]
        status = "cached"
    except Exception:
        events, status = None, "unavailable"
    now = dt.datetime.now(ET)
    out = render_card(lang, now, quotes, events, status, cache / f"card_{lang}.png")
    print(out)
