#!/usr/bin/env python3
"""
NY Open Pre-Market Brief -> Telegram (English + Spanish).

Standalone, standard-library-only Python 3.9+. No AI, no paid APIs.
Data: Yahoo Finance v8 chart JSON (prices) + ForexFactory weekly JSON via
faireconomy.media (USD high-impact "red folder" events).

Usage:
  python3 bot.py --dry-run              # fetch live data, print EN + ES, send nothing
  python3 bot.py --dry-run --lang es    # one language only
  python3 bot.py --test-send            # send to configured channel(s) now
  python3 bot.py --send                 # used by cron (skips weekends in ET unless --force)
  python3 bot.py --send --scheduled     # cron guard: only posts during the 9 AM ET hour
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"
ET = ZoneInfo("America/New_York")
AST = ZoneInfo("America/Puerto_Rico")
UA = "Mozilla/5.0"  # Yahoo returns 429 to full browser UA strings sent from urllib; plain works

DEFAULTS = {
    "WHOP_URL": "https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera",
    "CRUCIAL_URL": "https://dashboard.crucialmarkets.com/r/401491",
    "PAMM_URL": "",
    "SHOW_PAMM": "false",
    "SITE_URL": "",
    "TELEGRAM_BOT_TOKEN": "",
    "CHANNEL_ID_EN": "",
    "CHANNEL_ID_ES": "",
}

# label, primary Yahoo symbol, fallback symbol, price decimals
INSTRUMENTS = [
    ("US30", "YM=F", "^DJI", 0),
    ("NAS100", "NQ=F", "^NDX", 0),
    ("SPX500", "ES=F", "^GSPC", 1),
    ("XAU/USD", "GC=F", None, 1),
    ("EUR/USD", "EURUSD=X", None, 4),
]


# ---------------------------------------------------------------- config
def load_env(path: Path) -> dict:
    cfg = dict(DEFAULTS)
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[7:]
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            elif " #" in v:
                v = v.split(" #", 1)[0].strip()
            cfg[k.strip()] = v
    for k in list(cfg):  # real environment variables override .env
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


def truthy(v: str) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "y", "on")


# ---------------------------------------------------------------- http + cache
def log(msg: str) -> None:
    print(f"[{dt.datetime.now(AST):%Y-%m-%d %H:%M:%S} AST] {msg}", file=sys.stderr)


def http_get(url: str, timeout: int = 15, retries: int = 2) -> bytes:
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json,*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            break
        except Exception as e:  # network errors, timeouts
            last = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET failed: {url.split('?')[0]} ({last})")


def cache_write(name: str, data) -> None:
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        tmp = CACHE_DIR / (name + ".tmp")
        tmp.write_text(json.dumps({"saved_at": time.time(), "data": data}), encoding="utf-8")
        tmp.replace(CACHE_DIR / name)
    except Exception as e:
        log(f"cache write failed for {name}: {e}")


def cache_read(name: str, max_age_s: float):
    try:
        obj = json.loads((CACHE_DIR / name).read_text(encoding="utf-8"))
        age = time.time() - obj["saved_at"]
        if age <= max_age_s:
            return obj["data"], age
    except Exception:
        pass
    return None, None


# ---------------------------------------------------------------- market data
def fetch_chart(symbol: str, interval: str = "1d", rng: str = "1mo") -> dict:
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(symbol) + f"?range={rng}&interval={interval}")
    try:
        raw = http_get(url)
    except RuntimeError:
        time.sleep(3)
        raw = http_get(url.replace("query1", "query2"), retries=1)
    payload = json.loads(raw)
    res = (payload.get("chart") or {}).get("result")
    if not res:
        raise RuntimeError(f"no chart result for {symbol}")
    return res[0]


def daily_bars(chart: dict) -> list:
    meta = chart["meta"]
    tz = ZoneInfo(meta.get("exchangeTimezoneName") or "America/New_York")
    q = chart["indicators"]["quote"][0]
    bars = []
    for t, h, l, c in zip(chart.get("timestamp") or [], q["high"], q["low"], q["close"]):
        if h is None or l is None or c is None:
            continue
        # skip flat "quote snapshot" bars (e.g. FX weekend prints where H=L)
        if h == l:
            continue
        bars.append({"date": dt.datetime.fromtimestamp(t, tz).date(), "high": h, "low": l, "close": c})
    return bars


def fx_session_bars(chart: dict) -> list:
    """Spot FX: rebuild daily bars on the New York 17:00 -> 17:00 trading day from
    hourly data, because Yahoo's FX daily 'close' can differ from the actual last price."""
    q = chart["indicators"]["quote"][0]
    days: dict = {}
    for t, h, l, c in zip(chart.get("timestamp") or [], q["high"], q["low"], q["close"]):
        if h is None or l is None or c is None:
            continue
        ny = dt.datetime.fromtimestamp(t, ET)
        sd = (ny + dt.timedelta(hours=7)).date()  # 17:00 NY rolls into the next session date
        if sd.weekday() >= 5:
            continue
        b = days.get(sd)
        if b is None:
            days[sd] = {"date": sd, "high": h, "low": l, "close": c}
        else:
            b["high"], b["low"], b["close"] = max(b["high"], h), min(b["low"], l), c
    return [days[k] for k in sorted(days)]


