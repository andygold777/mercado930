#!/usr/bin/env python3
"""Big-Channel First Comments Growth Engine for Mercado 930.

Monitors a curated list of 12 large Spanish-language trading & markets YouTube
channels via free public YouTube RSS feeds. When a new video is uploaded within
the target window (~30 minutes), generates a genuine, topic-specific, natural
Spanish comment adding one concrete Coach Zuri-style risk/discipline rule and
posts it from the Mercado 930 channel via YouTube Data API v3 commentThreads.insert.

Strict Guardrails:
  - Max 3 comments per AST day total across all channels.
  - Max 1 comment per channel per 7 days.
  - Never comments twice on the same video_id.
  - Never repeats comment text (SHA-256 + normalized text ledger).
  - ZERO links, ZERO self-promotion, ZERO profit promises, ZERO RPG words.
  - Kill switch via COMMUNITY_COMMENTS_ENABLED=false, --kill-switch, or ledger kill_switch=true.

CLI:
  python automation/community_comments.py --dry-run --max-age-minutes 1440
  python automation/community_comments.py --max-age-minutes 35
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    from youtube_admin import refresh_access_token
except ImportError:
    from automation.youtube_admin import refresh_access_token

AST_TZ = dt.timezone(dt.timedelta(hours=-4))
YT_API_BASE = "https://www.googleapis.com/youtube/v3"
DEFAULT_LEDGER_PATH = HERE / "state" / "community_comments_ledger.json"

MAX_COMMENTS_PER_DAY = 3
CHANNEL_COOLDOWN_DAYS = 7
DEFAULT_MAX_AGE_MINUTES = 35

CURATED_CHANNELS: list[dict[str, Any]] = [
    {"handle": "@AdrianSaenz", "name": "Adrián Sáenz", "channel_id": "UCVt4ugq2txl_szlXAO7B3-g", "subscribers": 4_160_000, "focus": "finanzas e inversión"},
    {"handle": "@NegociosTV", "name": "Negocios TV", "channel_id": "UCwd8Byi93KbnsYmCcKLExvQ", "subscribers": 2_890_000, "focus": "mercados y macroeconomía"},
    {"handle": "@JovenInversor", "name": "Joven Inversor", "channel_id": "UCnOWLhk15P-gUV7RdehAI2Q", "subscribers": 1_200_000, "focus": "bolsa y cripto"},
    {"handle": "@ArteDeInvertir", "name": "El Arte de Invertir", "channel_id": "UC-yJ1V3fN75A4dlR6dgRgEg", "subscribers": 1_120_000, "focus": "bolsa e inversión"},
    {"handle": "@MarcNieto", "name": "Marc Nieto", "channel_id": "UCdbmFViC7dUYUsORFvuiiYQ", "subscribers": 628_000, "focus": "finanzas y mercados"},
    {"handle": "@PabloGilTrader", "name": "Pablo Gil Trader", "channel_id": "UCPQ2dheMajZPnIleYZHzblg", "subscribers": 433_000, "focus": "trading y análisis técnico"},
    {"handle": "@TradingLatino", "name": "Jaime Merino | TradingLatino", "channel_id": "UCLjSq1FapG5OgvHsDKinHdA", "subscribers": 354_000, "focus": "trading y acción del precio"},
    {"handle": "@HectorChamizo", "name": "Héctor Chamizo", "channel_id": "UCfPrh2GfUkRFawG9whMacpA", "subscribers": 224_000, "focus": "Wall Street y mercados"},
    {"handle": "@DanielMuvdi", "name": "Daniel Muvdi", "channel_id": "UCQeHviVL1ylLV4nK3Mv4jmA", "subscribers": 216_000, "focus": "mercados, acciones y cripto"},
    {"handle": "@Rankia", "name": "Rankia", "channel_id": "UC71VTsUKOsh6QEGnzaa2KuQ", "subscribers": 194_000, "focus": "bolsa, carteras y trading"},
    {"handle": "@ElPsicologodelTrading", "name": "El Psicólogo del Trading", "channel_id": "UCZ_twtrjQ8xehN9Ju3-zOCw", "subscribers": 178_000, "focus": "psicología del trading y futuros"},
    {"handle": "@HyenukChu", "name": "Hyenuk Chu", "channel_id": "UCGjehcfSqAD4kKMjBqaHWZg", "subscribers": 166_000, "focus": "bolsa de EE. UU. y disciplina"},
]

_LINK_RE = re.compile(
    r"(https?://|www\.|t\.me/|wa\.me/|bit\.ly/|@\w+|"
    r"\b[a-z0-9-]+\.(com|net|org|io|co|xyz|me|gg|tv|app|link)\b)",
    re.IGNORECASE,
)
_SELF_PROMO_RE = re.compile(
    r"\b(suscr[ií]bete|mi\s+canal|nuestro\s+canal|en\s+mi\s+perfil|en\s+el\s+perfil|"
    r"en\s+bio|s[ií]gueme|visita\s+mi|mira\s+mi\s+canal|mercado\s*930|vector\s*games|"
    r"crucial\s*markets|telegram|whatsapp|dm\s+me)\b",
    re.IGNORECASE,
)
_PROMISE_OR_RPG_RE = re.compile(
    r"\b(ganancias\s+garantizadas|dinero\s+f[aá]cil|hazte\s+rico|100%\s*seguro|"
    r"sin\s+riesgo|duplica\s+tu\s+cuenta|guild|quest|raid|gremio)\b",
    re.IGNORECASE,
)

# Topic-specific genuine educational trading rules (multiple natural variations each).
_TOPIC_RULES: list[tuple[str, re.Pattern[str], list[str]]] = [
    (
        "drawdown_crash",
        re.compile(r"\b(ca[ií]da|crisis|desplome|crash|p[aá]nico|peligro|burbuja|70%|correcci[oó]n)\b", re.IGNORECASE),
        [
            "Muy cierto lo que planteas sobre {subject}. En caídas fuertes el error que más cuentas quema es intentar adivinar el piso sin confirmación: reducir el tamaño inicial y esperar el cierre de vela evita comerse el latigazo.",
            "Muy claro este análisis sobre {subject}. Cuando la volatilidad se dispara, la diferencia entre sobrevivir y quemar la cuenta suele estar en definir el riesgo máximo antes de entrar y no promediar a la baja por impulso.",
            "Excelente reflexión sobre {subject}. En escenarios de pánico muchos confunden precio barato con señal válida; esperar estructura y confirmación protege mucho más que intentar ser el primero en entrar.",
        ],
    ),
    (
        "prop_futures",
        re.compile(r"\b(prop\s*firm|fondeo|futuros|cuenta\s+fondeada|evaluaci[oó]n|us30|nas100|spx|e-mini)\b", re.IGNORECASE),
        [
            "Totalmente de acuerdo con tu punto sobre {subject}. En futuros y cuentas de fondeo casi nadie pierde por falta de estrategia, sino por sobreoperar después de un buen movimiento en vez de respetar un límite diario claro y cerrar pantalla.",
            "Muy necesario hablar así de claro sobre {subject}. Una regla simple que cambia el juego en intradía es esperar el cierre completo de la vela antes de ejecutar y nunca mover el riesgo cuando una operación ya está abierta.",
            "Gran aporte sobre {subject}. En sesiones rápidas de índices, empezar con tamaño pequeño y confirmar dirección comparando dos índices correlacionados filtra muchísimas entradas falsas.",
        ],
    ),
    (
        "wall_street_open",
        re.compile(r"\b(wall\s+street|bolsa|sp500|s&p|nasdaq|apertura|mercado|acciones|rally|nvidia|fed|cpi|inflaci[oó]n)\b", re.IGNORECASE),
        [
            "Muy buena lectura sobre {subject}. En sesiones de bolsa con tanto ruido, esperar los primeros minutos a que se defina el rango real y no perseguir la primera vela suele evitar las peores trampas de liquidez.",
            "Interesante enfoque sobre {subject}. En renta variable e índices, tener claro de antemano dónde se invalida la idea pesa mucho más que acertar el titular del día.",
            "Buen análisis sobre {subject}. Cuando Wall Street abre con movimientos bruscos, reducir tamaño y exigir confirmación al cierre de vela te mantiene fuera del FOMO.",
        ],
    ),
    (
        "crypto_macro",
        re.compile(r"\b(bitcoin|btc|cripto|crypto|oro|gold|bonos|d[oó]lar|banco|ahorrar|liquidez)\b", re.IGNORECASE),
        [
            "Muy buen punto sobre {subject}. Con activos de rango tan amplio, ajustar el tamaño de posición a la volatilidad real y no arriesgar de más en la primera entrada hace toda la diferencia a largo plazo.",
            "Clarísimo lo que comentas sobre {subject}. El mercado siempre da otra oportunidad, pero sin gestión de riesgo clara un solo movimiento brusco te saca del juego antes de que se cumpla tu tesis.",
            "Buen recordatorio sobre {subject}. Separar la tesis macro de la ejecución técnica —esperando confirmación en el gráfico— evita entrar justo en el pico de euforia.",
        ],
    ),
    (
        "portfolio_mindset",
        re.compile(r"\b(cartera|portfolio|riesgo|risk|psicolog[ií]a|invertir|disciplina|[eé]xito|jubil|pregunta|h[aá]bito)\b", re.IGNORECASE),
        [
            "Muy acertado lo que compartes sobre {subject}. Al final la consistencia sale de repetir un proceso medible: definir riesgo antes de entrar, no perseguir operaciones que ya se fueron y saber parar cuando toca.",
            "Gran reflexión sobre {subject}. Muchos pasan años buscando el indicador perfecto cuando el mayor salto viene de controlar el tamaño de posición y dejar de operar por aburrimiento o FOMO.",
            "Totalmente de acuerdo con tu enfoque sobre {subject}. Proteger el capital en los días difíciles es lo que permite seguir en el mercado cuando llegan las mejores oportunidades.",
        ],
    ),
]

_FALLBACK_RULES: list[str] = [
    "Buen enfoque sobre {subject}. En cualquier mercado, esperar confirmación real antes de entrar y fijar el riesgo máximo de antemano te ahorra la mayoría de los errores costosos.",
    "Muy útil el análisis de {subject}. Tener una regla clara de cuándo NO operar protege mucho más la cuenta que intentar atrapar todos los movimientos del día.",
    "Excelente punto sobre {subject}. La disciplina en el tamaño de posición y la paciencia para esperar el cierre de vela marcan una diferencia enorme con el tiempo.",
]



_MARKET_RELEVANCE_RE = re.compile(
    r"\b(trading|trader|bolsa|acciones|sp500|s&p|nasdaq|wall\s+street|mercado|mercados|"
    r"bitcoin|btc|cripto|crypto|oro|gold|fed|inflaci[oó]n|cpi|nfp|fomc|pce|cartera|portfolio|"
    r"riesgo|ca[ií]da|crisis|prop\s*firm|fondeo|futuros|invertir|inversi[oó]n|inversiones|"
    r"bonos|liquidez|volatilidad|velas|gr[aá]fico|an[aá]lisis\s+t[eé]cnico|divisas|forex|etf|spx|nas100|us30)\b",
    re.IGNORECASE,
)
_OFFTOPIC_POLITICS_RE = re.compile(
    r"\b(trump|putin|zelenski|ucrania|gaza|israel|ir[aá]n|cuba|la\s+habana|maduro|venezuela|"
    r"ej[eé]rcito|misil|misiles|otan|nato|guerra\s+mundial|elecciones|congreso|senado|pol[ií]tic[oa])\b",
    re.IGNORECASE,
)


def is_trading_or_markets_video(video: dict[str, Any]) -> bool:
    """Return True only when the video is clearly about trading, markets, or investing (never geopolitics/news)."""
    title = str(video.get("title") or "")
    desc = str(video.get("description") or "")[:300]
    if _OFFTOPIC_POLITICS_RE.search(title):
        return False
    return bool(_MARKET_RELEVANCE_RE.search(f"{title} {desc}"))


def ast_now(now: dt.datetime | None = None) -> dt.datetime:
    base = now or dt.datetime.now(dt.timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=dt.timezone.utc)
    return base.astimezone(AST_TZ)


def text_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def load_ledger(path: Path | None = None) -> dict[str, Any]:
    p = Path(path) if path is not None else DEFAULT_LEDGER_PATH
    if not p.exists():
        return {
            "version": 1,
            "kill_switch": False,
            "updated_at": "",
            "days": {},
            "channel_last_commented": {},
            "commented_videos": {},
            "used_text_hashes": [],
        }
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("ledger must be dict")
        data.setdefault("version", 1)
        data.setdefault("kill_switch", False)
        data.setdefault("days", {})
        data.setdefault("channel_last_commented", {})
        data.setdefault("commented_videos", {})
        data.setdefault("used_text_hashes", [])
        return data
    except Exception:
        return {
            "version": 1,
            "kill_switch": False,
            "updated_at": "",
            "days": {},
            "channel_last_commented": {},
            "commented_videos": {},
            "used_text_hashes": [],
        }


def save_ledger(ledger: dict[str, Any], path: Path | None = None) -> Path:
    p = Path(path) if path is not None else DEFAULT_LEDGER_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    ledger["version"] = 1
    ledger["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    p.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def is_kill_switch_active(ledger: dict[str, Any], *, cli_kill_switch: bool = False) -> tuple[bool, str]:
    if cli_kill_switch:
        return True, "cli_kill_switch"
    env_val = str(os.environ.get("COMMUNITY_COMMENTS_ENABLED", "true")).strip().lower()
    if env_val in {"0", "false", "no", "off"}:
        return True, "env_COMMUNITY_COMMENTS_ENABLED_false"
    if bool(ledger.get("kill_switch", False)):
        return True, "ledger_kill_switch_true"
    return False, ""


def clean_topic_phrase(title: str) -> str:
    """Return a natural Spanish noun phrase describing the video's concrete subject (never raw clickbait)."""
    low = str(title or "").lower()
    if "caída" in low or "caida" in low:
        return "las caídas fuertes y la gestión del drawdown"
    if "crisis" in low or "desplome" in low or "crash" in low:
        return "cómo prepararse ante una corrección fuerte"
    if "prop firm" in low or "fondeo" in low:
        return "las cuentas de fondeo y las reglas de futuros"
    if "wall street" in low:
        return "el movimiento actual de Wall Street"
    if "bitcoin" in low or "btc" in low:
        return "la demanda y volatilidad de Bitcoin"
    if "oro" in low or "gold" in low:
        return "el comportamiento del oro y los refugios"
    if "cartera" in low or "portfolio" in low or "risk parity" in low:
        return "el balance de riesgo en cartera"
    if "fed" in low or "inflaci" in low or "cpi" in low:
        return "la volatilidad en días de datos macro"
    if "nvidia" in low or "acciones" in low or "bolsa" in low:
        return "la volatilidad en renta variable"
    if "invertir" in low or "jubil" in low:
        return "la disciplina al invertir a largo plazo"
    return "este escenario de mercado"


