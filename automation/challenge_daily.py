#!/usr/bin/env python3
"""Daily CLI for the standalone VG Sniper demo challenge series."""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (ROOT, HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import challenge_series as cs
import multiclip_publish as mp

REPO = "andygold777/mercado930"
WORKFLOW = "challenge-publish.yml"
CHANNEL = "UCMMRqgos55yR-7Eu-t7Fd7A"
FIRST_DAILY_DATE = dt.date(2026, 12, 30)  # Approved public series begins with Day 3.
TRACKER_ES = (
    "https://207-246-95-46.sslip.io/go/empieza"
    "?utm_source=youtube&utm_medium=short&utm_campaign=reto500"
)
ES_MONTHS = ("", "enero", "febrero", "marzo", "abril", "mayo", "junio",
             "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")
EN_MONTHS = ("", "January", "February", "March", "April", "May", "June",
             "July", "August", "September", "October", "November", "December")


def read_json(path: Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError(f"Expected JSON object: {path}")
    return data


def write_json(path: Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_ledger(path: Path | None = None) -> dict[str, Any]:
    """Fail closed if the shared ledger is missing or corrupt."""
    p = Path(path or mp.DEFAULT_STATE_PATH)
    data = read_json(p)
    if not isinstance(data.get("days"), dict) or not isinstance(data.get("used_clip_keys"), dict):
        raise RuntimeError(f"Invalid publishing ledger: {p}")
    return data


def published_episode(state: dict[str, Any], episode_date: str) -> dict[str, Any] | None:
    item = (state.get("challenge_episodes") or {}).get(episode_date)
    if item and item.get("youtube_video_id"):
        return item
    entries = list((state.get("used_clip_keys") or {}).values())
    for day in (state.get("days") or {}).values():
        if isinstance(day, list):
            entries.extend(day)
    for e in entries:
        if not isinstance(e, dict):
            continue
        if (
            e.get("episode_date") == episode_date and e.get("render_mode") == "challenge_episode"
        ) or (
            str(e.get("video_id") or "").startswith("challenge_")
            and str(e.get("video_id") or "").endswith("_" + episode_date)
        ):
            return e
    return None


def is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and (d.month, d.day) not in cs.US_MARKET_HOLIDAYS


def next_trading_day(d: dt.date) -> dt.date:
    n = d + dt.timedelta(days=1)
    while not is_trading_day(n):
        n += dt.timedelta(days=1)
    return n


def et_now(now: dt.datetime | None = None) -> dt.datetime:
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    return now.astimezone(ZoneInfo("America/New_York"))


def session_complete(d: dt.date, stats: dict[str, Any], now: dt.datetime | None = None) -> bool:
    et = et_now(now)
    if d < et.date():
        return True
    if d > et.date():
        return False
    health = (stats.get("broker") or {}).get("health") or {}
    # The strategy trades the New York opening; wait until midday ET.
    return et.time() >= dt.time(12, 0) and int(health.get("openPositions") or 0) == 0


def find_next_date(stats: dict[str, Any], state: dict[str, Any], *,
                   now: dt.datetime | None = None) -> dt.date | None:
    """Oldest completed, unpublished trading day in the approved public series."""
    d = FIRST_DAILY_DATE
    today = et_now(now).date()
    while d <= today:
        if is_trading_day(d) and not published_episode(state, d.isoformat()):
            return d if session_complete(d, stats, now) else None
        d += dt.timedelta(days=1)
    return None


def fetch_trade_times(episode_date: str, ssh_host: str = cs.DEFAULT_SSH_HOST) -> list[dict[str, str]]:
    """Read only sanitized entry/exit times from the remote journal."""
    d = dt.date.fromisoformat(episode_date)
    script = r"""
const fs = require('fs');
const day = __DAY__;
const rows = fs.readFileSync('/opt/vg-sniper/trades_journal.jsonl','utf8')
 .split('\n').filter(x=>x.trim()).map(x=>JSON.parse(x));
const out = rows.filter(t => (t.dateEt || String(t.tsUtc || '').slice(0,10)) === day)
 .map(t => ({symbol:String(t.symbol||'').toUpperCase(), side:String(t.side||'').toUpperCase(),
             opened:t.openedAtUtc || null, closed:t.closedAtUtc || null}));
process.stdout.write(JSON.stringify(out));
""".replace("__DAY__", json.dumps(d.isoformat()))
    proc = subprocess.run(
        ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", ssh_host, "node", "-"],
        input=script, capture_output=True, text=True, timeout=30,
    )
    if proc.returncode:
        raise RuntimeError("Could not read sanitized VG Sniper trade times")
    tz = dt.timezone(cs._et_offset_for_date(d))
    out = []
    for row in json.loads(proc.stdout):
        if not row.get("opened") or not row.get("closed"):
            raise RuntimeError("Trade is missing its real entry or exit time; refusing to invent chart markers")
        times = []
        for key in ("opened", "closed"):
            t = dt.datetime.fromisoformat(str(row[key]).replace("Z", "+00:00"))
            if t.tzinfo is None:
                raise RuntimeError("Trade timestamp has no timezone")
            local = t.astimezone(tz)
            if local.date() != d:
                raise RuntimeError("Trade timestamp is outside the episode date")
            times.append(local.strftime("%H:%M"))
        out.append({
            "symbol": str(row["symbol"]), "side": str(row["side"]),
            "entry_time_et": times[0], "exit_time_et": times[1],
        })
    return out


def _minute(s: str) -> int:
    h, m = map(int, s.split(":"))
    return h * 60 + m


def _clock(n: int) -> str:
    n = max(0, min(24 * 60 - 1, n))
    return f"{n // 60:02d}:{n % 60:02d}"


def date_label(d: dt.date, lang: str) -> str:
    if lang == "es":
        return f"{d.day} de {ES_MONTHS[d.month]} de {d.year}"
    return f"{EN_MONTHS[d.month]} {d.day}, {d.year}"


def make_script(sb: dict[str, Any], spec: dict[str, Any], candles: dict[str, Any], lang: str) -> str:
    nar = cs.build_challenge_narration(
        sb, lang=lang, entry_time_et=spec["entry_time_et"],
        exit_time_et=spec["exit_time_et"], candle_data=candles,
    )
    sec = dict(nar["sections"])
    day = int(sb["day_number"])
    d = dt.date.fromisoformat(sb["episode_date"])
    if sb["outcome_kind"] == "no_trade":
        if lang == "es":
            hooks = [
                f"Día {day} del reto demo de 500 dólares: hoy no hice ni una sola operación... y eso también es operar bien.",
                f"¿Un día sin operar también cuenta? Día {day} del reto demo de 500 dólares... mira lo que pasó.",
                f"Día {day} del reto demo: cero operaciones hoy. ¿Sabes por qué esperar también forma parte del plan?",
            ]
            sec.update(
                hook=hooks[day % len(hooks)],
                trade=f"El registro de ese día no muestra operaciones. Este es el gráfico de US30 durante la apertura de Nueva York.",
                post="Si no hay una entrada válida según tu plan, puedes quedarte fuera. Antes de cada sesión, anota cuándo entrarías y dónde saldrías. Esperar evita operar por aburrimiento.",
                rules="Sigo las mismas reglas: 1% de riesgo por operación, límite diario de 2% y máximo 2 operaciones. Hoy usé 0 de 2.",
            )
        else:
            hooks = [
                f"Day {day} of the 500 dollar demo challenge: zero trades today... and waiting is part of the plan too.",
                f"Can a trading day end without a single trade? Day {day} of the demo challenge... let me show you.",
                f"Day {day} of the demo challenge, and I made no trades. Here's why waiting can be the right decision.",
            ]
            sec.update(
                hook=hooks[day % len(hooks)],
                trade=f"On {EN_MONTHS[d.month]} {d.day}, the trading log shows no trades. This is the US30 chart from the New York open.",
                post="If there is no valid entry under your plan, you can stay out. Write down your entry and exit rules before each session. Waiting keeps you from trading out of boredom.",
                rules="Same rules as always: 1% risk per trade, a 2% daily loss limit, and two trades maximum. Today I used zero of two.",
            )
    else:
        words = sum(len(v.split()) for v in sec.values())
        if words < 98:
            extra = (
                "Antes de entrar, define cuánto puedes perder y respeta esa decisión cuando el precio se mueva. "
                if lang == "es" else
                "Before entering, decide how much you can lose, and respect that decision once price starts moving. "
            )
            sec["rules"] = extra + sec["rules"]
        if int(sb["trades_taken"]) > 1:
            sec["post"] += (
                " El gráfico muestra la primera operación del día."
                if lang == "es" else " The chart shows the first trade of the day."
            )
    if next_trading_day(d) != d + dt.timedelta(days=1):
        sec["cta"] = (
            f"Empieza en 3 pasos, enlace en el perfil. Cuenta demo. Solo educativo. "
            f"¿Qué pasa en el Día {day + 1}? Te espero en la próxima sesión a las 9:30."
            if lang == "es" else
            f"Start in 3 steps, link in profile. Demo account, educational only. "
            f"What happens on Day {day + 1}? See you next session at 9:30."
        )
    return " ".join(sec[k] for k in ("hook", "trade", "post", "balance", "rules", "cta"))


def validate_es(title: str, description: str) -> None:
    text = title + "\n" + description
    cs.assert_no_private_data(text, context="challenge_daily_es")
    errors = mp.validate_spanish_copy(title, context="title") + mp.validate_spanish_copy(description, context="description")
    if errors:
        raise ValueError("; ".join(errors))
    if not title or len(title) > 100:
        raise ValueError("YouTube title must contain 1 to 100 characters")
    if description.count("Solo educativo.") != 1:
        raise ValueError("Description must contain exactly one 'Solo educativo.'")
    for required in ("Cuenta demo", "enlace en el perfil", TRACKER_ES, cs.AFFILIATE_DISCLOSURE_ES):
        if required.lower() not in description.lower():
            raise ValueError(f"Description missing required text: {required}")
    if cs.me._PROFIT_PROMISE_RE.search(text):
        raise ValueError("Profit promise detected")
    if "t.me/" in text.lower() or "telegram.me/" in text.lower():
        raise ValueError("Telegram links are not allowed in challenge descriptions")


def validate_en(caption: str) -> None:
    cs.assert_no_private_data(caption, context="challenge_daily_en")
    stripped = re.sub(r"https?://\S+", " ", caption)
    leaks = cs.me._find_editorial_residual_spanish(stripped)
    if leaks:
        raise ValueError(f"Spanish leak in English caption: {leaks}")
    if caption.count("Educational only.") != 1:
        raise ValueError("Caption must contain exactly one 'Educational only.'")
    for required in ("link in profile", cs.AFFILIATE_DISCLOSURE_EN):
        if required not in caption:
            raise ValueError(f"English caption missing: {required}")
    if cs.me._PROFIT_PROMISE_RE.search(caption):
        raise ValueError("Profit promise detected")


def build_metadata(sb: dict[str, Any]) -> dict[str, Any]:
    n = int(sb["day_number"])
    d = dt.date.fromisoformat(sb["episode_date"])
    outcome = sb["outcome_kind"]
    es_amount = cs._rounded_dollars(sb["day_pnl_usd"], "es")
    en_amount = cs._rounded_dollars(sb["day_pnl_usd"], "en")
    if outcome == "stop_respected":
        choices = [
            (f"Perdí {es_amount} y respeté mi salida: Día {n} del reto demo de $500",
             f"I lost {en_amount} and respected my stop. Day {n} of the $500 demo challenge."),
            (f"¿Qué pasó después de mi salida? Día {n} del reto demo de $500",
             f"What happened after my exit? Day {n} of the $500 demo challenge."),
        ]
        es_lesson = f"Perdí {es_amount}, pero respeté mi salida en lugar de dejar crecer la pérdida."
        en_lesson = f"I lost {en_amount}, but respected my exit instead of letting the loss grow."
    elif outcome == "no_trade":
        choices = [
            (f"¿Un día sin operar puede ser un buen día? Día {n} del reto demo de $500",
             f"Can a day with no trades be a good day? Day {n} of the $500 demo challenge."),
            (f"Cero operaciones hoy: Día {n} del reto demo de $500",
             f"Zero trades today: Day {n} of the $500 demo challenge."),
        ]
        es_lesson = "Ese día no hubo operaciones. Esperar también forma parte de seguir un plan."
        en_lesson = "There were no trades that day. Waiting is also part of following a plan."
    elif outcome in ("target_hit", "green_day"):
        choices = [
            (f"¿Cuándo cerrar la sesión? Día {n} del reto demo de $500",
             f"When should you end a trading session? Day {n} of the $500 demo challenge."),
            (f"Día {n} del reto demo de $500: así terminó la sesión del {d.day} de {ES_MONTHS[d.month]}",
             f"Day {n} of the $500 demo challenge: how the {EN_MONTHS[d.month]} {d.day} session ended."),
        ]
        es_lesson = "La sesión terminó en positivo. Un día no permite predecir los siguientes."
        en_lesson = "The session ended positive. One day does not predict the next ones."
    else:
        choices = [
            (f"Así se aplicaron las reglas: Día {n} del reto demo de $500",
             f"How the rules applied: Day {n} of the $500 demo challenge."),
            (f"¿Qué harías tú en esta sesión? Día {n} del reto demo de $500",
             f"What would you do in this session? Day {n} of the $500 demo challenge."),
        ]
        es_lesson = "Repaso de la sesión y de las reglas de gestión del riesgo."
        en_lesson = "A review of the session and its risk management rules."

    title, en_title = choices[n % 2]
    if sb["episode_date"] == "2026-12-30" and n == 3:
        title = "Perdí 5 dólares y fue lo mejor: Día 3 del reto demo de $500"
        es_lesson = "Tras respetar mi salida en US30, el precio siguió cayendo. Mira lo que pasó después."
        en_title = "I lost about $5, and it was the best thing that could happen. Day 3 of the $500 demo challenge."
        en_lesson = "After my US30 trade hit its stop, price kept falling. See what happened next."

    description = "\n".join([
        es_lesson,
        "",
        f"Reto demo $500 con las reglas de Zuri · Día {n} · Sesión del {date_label(d, 'es')}",
        "Resultado del día: " + cs._fmt_signed_usd(float(sb["day_pnl_usd"]))
        + " | Saldo: $" + f"{float(sb['balance_usd']):.2f}",
        f"Operaciones: {int(sb['trades_taken'])}/{int(sb.get('max_trades_per_day', 2))}",
        "",
        "Reglas: 1% de riesgo máximo por operación, meta diaria de +1%, máximo 2 operaciones al día y límite diario de pérdida de 2%.",
        "",
        "Empieza en 3 pasos (enlace en el perfil):",
        TRACKER_ES,
        "",
        cs.AFFILIATE_DISCLOSURE_ES,
        "Cuenta demo. Solo educativo.",
        "#Shorts #Mercado930 #RetoDemo500 #US30 #GestionDeRiesgo",
    ])
    caption = "\n".join([
        en_title,
        en_lesson,
        f"Demo account, following Zuri's rules. Session: {date_label(d, 'en')}.",
        "Start in 3 steps: link in profile.",
        cs.AFFILIATE_DISCLOSURE_EN,
        "Educational only.",
        "#RiskManagement #US30 #DayTrading #NYOpen #TradingDiscipline",
    ])
    title = title[:100]
    validate_es(title, description)
    validate_en(caption)
    return {
        "title": title,
        "description": description,
        "tags": ["Mercado 930", "Reto demo 500", "Vector Games", "US30", "NAS100", "gestión de riesgo"],
        "category_id": "27",
        "tiktok_title": en_title[:90],
        "tiktok_caption": caption,
    }


def run(cmd: list[str], *, check: bool = True, capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, text=True, capture_output=capture, check=check)


def sync_main() -> None:
    branch = run(["git", "branch", "--show-current"]).stdout.strip()
    if branch != "main":
        raise RuntimeError("Publishing must run from an up-to-date main checkout; use --dry-run elsewhere")
    run(["git", "pull", "--ff-only", "origin", "main"])
    dirty = run(["git", "status", "--porcelain", "--", "automation/state/multiclip_published.json",
                 "automation/state/challenge_playlist_state.json"]).stdout.strip()
    if dirty:
        raise RuntimeError("Local publishing ledger has uncommitted changes; commit or reconcile them first")


def summarize_plan(out: Path, plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "prepared",
        "episode_date": plan["episode_date"],
        "day_number": plan["day_number"],
        "episode_dir": str(out),
        "remaining_daily_slots": mp.remaining_daily_slots(),
        "title": plan["metadata"]["title"],
        "higgsfield": {
            "model": cs.HIGGSFIELD_AUDIO_MODEL,
            "use_case": "voiceover",
            "voice_type": "preset",
            "voice_id": cs.HIGGSFIELD_VOICE_ID_ES,
            "voice": cs.HIGGSFIELD_VOICE_NAME,
        },
        "scripts": {lang: str(out / f"script_{lang}.txt") for lang in ("es", "en")},
        "tts": {lang: str(out / f"tts_{lang}.txt") for lang in ("es", "en")},
        "voices": {lang: str(out / f"voice_{lang}.mp3") for lang in ("es", "en")},
    }


def prepare(args: argparse.Namespace) -> dict[str, Any]:
    state = load_ledger()
    stats = cs.fetch_vg_sniper_stats()
    if getattr(args, "date", None):
        d = dt.date.fromisoformat(args.date)
        if not is_trading_day(d) or d < cs.CHALLENGE_START_DATE:
            raise RuntimeError(f"{d} is not a challenge trading day")
        if published_episode(state, d.isoformat()):
            return {"status": "already_published", "episode": published_episode(state, d.isoformat())}
        if not session_complete(d, stats):
            raise RuntimeError(f"Session {d} is not complete yet")
    else:
        found = find_next_date(stats, state)
        if found is None:
            return {"status": "nothing_to_publish", "remaining_daily_slots": mp.remaining_daily_slots()}
        d = found

    out = Path(args.out_dir or f"/workspace/mercado930-samples/challenge-daily/day{cs.compute_trading_day_number(d):02d}_{d}").resolve()
    if (out / "plan.json").exists() and not getattr(args, "force", False):
        old = read_json(out / "plan.json")
        if old.get("episode_date") != d.isoformat():
            raise RuntimeError(f"{out} belongs to another episode")
        return summarize_plan(out, old)
    if (out / "plan.json").exists() and getattr(args, "force", False):
        # Old voice and render files must not be reused with a rebuilt plan.
        stale = out / ("stale-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S"))
        stale.mkdir()
        for child in list(out.iterdir()):
            if child != stale and not child.name.startswith("stale-"):
                child.rename(stale / child.name)

    sb = cs.build_challenge_scoreboard(stats, episode_date=d)
    if sb.get("balance_source") != "broker":
        raise RuntimeError("Broker scoreboard is required")
    trades = sb.get("day_trades") or []
    times = fetch_trade_times(d.isoformat())
    if len(times) != len(trades):
        raise RuntimeError("Trade timestamps do not match the reported trades")
    spec: dict[str, Any] = {
        "entry_time_et": "09:40", "exit_time_et": "09:48",
        "chart_window_start_et": "09:30", "chart_window_end_et": "10:00",
    }
    sym = "US30"
    if trades:
        first = times[0]
        sym = str(trades[0]["symbol"])
        if first["symbol"] != sym or first["side"] != str(trades[0]["side"]):
            raise RuntimeError("First trade does not match its timestamps")
        spec.update(entry_time_et=first["entry_time_et"], exit_time_et=first["exit_time_et"])
        start, end = _minute(first["entry_time_et"]), _minute(first["exit_time_et"])
        if start < 570 or end > 590:
            spec["chart_window_start_et"] = _clock(max(0, start - 10))
            spec["chart_window_end_et"] = _clock(max(end + 10, start + 20))
    day_n = int(sb["day_number"])
    pips = [
        ROOT / "assets/avatars/reaction_loop_blazer_02_navy.mp4",
        ROOT / "assets/avatars/reaction_loop_blazer_04_black.mp4",
    ]
    pip = pips[day_n % 2]
    if pip.is_file():
        spec["reaction_pip_path"] = str(pip)

    candles = cs.fetch_real_trade_candles(
        sym, d.isoformat(),
        window_start_et=spec["chart_window_start_et"],
        window_end_et=spec["chart_window_end_et"],
    )
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "candles.json", candles)
    meta = build_metadata(sb)
    for lang in ("es", "en"):
        script = make_script(sb, spec, candles, lang)
        check_script(script, lang)
        (out / f"script_{lang}.txt").write_text(script + "\n", encoding="utf-8")
        (out / f"tts_{lang}.txt").write_text(cs.build_challenge_tts_text(script, lang=lang) + "\n", encoding="utf-8")
    (out / "tiktok_caption.txt").write_text(meta["tiktok_caption"] + "\n", encoding="utf-8")
    plan = {
        "episode_date": d.isoformat(), "day_number": day_n,
        "scoreboard": sb, "spec": spec, "metadata": meta,
    }
    write_json(out / "plan.json", plan)
    return summarize_plan(out, plan)


def check_script(script: str, lang: str) -> None:
    cs.assert_no_private_data(script, context=f"challenge_script_{lang}")
    if not script.strip():
        raise ValueError("Empty narration script")
    if cs.me._PROFIT_PROMISE_RE.search(script):
        raise ValueError("Profit promise in narration")
    if lang == "es":
        errors = mp.validate_spanish_copy(script, context="narration_es")
        if errors:
            raise ValueError("; ".join(errors))
        if script.count("Solo educativo.") != 1:
            raise ValueError("Spanish narration needs exactly one 'Solo educativo.'")
    else:
        leaks = cs.me._find_editorial_residual_spanish(script)
        if leaks:
            raise ValueError(f"Spanish leak in English narration: {leaks}")
        if len(re.findall("educational only", script, flags=re.I)) != 1:
            raise ValueError("English narration needs exactly one educational disclaimer")


def refresh_tts(args: argparse.Namespace) -> dict[str, Any]:
    out = Path(args.episode_dir).resolve()
    result = {}
    for lang in ("es", "en"):
        script = (out / f"script_{lang}.txt").read_text(encoding="utf-8").strip()
        check_script(script, lang)
        tts = cs.build_challenge_tts_text(script, lang=lang)
        (out / f"tts_{lang}.txt").write_text(tts + "\n", encoding="utf-8")
        result[lang] = tts
    return result


def render(args: argparse.Namespace) -> dict[str, Any]:
    out = Path(args.episode_dir).resolve()
    plan = read_json(out / "plan.json")
    if published_episode(load_ledger(), plan["episode_date"]) and args.lang != "en":
        raise RuntimeError("This episode is already published")
    stats = cs.fetch_vg_sniper_stats()
    sb = cs.build_challenge_scoreboard(stats, episode_date=dt.date.fromisoformat(plan["episode_date"]))
    cs.assert_challenge_hooks_match(plan["spec"], plan["scoreboard"], sb)
    candles = read_json(out / "candles.json")
    langs = ["es", "en"] if args.lang == "both" else [args.lang]
    manifest_path = out / "daily_render.json"
    manifest = read_json(manifest_path) if manifest_path.exists() else {
        "episode_date": plan["episode_date"], "day_number": plan["day_number"], "renders": {},
    }
    inputs = {}
    for lang in langs:
        voice = Path(getattr(args, f"voice_{lang}", None) or out / f"voice_{lang}.mp3").resolve()
        if not voice.is_file():
            raise RuntimeError(f"Missing Higgsfield Cillian voice: {voice}. No robotic fallback is published.")
        script = (out / f"script_{lang}.txt").read_text(encoding="utf-8").strip()
        check_script(script, lang)
        tts = cs.build_challenge_tts_text(script, lang=lang)
        if (out / f"tts_{lang}.txt").read_text(encoding="utf-8").strip() != tts:
            raise RuntimeError(f"Script {lang} changed; run refresh-tts and generate matching voice audio")
        dur = cs._probe_audio_duration(voice)
        if dur < 38.0 or dur > 54.4:
            raise RuntimeError(f"{lang} voice is {dur:.2f}s; adjust the script to produce a 40-55s video")
        words = cs._transcribe_audio_words_whisper(voice, lang=lang)
        coverage = cs._challenge_transcript_coverage(script, words, lang)
        if coverage < 0.75:
            raise RuntimeError(f"{lang} voice does not match the script (coverage {coverage:.2f})")
        inputs[lang] = (voice, script, words, coverage)

    result = {}
    for lang, (voice, script, words, coverage) in inputs.items():
        spec = dict(plan["spec"])
        spec.update({
            f"narration_{lang}": script,
            f"voice_mp3_{lang}": str(voice),
            f"voice_words_{lang}": words,
        })
        res = cs.render_standalone_challenge_episode(
            spec=spec, scoreboard=sb, work=out / "_work" / lang,
            out_dir=out, frames_dir=out / "frames", lang=lang, candle_data=candles,
        )
        if res.get("voice_provider") != "higgsfield":
            raise RuntimeError("Rendered voice is not Higgsfield")
        video = Path(res["mp4"])
        manifest["renders"][lang] = {
            "mp4": str(video),
            "sha256": sha256(video),
            "script": script,
            "voice_provider": res["voice_provider"],
            "voice_sha256": sha256(voice),
            "coverage": coverage,
            "verification": res["verification"],
        }
        write_json(manifest_path, manifest)
        if not res["verification"].get("passed"):
            raise RuntimeError(f"{lang} render failed verification: {res['verification'].get('issues')}")
        result[lang] = {"mp4": str(video), "duration_s": res["verification"]["duration_s"], "passed": True}
    return result


def verified_video(out: Path, lang: str) -> tuple[dict[str, Any], dict[str, Any]]:
    plan = read_json(out / "plan.json")
    manifest = read_json(out / "daily_render.json")
    if manifest.get("episode_date") != plan["episode_date"]:
        raise RuntimeError("Render and plan dates differ")
    r = (manifest.get("renders") or {}).get(lang)
    if not r or not (r.get("verification") or {}).get("passed"):
        raise RuntimeError(f"No verified {lang} render")
    if r.get("voice_provider") != "higgsfield":
        raise RuntimeError("Only approved Higgsfield narration can be published")
    if sha256(Path(r["mp4"])) != r["sha256"]:
        raise RuntimeError("Video changed after verification")
    current = (out / f"script_{lang}.txt").read_text(encoding="utf-8").strip()
    if current != r["script"]:
        raise RuntimeError(f"{lang} script changed after rendering")
    return plan, r


def record_youtube(state: dict[str, Any], payload: dict[str, Any], youtube_id: str,
                   now: dt.datetime, path: Path) -> dict[str, Any]:
    existing = published_episode(state, payload["episode_date"])
    if existing:
        if existing.get("youtube_video_id") != youtube_id:
            raise RuntimeError("Episode already recorded with a different YouTube video")
        return existing
    local = mp.ast_now(now)
    day = local.date().isoformat()
    duration = round(float(payload["duration_s"]), 2)
    video_id = f"challenge_day{int(payload['day_number']):02d}_{payload['episode_date']}"
    key = mp.make_clip_key(video_id, 0.0, duration)
    entry = {
        "clip_key": key,
        "video_id": video_id,
        "start_s": 0.0,
        "end_s": duration,
        "youtube_video_id": youtube_id,
        "title": payload["title"],
        "publish_at_utc": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "publish_at_ast": local.isoformat(),
        "series_badge": f"RETO DEMO · DÍA {int(payload['day_number'])}",
        "template_id": "standalone_challenge",
        "content_type": "challenge",
        "render_mode": "challenge_episode",
        "episode_date": payload["episode_date"],
        "day_number": int(payload["day_number"]),
        "uploaded_at": now.astimezone(dt.timezone.utc).isoformat(),
    }
    state.setdefault("days", {}).setdefault(day, []).append(dict(entry))
    state.setdefault("used_clip_keys", {})[key] = dict(entry)
    state.setdefault("challenge_episodes", {})[payload["episode_date"]] = dict(entry)
    mp.save_multiclip_state(state, path)
    return entry


def recent_channel_videos(token: str) -> list[dict[str, Any]]:
    import youtube_admin as ya
    data = ya.yt_api_get("channels", {"part": "id,contentDetails", "mine": "true"}, token)
    channel = next((c for c in data.get("items") or [] if c.get("id") == CHANNEL), None)
    if not channel:
        raise RuntimeError("YouTube token does not belong to Mercado 930")
    uploads = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    ids: list[str] = []
    page = ""
    for _ in range(2):
        params = {"part": "contentDetails", "playlistId": uploads, "maxResults": "50"}
        if page:
            params["pageToken"] = page
        resp = ya.yt_api_get("playlistItems", params, token)
        ids.extend(str(i["contentDetails"]["videoId"]) for i in resp.get("items") or [])
        page = resp.get("nextPageToken") or ""
        if not page:
            break
    videos = []
    for i in range(0, len(ids), 50):
        resp = ya.yt_api_get("videos", {"part": "snippet,status", "id": ",".join(ids[i:i + 50])}, token)
        videos.extend(resp.get("items") or [])
    return videos


def episode_marker(payload: dict[str, Any]) -> str:
    return f"· Sesión del {date_label(dt.date.fromisoformat(payload['episode_date']), 'es')}"


def find_remote_duplicate(videos: list[dict[str, Any]], payload: dict[str, Any]) -> dict[str, Any] | None:
    marker = episode_marker(payload)
    for v in videos:
        desc = (v.get("snippet") or {}).get("description") or ""
        if "Reto demo $500 con las reglas de Zuri" in desc and marker in desc:
            return v
    return None


def upload_public(video: Path, payload: dict[str, Any], token: str) -> dict[str, Any]:
    """Existing repo resumable upload flow, with immediate public visibility."""
    meta = {
        "snippet": {
            "title": payload["title"],
            "description": payload["description"],
            "tags": payload.get("tags") or [],
            "categoryId": str(payload.get("category_id") or "27"),
            "defaultLanguage": "es",
            "defaultAudioLanguage": "es",
        },
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    req = urllib.request.Request(
        mp.se.YT_UPLOAD_URL + "?uploadType=resumable&part=snippet,status",
        data=json.dumps(meta).encode("utf-8"), method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(video.stat().st_size),
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        location = resp.headers.get("Location")
    if not location:
        raise RuntimeError("YouTube resumable init returned no Location header")
    put = urllib.request.Request(
        location, data=video.read_bytes(), method="PUT",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
    )
    with urllib.request.urlopen(put, timeout=300) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    if not result.get("id"):
        raise RuntimeError("YouTube upload returned no video id")
    return result


def upload_staged(payload_path: Path, *, dry_run: bool = False,
                  state_path: Path | None = None) -> dict[str, Any]:
    import youtube_admin as ya
    path = Path(state_path or mp.DEFAULT_STATE_PATH)
    payload = read_json(payload_path)
    d = dt.date.fromisoformat(payload["episode_date"])
    validate_es(payload["title"], payload["description"])
    if episode_marker(payload) not in payload["description"]:
        raise RuntimeError("Description is missing the episode session date")
    name = str(payload["mp4_filename"])
    if Path(name).name != name:
        raise RuntimeError("Invalid video filename")
    video = Path(payload_path).parent / name
    if sha256(video) != payload["sha256"]:
        raise RuntimeError("Staged video hash mismatch")
    now = mp.ast_now()
    state = load_ledger(path)
    existing = published_episode(state, d.isoformat())
    today_entries = state["days"].get(now.date().isoformat(), [])
    for prev_date, prev in (state.get("challenge_episodes") or {}).items():
        if prev_date != d.isoformat() and int(prev.get("day_number", 0)) == int(payload["day_number"]):
            raise RuntimeError("Day number already belongs to another published episode")

    if dry_run:
        if not existing and len(today_entries) >= mp.MAX_ES_MULTICLIP_PER_DAY:
            raise RuntimeError("Daily cap reached")
        return {
            "status": "dry_run",
            "episode_date": d.isoformat(),
            "already_published": existing.get("youtube_video_id") if existing else None,
            "daily_count": len(today_entries),
            "title": payload["title"],
        }

    token = ya.refresh_access_token(token_env="YT_REFRESH_TOKEN")
    remote = recent_channel_videos(token)
    recovered = None if existing else find_remote_duplicate(remote, payload)
    if existing:
        youtube_id = str(existing["youtube_video_id"])
        status = "already_published"
    elif recovered:
        youtube_id = str(recovered["id"])
        published = (recovered.get("snippet") or {}).get("publishedAt")
        when = dt.datetime.fromisoformat(published.replace("Z", "+00:00")) if published else now
        record_youtube(state, payload, youtube_id, when, path)
        status = "recovered"
    else:
        if len(today_entries) >= mp.MAX_ES_MULTICLIP_PER_DAY:
            raise RuntimeError(f"Daily cap reached ({mp.MAX_ES_MULTICLIP_PER_DAY} ES uploads per AST day)")
        if mp.normalize_title(payload["title"]) in mp.recent_titles_set(now, state_path=path):
            raise RuntimeError("Title repeated within 14 days")
        if any(e.get("render_mode") == "challenge_episode" for e in today_entries if isinstance(e, dict)):
            raise RuntimeError("A challenge episode was already published today")
        uploaded = upload_public(video, payload, token)
        youtube_id = str(uploaded["id"])
        record_youtube(state, payload, youtube_id, mp.ast_now(), path)
        status = "uploaded"
        print(f"Uploaded challenge {d} -> https://youtube.com/shorts/{youtube_id}", flush=True)

    playlist_path = path.parent / "challenge_playlist_state.json" if state_path else cs.DEFAULT_CHALLENGE_PLAYLIST_STATE_PATH
    playlist = cs.add_video_to_challenge_playlist(token, video_id=youtube_id, state_path=playlist_path)
    state = load_ledger(path)
    state.setdefault("challenge_episodes", {}).setdefault(
        d.isoformat(), dict(published_episode(state, d.isoformat()) or {})
    )
    copies = [state["challenge_episodes"][d.isoformat()]]
    for entries in (state.get("days") or {}).values():
        copies.extend(e for e in entries if isinstance(e, dict))
    copies.extend(e for e in (state.get("used_clip_keys") or {}).values() if isinstance(e, dict))
    for e in copies:
        if e.get("youtube_video_id") == youtube_id:
            e["playlist_id"] = playlist["playlist_id"]
    mp.save_multiclip_state(state, path)

    info = ya.yt_api_get("videos", {"part": "snippet,status", "id": youtube_id}, token).get("items") or []
    if not info:
        raise RuntimeError(f"Could not verify uploaded YouTube video {youtube_id}")
    v = info[0]
    if v["snippet"].get("channelId") != CHANNEL:
        raise RuntimeError("Uploaded video is on an unexpected channel")
    actual_playlist = ya.yt_api_get(
        "playlists", {"part": "snippet,status", "id": playlist["playlist_id"]}, token
    ).get("items") or []
    result = {
        "status": status,
        "episode_date": d.isoformat(),
        "youtube_video_id": youtube_id,
        "url": f"https://youtube.com/shorts/{youtube_id}",
        "privacyStatus": v.get("status", {}).get("privacyStatus"),
        "playlist_id": playlist["playlist_id"],
        "playlist_privacy": (actual_playlist[0].get("status") or {}).get("privacyStatus") if actual_playlist else None,
    }
    print("CHALLENGE_RESULT " + json.dumps(result, ensure_ascii=False), flush=True)
    if result["privacyStatus"] != "public":
        raise RuntimeError(f"YouTube video {youtube_id} is not public: {result['privacyStatus']}")
    return result


def publish(args: argparse.Namespace) -> dict[str, Any]:
    out = Path(args.episode_dir).resolve()
    plan, r = verified_video(out, "es")
    meta = plan["metadata"]
    validate_es(meta["title"], meta["description"])
    if not args.dry_run:
        if not args.verified:
            raise RuntimeError("Watch and verify the final video first, then pass --verified")
        sync_main()
    existing = published_episode(load_ledger(), plan["episode_date"])
    if existing and existing.get("playlist_id"):
        return {"status": "already_published", "episode": existing}

    if not existing:
        stats = cs.fetch_vg_sniper_stats()
        sb = cs.build_challenge_scoreboard(stats, episode_date=dt.date.fromisoformat(plan["episode_date"]))
        cs.assert_challenge_hooks_match(plan["spec"], plan["scoreboard"], sb)

    video = Path(r["mp4"])
    payload = {
        "episode_date": plan["episode_date"],
        "day_number": plan["day_number"],
        "mp4_filename": video.name,
        "sha256": r["sha256"],
        "duration_s": r["verification"]["duration_s"],
        "title": meta["title"],
        "description": meta["description"],
        "tags": meta.get("tags") or [],
        "category_id": meta.get("category_id") or "27",
    }
    if args.local:
        return upload_staged(save_local_payload(out, payload, video), dry_run=args.dry_run)

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "challenge_payload.json"
        write_json(p, payload)
        shutil.copy2(video, Path(td) / video.name)
        # Local validation only; GitHub Actions performs the actual upload.
        preflight = upload_staged(p, dry_run=True)
        if args.dry_run:
            return preflight

    tag = f"challenge-{plan['episode_date']}-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "challenge_payload.json"
        write_json(p, payload)
        run(["gh", "release", "create", tag, str(p), str(video), "--repo", REPO,
             "--prerelease", "--title", f"Challenge staging {tag}",
             "--notes", "Temporary staging for the standalone Mercado 930 demo challenge."])
    run(["gh", "workflow", "run", WORKFLOW, "--repo", REPO, "--ref", "main",
         "-f", f"release_tag={tag}", "-f", "dry_run=false"])
    run_id = None
    for _ in range(30):
        runs = json.loads(run([
            "gh", "run", "list", "--repo", REPO, "--workflow", WORKFLOW, "--limit", "20",
            "--json", "databaseId,displayTitle,status,conclusion,url",
        ]).stdout)
        match = next((x for x in runs if x.get("displayTitle") == f"Challenge {tag}"), None)
        if match:
            run_id = match["databaseId"]
            break
        time.sleep(3)
    if run_id is None:
        raise RuntimeError(f"Workflow dispatched for {tag}, but its run was not found; check GitHub Actions before retrying")
    print(f"Watching https://github.com/{REPO}/actions/runs/{run_id}", file=sys.stderr, flush=True)
    watch = run(["gh", "run", "watch", str(run_id), "--repo", REPO, "--exit-status", "--interval", "10"],
                check=False, capture=True)
    logs = run(["gh", "run", "view", str(run_id), "--repo", REPO, "--log"], check=False).stdout
    result = None
    for line in logs.splitlines():
        if "CHALLENGE_RESULT {" in line:
            try:
                result = json.loads(line.split("CHALLENGE_RESULT ", 1)[1])
            except json.JSONDecodeError:
                pass
    run(["git", "pull", "--ff-only", "origin", "main"])
    if watch.returncode:
        raise RuntimeError(
            f"Publishing workflow failed: https://github.com/{REPO}/actions/runs/{run_id}. Check the ledger before retrying."
        )
    episode = published_episode(load_ledger(), plan["episode_date"])
    if not episode:
        raise RuntimeError("Workflow finished without recording the episode in the ledger")
    return result or {"status": "completed", "run_id": run_id, "episode": episode}


def save_local_payload(out: Path, payload: dict[str, Any], video: Path) -> Path:
    folder = out / "_publish"
    folder.mkdir(exist_ok=True)
    shutil.copy2(video, folder / video.name)
    p = folder / "challenge_payload.json"
    write_json(p, payload)
    return p


def stage_tiktok(args: argparse.Namespace) -> dict[str, Any]:
    out = Path(args.episode_dir).resolve()
    plan, r = verified_video(out, "en")
    caption = (out / "tiktok_caption.txt").read_text(encoding="utf-8").strip()
    validate_en(caption)
    state = load_ledger()
    if plan["episode_date"] in (state.get("challenge_tiktok") or {}):
        return {"status": "already_recorded", "tiktok": state["challenge_tiktok"][plan["episode_date"]]}
    tag = f"challenge-tiktok-{plan['episode_date']}"
    video = Path(r["mp4"])
    exists = run(["gh", "release", "view", tag, "--repo", REPO, "--json", "assets"], check=False)
    if exists.returncode:
        run(["gh", "release", "create", tag, str(video), "--repo", REPO, "--prerelease",
             "--title", f"Demo Challenge Day {plan['day_number']} - English",
             "--notes", "English demo challenge video for TikTok."])
    data = json.loads(run(["gh", "release", "view", tag, "--repo", REPO, "--json", "assets"]).stdout)
    urls = {a["name"]: a["url"] for a in data.get("assets") or []}
    if video.name not in urls:
        raise RuntimeError(f"Release {tag} exists without {video.name}")
    return {
        "url": urls[video.name], "caption": caption,
        "buffer_organization": "6b2ef5e2a5ce6d526cb71252",
        "buffer_channel": "6b30706d01be4a856c141adb",
    }


def add_tiktok_record(state: dict[str, Any], date: str, post_id: str, scheduled_at: str) -> dict[str, Any]:
    d = dt.date.fromisoformat(date).isoformat()
    when = dt.datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise RuntimeError("--scheduled-at must include a timezone")
    records = state.setdefault("challenge_tiktok", {})
    entry = {
        "episode_date": d,
        "buffer_post_id": post_id,
        "scheduled_at_ast": mp.ast_now(when).isoformat(),
    }
    if d in records and records[d].get("buffer_post_id") != post_id:
        raise RuntimeError("TikTok episode already recorded with another Buffer post")
    records[d] = entry
    return entry


def record_tiktok(args: argparse.Namespace) -> dict[str, Any]:
    if args.commit:
        sync_main()
    path = mp.DEFAULT_STATE_PATH
    state = load_ledger(path)
    entry = add_tiktok_record(state, args.date, args.buffer_post_id, args.scheduled_at)
    mp.save_multiclip_state(state, path)
    if args.commit:
        run(["git", "add", "--", "automation/state/multiclip_published.json"])
        changed = subprocess.run(["git", "diff", "--cached", "--quiet", "--",
                                  "automation/state/multiclip_published.json"], cwd=ROOT).returncode
        if changed:
            run(["git", "commit", "-m", f"chore(state): record challenge TikTok post ({args.date})",
                 "--", "automation/state/multiclip_published.json"])
            run(["git", "pull", "--rebase", "origin", "main"])
            run(["git", "push", "origin", "main"])
    return entry


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    n = sub.add_parser("next", help="Find the next unpublished trading day and prepare scripts")
    n.add_argument("--date", help="Optional explicit episode date YYYY-MM-DD")
    n.add_argument("--out-dir")
    n.add_argument("--force", action="store_true", help="Rebuild an existing unpublished plan")
    sub.add_parser("status", help="Show recorded challenge episodes and remaining daily slots")
    t = sub.add_parser("refresh-tts", help="Regenerate spelled-out TTS text after editing scripts")
    t.add_argument("--episode-dir", required=True)
    r = sub.add_parser("render", help="Render using pre-generated Higgsfield Cillian audio")
    r.add_argument("--episode-dir", required=True)
    r.add_argument("--lang", choices=["es", "en", "both"], default="both")
    r.add_argument("--voice-es")
    r.add_argument("--voice-en")
    pub = sub.add_parser("publish", help="Publish verified Spanish video publicly and add it to the playlist")
    pub.add_argument("--episode-dir", required=True)
    pub.add_argument("--verified", action="store_true")
    pub.add_argument("--dry-run", action="store_true")
    pub.add_argument("--local", action="store_true", help=argparse.SUPPRESS)
    st = sub.add_parser("upload-staged", help="GitHub Actions upload step")
    st.add_argument("--payload", required=True)
    st.add_argument("--dry-run", action="store_true")
    tt = sub.add_parser("stage-tiktok", help="Host the verified English video on a GitHub release")
    tt.add_argument("--episode-dir", required=True)
    rt = sub.add_parser("record-tiktok", help="Record the Buffer post for an English episode")
    rt.add_argument("--date", required=True)
    rt.add_argument("--buffer-post-id", required=True)
    rt.add_argument("--scheduled-at", required=True)
    rt.add_argument("--commit", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "next":
        result = prepare(args)
    elif args.command == "status":
        state = load_ledger()
        result = {
            "youtube": state.get("challenge_episodes") or {},
            "tiktok": state.get("challenge_tiktok") or {},
            "remaining_daily_slots": mp.remaining_daily_slots(),
        }
    elif args.command == "refresh-tts":
        result = refresh_tts(args)
    elif args.command == "render":
        result = render(args)
    elif args.command in ("publish", "upload-staged"):
        lock_path = Path(tempfile.gettempdir()) / "mercado930-challenge-publish.lock"
        with lock_path.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.command == "publish":
                result = publish(args)
            else:
                result = upload_staged(Path(args.payload), dry_run=args.dry_run)
                if args.dry_run:
                    print("CHALLENGE_RESULT " + json.dumps(result, ensure_ascii=False), flush=True)
    elif args.command == "stage-tiktok":
        result = stage_tiktok(args)
    elif args.command == "record-tiktok":
        result = record_tiktok(args)
    else:
        raise RuntimeError("Unknown command")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