def build_quote(label: str, symbol: str, decimals: int, chart: dict, now_et: dt.datetime,
                bars: list | None = None) -> dict:
    meta = chart["meta"]
    today_et = now_et.date()
    bars = daily_bars(chart) if bars is None else bars
    if len(bars) < 2:
        raise RuntimeError(f"not enough daily bars for {symbol}")

    price = meta.get("regularMarketPrice")
    # Prior completed session = last bar dated before today (ET). On a weekday morning
    # before the open that is the previous trading day; on weekends it is Friday.
    prior_idx = None
    for i, b in enumerate(bars):
        if b["date"] < today_et:
            prior_idx = i
    if prior_idx is None:
        prior_idx = len(bars) - 1
    if prior_idx == 0:
        prior_idx = 1
    prior = bars[prior_idx]
    prev_close = bars[prior_idx - 1]["close"]
    if price is None:
        price = prior["close"]

    # If a newer bar exists (e.g. futures already trading again Sunday evening), % change
    # is measured from the prior session close; otherwise from the close before it.
    newer = bars[prior_idx + 1:]
    ref = prior["close"] if newer else prev_close
    pct = ((price - ref) / ref * 100.0) if ref else None
    return {
        "label": label, "symbol": symbol, "decimals": decimals,
        "price": price, "high": prior["high"], "low": prior["low"], "close": prior["close"],
        "session_date": prior["date"], "pct": pct, "live_since_close": bool(newer),
    }


def fetch_quote(label: str, sym: str, dec: int, now_et: dt.datetime) -> dict:
    if sym.endswith("=X"):
        try:
            chart = fetch_chart(sym, "1h", "1mo")
            bars = fx_session_bars(chart)
            if len(bars) >= 2:
                return build_quote(label, sym, dec, chart, now_et, bars)
        except Exception as e:
            log(f"{label}: hourly FX fetch failed ({e}); falling back to daily bars")
    return build_quote(label, sym, dec, fetch_chart(sym), now_et)


def get_market(now_et: dt.datetime) -> list:
    out = []
    for label, primary, fallback, dec in INSTRUMENTS:
        quote, err = None, None
        for sym in [s for s in (primary, fallback) if s]:
            try:
                quote = fetch_quote(label, sym, dec, now_et)
                break
            except Exception as e:
                err = e
        cname = "quote_" + label.replace("/", "") + ".json"
        if quote:
            cache_write(cname, {**quote, "session_date": quote["session_date"].isoformat()})
        else:
            cached, age = cache_read(cname, 5 * 86400)
            if cached:
                cached["session_date"] = dt.date.fromisoformat(cached["session_date"])
                cached["stale"] = True
                quote = cached
                log(f"{label}: live fetch failed ({err}); using cached quote from {age/3600:.1f}h ago")
            else:
                log(f"{label}: unavailable ({err})")
        out.append(quote or {"label": label, "error": True})
    return out