def validate_comment_text(text: str) -> list[str]:
    """Return list of compliance issues (empty = valid)."""
    issues: list[str] = []
    t = str(text or "").strip()
    if len(t) < 60:
        issues.append(f"too_short({len(t)})")
    if len(t) > 380:
        issues.append(f"too_long({len(t)})")
    if _LINK_RE.search(t):
        issues.append("contains_link_or_handle")
    if _SELF_PROMO_RE.search(t):
        issues.append("contains_self_promotion")
    if _PROMISE_OR_RPG_RE.search(t):
        issues.append("contains_profit_promise_or_rpg")
    return issues


def generate_value_comment(
    video: dict[str, Any],
    *,
    used_hashes: set[str] | None = None,
) -> tuple[str, str]:
    """Generate a specific, non-repeating Spanish value comment for a video.

    Returns (comment_text, matched_topic_key).
    """
    used = used_hashes or set()
    title = str(video.get("title") or "").strip()
    desc = str(video.get("description") or "").strip()
    combined = f"{title} {desc[:400]}"
    topic_phrase = clean_topic_phrase(title)

    matched_key = "general"
    candidates = list(_FALLBACK_RULES)
    for key, pattern, templates in _TOPIC_RULES:
        if pattern.search(combined):
            matched_key = key
            candidates = list(templates) + list(_FALLBACK_RULES)
            break

    # Rotate among topic-specific templates first; only use fallback if all specific ones were used
    specific = [t for t in candidates if t not in _FALLBACK_RULES]
    ordered_pools = [specific, list(_FALLBACK_RULES)] if specific else [list(_FALLBACK_RULES)]
    seed = int(hashlib.sha256(str(video.get("video_id") or title).encode("utf-8")).hexdigest()[:8], 16)
    ordered: list[str] = []
    for pool in ordered_pools:
        pn = len(pool)
        for i in range(pn):
            ordered.append(pool[(seed + i) % pn])
    for tmpl in ordered:
        comment = tmpl.format(subject=topic_phrase)
        comment = re.sub(r"\s+", " ", comment).strip()
        h = text_hash(comment)
        if h not in used and not validate_comment_text(comment):
            return comment, matched_key

    raise RuntimeError(f"Could not generate unique compliant comment for video {video.get('video_id')}")


def parse_youtube_rss(xml_text: str, channel: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse a YouTube channel Atom RSS feed into recent video dicts."""
    if not xml_text or "<feed" not in xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    ns = {
        "a": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    videos: list[dict[str, Any]] = []
    for entry in root.findall("a:entry", ns):
        vid = (entry.findtext("yt:videoId", "", ns) or "").strip()
        title = (entry.findtext("a:title", "", ns) or "").strip()
        pub = (entry.findtext("a:published", "", ns) or "").strip()
        desc_el = entry.find("media:group/media:description", ns)
        desc = (desc_el.text or "").strip() if desc_el is not None else ""
        if not vid or not title or not pub:
            continue
        videos.append(
            {
                "video_id": vid,
                "title": title,
                "description": desc,
                "published_at": pub,
                "url": f"https://www.youtube.com/watch?v={vid}",
                "channel_id": channel["channel_id"],
                "channel_name": channel["name"],
                "channel_handle": channel["handle"],
                "subscribers": channel.get("subscribers"),
            }
        )
    return videos


def fetch_channel_rss_videos(channel: dict[str, Any], *, timeout_s: float = 10.0) -> list[dict[str, Any]]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel['channel_id']}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            xml_text = resp.read().decode("utf-8", errors="replace")
        return parse_youtube_rss(xml_text, channel)
    except Exception:
        return []


def select_eligible_videos(
    videos: list[dict[str, Any]],
    ledger: dict[str, Any],
    *,
    now: dt.datetime | None = None,
    max_age_minutes: int = DEFAULT_MAX_AGE_MINUTES,
    max_per_day: int = MAX_COMMENTS_PER_DAY,
    channel_cooldown_days: int = CHANNEL_COOLDOWN_DAYS,
) -> list[dict[str, Any]]:
    """Filter candidate videos by upload recency, daily cap, 7-day channel cooldown, and video dedupe."""
    now_ast = ast_now(now)
    now_utc = now_ast.astimezone(dt.timezone.utc)
    today_ast = now_ast.date().isoformat()

    posted_today = len(ledger.get("days", {}).get(today_ast, []))
    remaining = max(0, int(max_per_day) - posted_today)
    if remaining == 0:
        return []

    commented_videos = ledger.get("commented_videos") or {}
    ch_last = ledger.get("channel_last_commented") or {}

    eligible: list[dict[str, Any]] = []
    seen_channels: set[str] = set()
    # Sort newest first so we hit the freshest uploads first
    def _pub_ts(v: dict[str, Any]) -> dt.datetime:
        raw = str(v.get("published_at") or "").replace("Z", "+00:00")
        try:
            return dt.datetime.fromisoformat(raw).astimezone(dt.timezone.utc)
        except ValueError:
            return dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)

    for v in sorted(videos, key=_pub_ts, reverse=True):
        vid = str(v.get("video_id") or "")
        cid = str(v.get("channel_id") or "")
        if not vid or not cid:
            continue
        if vid in commented_videos:
            continue
        if cid in seen_channels:
            continue
        if not is_trading_or_markets_video(v):
            continue

        pub_dt = _pub_ts(v)
        age_min = (now_utc - pub_dt).total_seconds() / 60.0
        if age_min < -5.0 or age_min > float(max_age_minutes):
            continue

        last_ch_raw = ch_last.get(cid)
        if last_ch_raw:
            try:
                last_ch_dt = dt.datetime.fromisoformat(str(last_ch_raw).replace("Z", "+00:00")).astimezone(dt.timezone.utc)
                if (now_utc - last_ch_dt).total_seconds() < channel_cooldown_days * 86400:
                    continue
            except ValueError:
                pass

        seen_channels.add(cid)
        eligible.append({**v, "age_minutes": round(age_min, 1)})
        if len(eligible) >= remaining:
            break

    return eligible


def post_top_level_comment(
    access_token: str,
    video_id: str,
    comment_text: str,
    *,
    timeout_s: float = 20.0,
) -> dict[str, Any]:
    """Post a top-level comment on a YouTube video via commentThreads.insert."""
    url = f"{YT_API_BASE}/commentThreads?part=snippet"
    payload = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {
                    "textOriginal": comment_text,
                }
            },
        }
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return {"ok": True, "status": resp.status, "response": json.loads(resp.read().decode("utf-8"))}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        return {"ok": False, "status": exc.code, "error": body[:600]}
    except Exception as exc:
        return {"ok": False, "status": 0, "error": str(exc)[:400]}


def run_cycle(
    *,
    dry_run: bool = True,
    max_age_minutes: int = DEFAULT_MAX_AGE_MINUTES,
    max_per_day: int = MAX_COMMENTS_PER_DAY,
    ledger_path: Path | None = None,
    cli_kill_switch: bool = False,
    channels: list[dict[str, Any]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    ledger = load_ledger(ledger_path)
    killed, kill_reason = is_kill_switch_active(ledger, cli_kill_switch=cli_kill_switch)
    if killed:
        return {"status": "kill_switch_active", "reason": kill_reason, "actions": []}

    target_channels = channels or CURATED_CHANNELS
    all_videos: list[dict[str, Any]] = []
    for ch in target_channels:
        all_videos.extend(fetch_channel_rss_videos(ch))

    eligible = select_eligible_videos(
        all_videos,
        ledger,
        now=now,
        max_age_minutes=max_age_minutes,
        max_per_day=max_per_day,
    )

    used_hashes = set(ledger.get("used_text_hashes") or [])
    now_ast = ast_now(now)
    today_ast = now_ast.date().isoformat()
    now_utc_iso = now_ast.astimezone(dt.timezone.utc).isoformat()

    access_token = ""
    if not dry_run and eligible:
        client_id = os.environ.get("YT_CLIENT_ID", "").strip()
        client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
        refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()
        if not (client_id and client_secret and refresh_token):
            return {
                "status": "missing_youtube_credentials",
                "error": "YT_CLIENT_ID, YT_CLIENT_SECRET, and YT_REFRESH_TOKEN are required for live posting",
                "eligible_count": len(eligible),
                "actions": [],
            }
        access_token = refresh_access_token(client_id, client_secret, refresh_token)

    actions: list[dict[str, Any]] = []
    for v in eligible:
        comment_text, topic_key = generate_value_comment(v, used_hashes=used_hashes)
        h = text_hash(comment_text)
        action: dict[str, Any] = {
            "channel_name": v["channel_name"],
            "channel_handle": v["channel_handle"],
            "channel_id": v["channel_id"],
            "video_id": v["video_id"],
            "video_title": v["title"],
            "video_url": v["url"],
            "published_at": v["published_at"],
            "age_minutes": v["age_minutes"],
            "topic_key": topic_key,
            "comment_text": comment_text,
            "dry_run": dry_run,
        }
        if dry_run:
            action["posted"] = False
            used_hashes.add(h)
        else:
            res = post_top_level_comment(access_token, v["video_id"], comment_text)
            action["posted"] = bool(res.get("ok"))
            action["api_status"] = res.get("status")
            if res.get("ok"):
                comment_id = (res.get("response") or {}).get("id", "")
                action["comment_id"] = comment_id
                used_hashes.add(h)
                ledger.setdefault("days", {}).setdefault(today_ast, []).append(
                    {
                        "video_id": v["video_id"],
                        "channel_id": v["channel_id"],
                        "comment_id": comment_id,
                        "text_hash": h,
                        "posted_at": now_utc_iso,
                    }
                )
                ledger.setdefault("channel_last_commented", {})[v["channel_id"]] = now_utc_iso
                ledger.setdefault("commented_videos", {})[v["video_id"]] = {
                    "channel_id": v["channel_id"],
                    "posted_at": now_utc_iso,
                    "comment_id": comment_id,
                }
                ledger["used_text_hashes"] = sorted(used_hashes)
            else:
                action["api_error"] = res.get("error", "")
        actions.append(action)

    if not dry_run and any(a.get("posted") for a in actions):
        save_ledger(ledger, ledger_path)

    return {
        "status": "ok",
        "dry_run": dry_run,
        "channels_checked": len(target_channels),
        "rss_videos_found": len(all_videos),
        "eligible_count": len(eligible),
        "actions": actions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mercado 930 Big-Channel First Comments Engine")
    parser.add_argument("--dry-run", action="store_true", help="Generate comments without posting to YouTube")
    parser.add_argument("--max-age-minutes", type=int, default=DEFAULT_MAX_AGE_MINUTES, help="Max video age in minutes (default: 35)")
    parser.add_argument("--max-per-day", type=int, default=MAX_COMMENTS_PER_DAY, help="Max comments per AST day (default: 3)")
    parser.add_argument("--ledger", default="", help="Optional custom ledger path")
    parser.add_argument("--kill-switch", action="store_true", help="Immediately abort without posting")
    parser.add_argument("--report-out", default="", help="Optional path to write JSON report")
    args = parser.parse_args(argv)

    result = run_cycle(
        dry_run=bool(args.dry_run),
        max_age_minutes=args.max_age_minutes,
        max_per_day=args.max_per_day,
        ledger_path=Path(args.ledger) if args.ledger else None,
        cli_kill_switch=bool(args.kill_switch),
    )
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    print(rendered)
    if args.report_out:
        out_p = Path(args.report_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