# ---------------------------------------------------------------- calendar
def get_calendar() -> tuple[list | None, str]:
    """Returns (events, status) where status is 'live', 'cached' or 'unavailable'."""
    url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
    try:
        data = json.loads(http_get(url, retries=1))
        if not isinstance(data, list):
            raise RuntimeError("unexpected calendar format")
        cache_write("ff_calendar.json", data)
        return data, "live"
    except Exception as e:
        log(f"calendar: live fetch failed ({e})")
        cached, age = cache_read("ff_calendar.json", 7 * 86400)
        if cached:
            log(f"calendar: using cached copy from {age/3600:.1f}h ago")
            return cached, "cached"
        return None, "unavailable"


def usd_high_impact(events: list) -> list:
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


def usd_holidays(events: list) -> list:
    res = []
    for e in events or []:
        if e.get("country") == "USD" and str(e.get("impact", "")).lower() == "holiday":
            try:
                res.append((dt.datetime.fromisoformat(e["date"]).astimezone(ET).date(), e.get("title", "Holiday")))
            except Exception:
                pass
    return res


# ---------------------------------------------------------------- formatting
DAYS = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "es": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
}
MONTHS = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "es": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
}
ES_EVENTS = {
    "Core PCE Price Index m/m": "Índice de precios PCE subyacente m/m",
    "Core PCE Price Index y/y": "Índice de precios PCE subyacente a/a",
    "PCE Price Index m/m": "Índice de precios PCE m/m",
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


def fmt_date(d: dt.date, lang: str, with_day=True) -> str:
    if lang == "es":
        s = f"{d.day} {MONTHS['es'][d.month-1]} {d.year}"
        return f"{DAYS['es'][d.weekday()]} {s}" if with_day else s
    s = f"{MONTHS['en'][d.month-1]} {d.day}, {d.year}"
    return f"{DAYS['en'][d.weekday()]}, {s}" if with_day else s


def fmt_short(d: dt.date, lang: str) -> str:
    if lang == "es":
        return f"{DAYS['es'][d.weekday()][:3]} {d.day} {MONTHS['es'][d.month-1]}"
    return f"{DAYS['en'][d.weekday()][:3]} {MONTHS['en'][d.month-1]} {d.day}"


def fmt_price(v, dec: int) -> str:
    return f"{v:,.{dec}f}"


def fmt_pct(p) -> str:
    if p is None:
        return "n/a"
    return f"{p:+.2f}%"


def fmt_time_dual(when_et: dt.datetime) -> str:
    ast = when_et.astimezone(AST)
    et_s = when_et.strftime("%H:%M")
    if ast.utcoffset() == when_et.utcoffset():
        return f"{et_s} ET/AST"
    return f"{et_s} ET ({ast:%H:%M} AST)"


def esc(s) -> str:
    return html.escape(str(s), quote=False)


def event_title(e: dict, lang: str) -> str:
    t = e.get("title", "")
    return ES_EVENTS.get(t, t) if lang == "es" else t


DAILY_RULES_ES = [
    "No persigas la primera vela de las 9:30. Deja que el mercado barra liquidez y entra con confirmación.",
    "Tu trabajo hoy no es adivinar el techo ni el piso: es ejecutar tu plan con el riesgo ya calculado.",
    "Si tu stop-loss te pone nervioso, tu lotaje es demasiado grande. Ajústalo antes de la campana.",
    "Un solo setup limpio a las 9:45 vale más que cinco operaciones impulsivas antes del mediodía.",
    "No operar también es una posición. Si el rango está sucio, protege tu capital para mañana.",
    "Respeta el máximo y el mínimo de la sesión previa: ahí es donde casi todos tienen sus stops.",
    "Cuando hay carpeta roja en USD, deja pasar los primeros 3 a 5 minutos antes de apretar el gatillo.",
    "Cobra parciales donde el mercado te paga y deja correr el resto sin miedo.",
    "Una pérdida pequeña respetando tu stop es una operación bien hecha. Romper tus reglas es el único error real.",
    "El mercado abre todos los días; tu cuenta solo sobrevive si cuidas el tamaño de cada apuesta.",
]

DAILY_RULES_EN = [
    "Never chase the first 9:30 candle. Let liquidity sweep first, then take the clean retest.",
    "Your job today isn't predicting tops or bottoms—it's executing your plan with pre-defined risk.",
    "If your stop-loss makes you anxious, your lot size is too big. Size down before the bell.",
    "One A+ setup at 9:45 beats five impulsive clicks before noon.",
    "Sitting on your hands is a position. If price action is choppy, protect your capital for tomorrow.",
    "Respect prior session highs and lows—that's where resting liquidity lives.",
    "On red-folder USD releases, let the first 3–5 minutes of spread chaos settle before entering.",
    "Pay yourself into structure and let a runner work stress-free.",
    "A small stop-out inside your rules is a winning execution. Breaking rules is the only real loss.",
    "The bell rings every weekday; survival is simply keeping every loss small.",
]


def market_pulse(quotes: list, lang: str) -> tuple[str, str]:
    es = lang == "es"
    valid = [q for q in quotes if not q.get("error") and q.get("pct") is not None]
    indices = [q for q in valid if q["label"] in ("US30", "NAS100", "SPX500")]
    greens = sum(1 for q in indices if q["pct"] > 0.05)
    reds = sum(1 for q in indices if q["pct"] < -0.05)
    if len(indices) >= 2 and greens == len(indices):
        mood = ("🟢 Apetito por riesgo — los índices llegan en verde a la campana."
                if es else "🟢 Risk-on tone — US indices head into the bell in the green.")
    elif len(indices) >= 2 and reds == len(indices):
        mood = ("🔴 Presión bajista — los índices abren en rojo; ojo con rebotes falsos."
                if es else "🔴 Risk-off pressure — US indices are red; watch for dead-cat bounces.")
    else:
        mood = ("🟡 Pre-mercado mixto — sin dirección clara aún; espera confirmación tras las 9:30."
                if es else "🟡 Mixed pre-market — no clean consensus yet; let 9:30 show its hand.")

    mover = ""
    if valid:
        top = max(valid, key=lambda q: abs(q["pct"]))
        if abs(top["pct"]) >= 0.05:
            mover = (f"🔥 <b>Protagonista:</b> {esc(top['label'])} (<b>{fmt_pct(top['pct'])}</b>) lidera el movimiento."
                     if es else f"🔥 <b>Top mover:</b> {esc(top['label'])} (<b>{fmt_pct(top['pct'])}</b>) leads the tape.")
        else:
            mover = ("⚖️ <b>Rango comprimido:</b> poco movimiento previo; prepárate para expansión a la apertura."
                     if es else "⚖️ <b>Compressed tape:</b> quiet pre-market; watch for expansion off the bell.")
    return mood, mover


def range_tag(q: dict, lang: str) -> str:
    es = lang == "es"
    price, hi, lo = q.get("price"), q.get("high"), q.get("low")
    if price is None or hi is None or lo is None or hi <= lo:
        return ""
    span = hi - lo
    if price > hi:
        return "⚡ Sobre máximo previo" if es else "⚡ Above prior high"
    if price < lo:
        return "⚡ Bajo mínimo previo" if es else "⚡ Below prior low"
    pos = (price - lo) / span
    if pos >= 0.80:
        return "Cerca del techo" if es else "Near prior high"
    if pos <= 0.20:
        return "Cerca del piso" if es else "Near prior low"
    return "En rango medio" if es else "Mid-range"


def instrument_dot(pct) -> str:
    if pct is None:
        return "⚪"
    if pct > 0.05:
        return "🟢"
    if pct < -0.05:
        return "🔴"
    return "⚪"


def levels_cards(quotes: list, lang: str) -> list[str]:
    es = lang == "es"
    out = []
    for q in quotes:
        if q.get("error"):
            out.append(f"⚪ <b>{esc(q['label'])}</b> · <i>sin lectura</i>" if es
                       else f"⚪ <b>{esc(q['label'])}</b> · <i>unavailable</i>")
            continue
        d = q["decimals"]
        dot = instrument_dot(q["pct"])
        tag = range_tag(q, lang)
        tag_s = f" · <i>{esc(tag)}</i>" if tag else ""
        out.append(
            f"{dot} <b>{esc(q['label'])}</b>  <code>{fmt_price(q['price'], d)}</code>  <b>({fmt_pct(q['pct'])})</b>\n"
            + (f"   └ Techo <code>{fmt_price(q['high'], d)}</code> · Piso <code>{fmt_price(q['low'], d)}</code>{tag_s}"
               if es else
               f"   └ High <code>{fmt_price(q['high'], d)}</code> · Low <code>{fmt_price(q['low'], d)}</code>{tag_s}")
        )
    return out


def build_buttons(lang: str, cfg: dict) -> dict:
    es = lang == "es"
    rows = [[
        {"text": "📈 Setup Vector Games" if es else "📈 Vector Games Setup", "url": cfg["WHOP_URL"]},
        {"text": "🏦 Demo Crucial Markets" if es else "🏦 Crucial Markets Demo", "url": cfg["CRUCIAL_URL"]},
    ]]
    row2 = []
    if cfg.get("SITE_URL"):
        row2.append({"text": "🧮 Calculadora de Lotaje" if es else "🧮 Lot Size Calculator", "url": cfg["SITE_URL"]})
    if truthy(cfg.get("SHOW_PAMM", "")):
        row2.append({"text": "🤝 PAMM Coach Zuri" if es else "🤝 Coach Zuri PAMM", "url": cfg.get("PAMM_URL") or cfg["CRUCIAL_URL"]})
    if row2:
        rows.append(row2)
    return {"inline_keyboard": rows}


def _state(q: dict) -> str:
    price, hi, lo = q.get("price"), q.get("high"), q.get("low")
    if q.get("error") or price is None or hi is None or lo is None or hi <= lo:
        return "na"
    if price > hi:
        return "above"
    if price < lo:
        return "below"
    pos = (price - lo) / (hi - lo)
    if pos >= 0.80:
        return "near_high"
    if pos <= 0.20:
        return "near_low"
    return "mid"


def _visible_len(html_text: str) -> int:
    """Telegram counts caption length after parsing entities (tags don't count)."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", html_text)))


def build_message(lang: str, now_et: dt.datetime, quotes: list, events, cal_status: str, cfg: dict) -> str:
    """Short, punchy trader caption for the cover card (well under Telegram's 1024-char limit)."""
    es = lang == "es"
    today = now_et.date()
    ok = [q for q in quotes if not q.get("error") and q.get("price") is not None]
    idx = [q for q in ok if q["label"] in ("US30", "NAS100", "SPX500")]
    todays_ev = []
    nxt = []
    if events is not None:
        hi_ev = usd_high_impact(events)
        todays_ev = [e for e in hi_ev if e["when_et"].date() == today]
        nxt = [e for e in hi_ev if e["when_et"].date() > today]

    breakouts = [q for q in ok if _state(q) in ("above", "below")]
    top = max(ok, key=lambda q: abs(q.get("pct") or 0)) if ok else None
    # standout: the strongest breakout, else the biggest mover
    star = max(breakouts, key=lambda q: abs(q.get("pct") or 0)) if breakouts else top
    d = star["decimals"] if star else 0

    # ---------------- hook
    if star and _state(star) == "above":
        hook = (f"⚡ {star['label']} ya cotiza SOBRE el techo de la sesión previa." if es
                else f"⚡ {star['label']} is already trading ABOVE the prior session high.")
    elif star and _state(star) == "below":
        hook = (f"⚡ {star['label']} ya cotiza BAJO el piso de la sesión previa." if es
                else f"⚡ {star['label']} is already trading BELOW the prior session low.")
    elif todays_ev:
        names = " + ".join(event_title(e, lang) for e in todays_ev[:2])
        hook = (f"🔴 Carpeta roja hoy: {names} a las {todays_ev[0]['when_et']:%H:%M} ET." if es
                else f"🔴 Red folder today: {names} at {todays_ev[0]['when_et']:%H:%M} ET.")
    elif top and abs(top.get("pct") or 0) >= 0.75:
        up = top["pct"] > 0
        hook = ((f"🔥 {top['label']} se dispara {fmt_pct(top['pct'])} antes de la campana." if up
                 else f"🔥 {top['label']} cae {fmt_pct(top['pct'])} antes de la campana.") if es else
                (f"🔥 {top['label']} jumps {fmt_pct(top['pct'])} ahead of the bell." if up
                 else f"🔥 {top['label']} slides {fmt_pct(top['pct'])} ahead of the bell."))
    elif top and max(abs(q.get("pct") or 0) for q in ok) < 0.20:
        hook = ("⚖️ Pre-mercado comprimido: la apertura puede romper con fuerza." if es
                else "⚖️ Compressed pre-market: the open could break out hard.")
    elif top:
        greens = sum(1 for q in idx if (q.get("pct") or 0) > 0.05)
        if idx and greens == len(idx):
            hook = (f"☀️ Los índices llegan en verde y {top['label']} marca el ritmo." if es
                    else f"☀️ Indices head in green, and {top['label']} sets the pace.")
        elif idx and greens == 0:
            hook = (f"🌧️ Los índices llegan en rojo; {top['label']} lidera el movimiento." if es
                    else f"🌧️ Indices head in red; {top['label']} leads the move.")
        else:
            hook = (f"🧭 Pre-mercado mixto: {top['label']} es quien se mueve ({fmt_pct(top['pct'])})." if es
                    else f"🧭 Mixed pre-market: {top['label']} is the one moving ({fmt_pct(top['pct'])}).")
    else:
        hook = ("🔔 La campana de Nueva York está por sonar." if es else "🔔 The New York bell is about to ring.")

    # ---------------- where the action is
    if star:
        st = _state(star)
        lab = esc(star["label"])
        hi_s, lo_s = fmt_price(star["high"], d), fmt_price(star["low"], d)
        px_s = fmt_price(star["price"], d)
        pct_s = fmt_pct(star.get("pct"))
        if st == "above":
            action = (f"<b>{lab}</b> ({pct_s}) supera <b>{hi_s}</b>. Si ese techo aguanta como soporte tras las 9:30, hay continuación; si lo pierde, fue trampa."
                      if es else
                      f"<b>{lab}</b> ({pct_s}) is above <b>{hi_s}</b>. If that high holds as support after 9:30, continuation; if it loses it, it was a trap.")
        elif st == "below":
            action = (f"<b>{lab}</b> ({pct_s}) perfora <b>{lo_s}</b>. Si ese piso aguanta como resistencia tras las 9:30, sigue la presión; si lo recupera, fue barrida."
                      if es else
                      f"<b>{lab}</b> ({pct_s}) is below <b>{lo_s}</b>. If that low holds as resistance after 9:30, pressure continues; if it reclaims it, it was a sweep.")
        elif st == "near_high":
            action = (f"<b>{lab}</b> ({pct_s}) está pegado al techo de <b>{hi_s}</b>. Un cierre por encima abre camino; un rechazo devuelve el precio al rango."
                      if es else
                      f"<b>{lab}</b> ({pct_s}) is pressing the <b>{hi_s}</b> high. A push above opens room; a rejection sends price back into the range.")
        elif st == "near_low":
            action = (f"<b>{lab}</b> ({pct_s}) está pegado al piso de <b>{lo_s}</b>. Si lo pierde, se acelera la caída; si rebota, vuelve al centro del rango."
                      if es else
                      f"<b>{lab}</b> ({pct_s}) is leaning on the <b>{lo_s}</b> low. Losing it speeds up the drop; a bounce returns price to mid-range.")
        else:
            action = (f"<b>{lab}</b> ({pct_s}) cotiza en <b>{px_s}</b>, dentro del rango <b>{lo_s} – {hi_s}</b>. Los extremos son las zonas a vigilar."
                      if es else
                      f"<b>{lab}</b> ({pct_s}) trades at <b>{px_s}</b>, inside the <b>{lo_s} – {hi_s}</b> range. The edges are the zones to watch.")
    else:
        action = ("Sin lectura de precios ahora mismo; revisa tu plataforma antes de la apertura." if es
                  else "No price reading right now; check your platform before the open.")

    # ---------------- today's trap
    ext = None
    for q in breakouts:
        span = q["high"] - q["low"]
        beyond = (q["price"] - q["high"]) if _state(q) == "above" else (q["low"] - q["price"])
        if span > 0 and beyond / span >= 0.25:
            ext = q
            break
    if todays_ev:
        trap = (f"Entrar justo cuando sale el dato de las {todays_ev[0]['when_et']:%H:%M} ET: el spread se dispara y las mechas barren stops en ambos lados."
                if es else
                f"Jumping in right as the {todays_ev[0]['when_et']:%H:%M} ET release hits: spreads spike and wicks sweep stops on both sides.")
    elif ext:
        trap = (f"Perseguir a {esc(ext['label'])} lejos de su nivel roto: ahí el riesgo es grande y el recorrido que queda, corto."
                if es else
                f"Chasing {esc(ext['label'])} far from its broken level: lots of risk, little room left to run.")
    elif breakouts:
        trap = (f"Dar por buena la ruptura de {esc(breakouts[0]['label'])} antes de las 9:30: el pre-mercado tiene poca liquidez y abundan las falsas rupturas."
                if es else
                f"Trusting the {esc(breakouts[0]['label'])} breakout before 9:30: pre-market liquidity is thin and false breaks are common.")
    elif ok and all(_state(q) in ("mid", "na") for q in ok):
        trap = ("Operar en el centro del rango: ni ventaja ni recorrido claro, solo comisiones y desgaste."
                if es else
                "Trading the middle of the range: no edge, no clear room, just fees and chop.")
    else:
        trap = ("Confundir el movimiento del pre-mercado con la tendencia del día: espera la reacción en techo o piso tras la campana."
                if es else
                "Mistaking the pre-market drift for the day's trend: wait for the reaction at the high or low after the bell.")

    rules = DAILY_RULES_ES if es else DAILY_RULES_EN
    rule = rules[today.toordinal() % len(rules)]

    L = [f"<b>{hook}</b>", ""]
    L.append(f"🎯 <b>{'Dónde está la acción:' if es else 'Where the action is:'}</b> {action}")
    L.append(f"⚠️ <b>{'La trampa de hoy:' if es else 'Today’s trap:'}</b> {esc(trap)}")
    L.append(f"☕ <b>{'Plan en 1 línea:' if es else 'Plan in 1 line:'}</b> <i>{esc(rule)}</i>")
    L.append("")
    L.append("— @mercado930")
    L.append("<i>" + ("Contenido educativo, no es asesoría financiera. Botones con enlaces de afiliado." if es
                      else "Educational content, not financial advice. Buttons include affiliate links.") + "</i>")
    msg = "\n".join(L)
    if _visible_len(msg) > 880:  # safety: drop the rule line rather than exceed the caption limit
        L = [x for i, x in enumerate(L) if i != 3]
        msg = "\n".join(L)
    return msg


# ---------------------------------------------------------------- telegram
def send_telegram(token: str, chat_id: str, text: str, reply_markup: dict | None = None) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }
    if reply_markup:
        payload["reply_markup"] = json.dumps(reply_markup)
    body = urllib.parse.urlencode(payload).encode()
    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"Telegram HTTP {e.code}: {detail}")
    if not resp.get("ok"):
        raise RuntimeError(f"Telegram error: {resp}")


def send_telegram_photo(token: str, chat_id: str, image_path, caption: str,
                        reply_markup: dict | None = None) -> None:
    """sendPhoto via multipart/form-data using only the standard library."""
    import uuid
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    boundary = "----Mercado930" + uuid.uuid4().hex
    fields = {"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"}
    if reply_markup:
        fields["reply_markup"] = json.dumps(reply_markup)
    body = bytearray()
    for k, v in fields.items():
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n").encode("utf-8")
        body += str(v).encode("utf-8") + b"\r\n"
    img = Path(image_path)
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{img.name}\"\r\n"
             "Content-Type: image/png\r\n\r\n").encode("utf-8")
    body += img.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(url, data=bytes(body), headers={
        "User-Agent": UA, "Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            resp = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"Telegram HTTP {e.code}: {detail}")
    if not resp.get("ok"):
        raise RuntimeError(f"Telegram error: {resp}")


def render_cover(lang: str, now_et: dt.datetime, quotes: list, events, cal_status: str):
    """Render the vintage cover card; returns the PNG path or None if rendering failed."""
    try:
        sys.path.insert(0, str(BASE_DIR))
        from render_card import render_card
        CACHE_DIR.mkdir(exist_ok=True)
        return render_card(lang, now_et, quotes, events, cal_status, CACHE_DIR / f"card_{lang}.png")
    except Exception as e:
        log(f"{lang}: cover card rendering failed ({e}); falling back to text post")
        return None


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description="NY Open pre-market brief for Telegram (EN/ES)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print messages, send nothing (default)")
    mode.add_argument("--test-send", action="store_true", help="send now to configured channel(s)")
    mode.add_argument("--send", action="store_true", help="send (cron mode; skips weekends in ET)")
    ap.add_argument("--lang", choices=["en", "es", "both"], default="both")
    ap.add_argument("--scheduled", action="store_true",
                    help="with --send: only post if it is the 9 AM hour in New York (DST-safe cron guard)")
    ap.add_argument("--force", action="store_true", help="with --send: post even on weekends")
    ap.add_argument("--env", default=str(BASE_DIR / ".env"), help="path to .env file")
    args = ap.parse_args()

    cfg = load_env(Path(args.env))
    now_et = dt.datetime.now(ET)

    if args.send:
        if now_et.weekday() >= 5 and not args.force:
            log("weekend in New York; nothing to post")
            return 0
        if args.scheduled and now_et.hour != 9:
            log(f"scheduled guard: New York time is {now_et:%H:%M}, not the 9 AM hour; skipping")
            return 0

    quotes = get_market(now_et)
    events, cal_status = get_calendar()
    ok_quotes = sum(1 for q in quotes if not q.get("error"))
    log(f"market data: {ok_quotes}/{len(quotes)} instruments | calendar: {cal_status}")

    langs = ["en", "es"] if args.lang == "both" else [args.lang]
    msgs = {lg: build_message(lg, now_et, quotes, events, cal_status, cfg) for lg in langs}
    cards = {lg: render_cover(lg, now_et, quotes, events, cal_status) for lg in langs}

    if not (args.send or args.test_send):
        for lg in langs:
            print(f"===== {'ENGLISH' if lg == 'en' else 'SPANISH'} (Telegram photo caption preview) =====")
            print(f"Cover card: {cards[lg] if cards[lg] else 'FAILED (would fall back to text post)'}")
            print(msgs[lg])
            print(f"[caption: {len(msgs[lg])} chars raw, {_visible_len(msgs[lg])} chars visible; limit 1024]")
            print()
        return 0 if ok_quotes else 1

    token = cfg.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        log("TELEGRAM_BOT_TOKEN is not set in .env; nothing sent")
        return 2
    failures = 0
    sent = 0
    for lg in langs:
        chat = cfg.get(f"CHANNEL_ID_{lg.upper()}", "").strip()
        if not chat:
            log(f"{lg}: CHANNEL_ID_{lg.upper()} not set; skipped")
            continue
        buttons = build_buttons(lg, cfg)
        try:
            if cards[lg]:
                try:
                    send_telegram_photo(token, chat, cards[lg], msgs[lg], buttons)
                    log(f"{lg}: photo sent to {chat}")
                except Exception as e:
                    log(f"{lg}: photo send failed ({e}); falling back to text post")
                    send_telegram(token, chat, msgs[lg], buttons)
                    log(f"{lg}: text sent to {chat}")
            else:
                send_telegram(token, chat, msgs[lg], buttons)
                log(f"{lg}: text sent to {chat}")
            sent += 1
        except Exception as e:
            failures += 1
            log(f"{lg}: send failed: {e}")
    if sent == 0 and failures == 0:
        log("no channels configured; nothing sent")
        return 2
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
