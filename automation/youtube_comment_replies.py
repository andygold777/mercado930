#!/usr/bin/env python3
"""Deterministic, compliant YouTube comment auto-reply engine.

Lists new top-level comments across the channel's videos via
commentThreads.list(allThreadsRelatedToChannelId=...), skips the channel's
own comments, already-replied threads, spam/links/phone numbers, and abuse,
and posts short, warm, educational replies in the comment's language via
comments.insert.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

try:
    from youtube_admin import (
        CHANNEL_EN_ID,
        CHANNEL_ES_ID,
        probe_token_channels,
        refresh_access_token,
        yt_api_get,
    )
except ImportError:
    from automation.youtube_admin import (
        CHANNEL_EN_ID,
        CHANNEL_ES_ID,
        probe_token_channels,
        refresh_access_token,
        yt_api_get,
    )

YT_API_BASE = "https://www.googleapis.com/youtube/v3"
DEFAULT_STATE_PATH = Path("automation/state/youtube_comment_replies_state.json")
DEFAULT_MAX_REPLIES = 20

# --- Spam, link, and abuse filters ---
URL_OR_LINK_RE = re.compile(
    r"(https?://|www\.|t\.me/|wa\.me/|bit\.ly/|tinyurl\.com/|"
    r"\b[a-z0-9-]+\.(com|net|org|io|co|xyz|info|biz|me|gg|tv|app|link)\b)",
    re.IGNORECASE,
)
PHONE_RE = re.compile(r"(\+\d[\d\s\-().]{7,}\d|\b\d{9,}\b)")
SPAM_PHRASES_RE = re.compile(
    r"\b(whatsapp|dm me|text me|message me on|inbox me|contact me|"
    r"guaranteed profit|100%\s*win|make \$\d+|earn \$\d+|crypto recovery|"
    r"forex signal|vip signal|account management|binary option|send me a dm|"
    r"escríbeme al|escribeme al|gana dinero fácil|gana dinero facil|señales vip|senales vip|"
    r"inversión garantizada|inversion garantizada|duplica tu dinero)\b",
    re.IGNORECASE,
)
ABUSE_RE = re.compile(
    r"\b(scam|scammer|fraud|estafa|estafador|fake|mentiroso|basura|"
    r"fuck|fucking|shit|bitch|asshole|idiot|stupid|moron|"
    r"mierda|puta|puto|pendejo|cabrón|cabron|idiota|estúpido|estupido|imbécil|imbecil|"
    r"kill yourself|die)\b",
    re.IGNORECASE,
)

# --- Forbidden output checks (brand & compliance guard) ---
FORBIDDEN_WORDS_RE = re.compile(
    r"\b(guild|quest|raid|gremio|guaranteed|garantizado|garantizada|100%\s*win|"
    r"get rich|hazte rico|en\s+(la\s+)?bio)\b",
    re.IGNORECASE,
)

# --- Language detection heuristics ---
ES_MARKERS_RE = re.compile(
    r"[¿¡áéíóúñ]|"
    r"\b(hola|gracias|excelente|bueno|buena|cómo|como|dónde|donde|cuál|cual|qué|que|"
    r"para|pero|porque|quiero|puedo|empezar|empiezo|calculadora|riesgo|cuenta|"
    r"claro|saludos|amigo|hermano|hermana|buen|buenos|días|dias|tardes|noches|"
    r"entrada|vela|velas|gráfica|grafica|mercado|perfil|enlace|grupo|canal|en vivo|"
    r"indicador|indicadores|alertas|lote|lotes|tamaño|tamano|aprender|ayuda)\b",
    re.IGNORECASE,
)
EN_MARKERS_RE = re.compile(
    r"\b(hello|thanks|thank you|awesome|great|nice|how|where|what|which|why|"
    r"start|begin|calculator|risk|account|broker|indicator|indicators|alerts|"
    r"candle|candles|chart|charts|entry|entries|setup|lot size|sizing|profile|link|"
    r"channel|group|live|stream|watching|helpful|love this|good stuff|appreciate|"
    r"can you|do you|where is|how do|please|bro|man|dude)\b",
    re.IGNORECASE,
)

# --- Topic classification keywords ---
TOPIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "calculator",
        re.compile(
            r"\b(calcula|calculadora|calculator|lot\s*size|lote|lotes|lotaje|"
            r"tamaño|tamano|sizing|position\s*size|1%|riesgo|risk\s*calc|stop\s*loss|sl)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "broker",
        re.compile(
            r"\b(broker|bróker|crucial|crucial\s*markets|plataforma|platform|"
            r"spread|spreads|cuenta\s*demo|demo\s*account|fondeo|prop\s*firm|donde\s*operas|which\s*broker)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "vector_games",
        re.compile(
            r"\b(vector\s*games|vg|whop|indicador|indicadores|indicator|indicators|"
            r"alerta|alertas|alert|alerts|tradingview|herramienta|herramientas|tool|tools|coach\s*zuri|zuri)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "telegram",
        re.compile(
            r"\b(telegram|grupo|comunidad|community|resumen|recap|canal\s*de\s*telegram)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "how_to_start",
        re.compile(
            r"\b(empezar|empiezo|comenzar|comienzo|principiante|nuevo|nueva|desde\s*cero|"
            r"cómo\s*inicio|como\s*inicio|how\s*to\s*start|how\s*do\s*i\s*start|beginner|new\s*here|"
            r"get\s*started|where\s*do\s*i\s*start|link|enlace|enlaces|perfil)\b",
            re.IGNORECASE,
        ),
    ),
]

QUESTION_RE = re.compile(
    r"(\?|¿|\b(cómo|como|dónde|donde|cuál|cual|qué|que|por\s*qué|por\s*que|cuándo|cuando|"
    r"puedo|se\s*puede|tienen|tienes|hay|how|what|where|why|which|when|can\s+i|can\s+you|"
    r"do\s+you|is\s+there|does\s+it)\b)",
    re.IGNORECASE,
)

# --- Varied deterministic reply templates ---
TEMPLATES_ES: dict[str, list[str]] = {
    "calculator": [
        "¡Gracias por comentar! La calculadora gratis de riesgo al 1% está en el perfil para practicar tu tamaño antes de abrir la orden. Solo educativo.",
        "Buena pregunta. Tienes la calculadora gratis del 1% en el perfil para medir tu riesgo por operación con calma. Solo educativo.",
        "¡Saludos! Puedes usar la calculadora de riesgo al 1% gratis desde el enlace en el perfil para calcular tus lotes antes de entrar. Solo educativo.",
        "Totalmente clave medir el riesgo primero. La calculadora del 1% está disponible gratis en el perfil. Solo educativo.",
    ],
    "broker": [
        "¡Gracias por preguntar! El enlace de Crucial Markets y los recursos que usamos en las clases están en el perfil; siempre conviene empezar en cuenta demo. Solo educativo.",
        "Buena consulta. En el perfil encuentras el acceso a Crucial Markets junto con la calculadora del 1% para practicar en demo primero. Solo educativo.",
        "¡Saludos! Todo el acceso a Crucial Markets está en el perfil. Te sugiero probar primero en demo y respetar tu regla de riesgo. Solo educativo.",
        "En el perfil tienes el enlace directo de Crucial Markets y la calculadora de riesgo al 1% para practicar sin apuro. Solo educativo.",
    ],
    "vector_games": [
        "¡Gracias por pasar! Los enlaces de Vector Games y los recursos de las clases del Coach Zuri están en el perfil para que los revises con calma. Solo educativo.",
        "Buena pregunta. En el perfil tienes el acceso a Vector Games y también la calculadora gratis del 1% para practicar la lectura. Solo educativo.",
        "¡Saludos! Todo lo de Vector Games y los recursos que usamos en la apertura de las 9:30 NY están en el perfil. Solo educativo.",
        "Qué bueno que te llamó la atención. Puedes ver los detalles de Vector Games directamente desde el enlace en el perfil. Solo educativo.",
    ],
    "telegram": [
        "¡Gracias por comentar! El enlace al canal de Telegram @mercado930 está en el perfil, ahí compartimos el resumen diario y avisos de clase. Solo educativo.",
        "¡Bienvenido! En el perfil encuentras el acceso directo a Telegram @mercado930 para seguir los resúmenes diarios de las 9:30 NY. Solo educativo.",
        "¡Saludos! Puedes unirte a Telegram @mercado930 desde el enlace en el perfil para recibir el resumen de cada sesión. Solo educativo.",
        "En el perfil está el acceso al canal de Telegram @mercado930 junto con la calculadora gratis del 1%. Solo educativo.",
    ],
    "how_to_start": [
        "¡Qué bueno que quieras empezar con orden! En el perfil tienes la calculadora gratis del 1%, Telegram y los recursos paso a paso para practicar en demo primero. Solo educativo.",
        "¡Bienvenido! Lo mejor al comenzar es practicar en demo y cuidar el 1% por operación. Tienes todos los recursos organizados en el perfil. Solo educativo.",
        "¡Gracias por escribir! En el perfil encuentras la calculadora del 1%, el canal de Telegram y las herramientas para ir aprendiendo paso a paso. Solo educativo.",
        "Buen punto de partida: primero gestión de riesgo en demo y luego constancia. Tienes los enlaces y la calculadora gratis en el perfil. Solo educativo.",
    ],
    "unclassified_question": [
        "¡Gracias por tu pregunta! Tomo nota para cubrirlo en un próximo video. Mientras tanto, tienes la calculadora del 1% y los recursos en el perfil. Solo educativo.",
        "Buena pregunta, gracias por comentar. La guardo para revisarla a fondo; si buscas las herramientas o Telegram, todo está en el perfil. Solo educativo.",
        "¡Gracias por escribir! Anoto tu duda para próximos resúmenes de las 9:30 NY. Los enlaces y la calculadora gratis están en el perfil. Solo educativo.",
        "¡Saludos y gracias por preguntar! Lo dejo anotado para revisarlo; mientras tanto puedes ver los recursos y el canal de Telegram en el perfil. Solo educativo.",
    ],
    "general": [
        "¡Gracias por ver y comentar! La paciencia y esperar confirmación en las 9:30 NY siempre marcan la diferencia. Solo educativo.",
        "¡Un saludo y gracias por el apoyo! Seguimos enfocándonos en lectura clara y gestión de riesgo cada mañana. Solo educativo.",
        "¡Gracias por pasar por el canal! Nos vemos en el próximo resumen de la apertura de las 9:30 NY. Solo educativo.",
        "¡Apreciamos mucho el comentario! Disciplina primero, confirmación después. Solo educativo.",
    ],
}

TEMPLATES_EN: dict[str, list[str]] = {
    "calculator": [
        "Thanks for commenting! The free 1% risk calculator is in the profile so you can check lot sizing before entering. Educational only.",
        "Great question. You can grab the free 1% risk calculator via the link in profile to size each setup calmly. Educational only.",
        "Appreciate you asking! The free 1% risk calculator is linked in the profile to help you plan risk before the candle closes. Educational only.",
        "Sizing first always helps. The free 1% calculator is right in the profile. Educational only.",
    ],
    "broker": [
        "Thanks for asking! The Crucial Markets link and our daily tools are in the profile—always smart to start on a demo account first. Educational only.",
        "Good question. You can find Crucial Markets along with the free 1% risk calculator via the link in profile. Educational only.",
        "Appreciate the comment! Crucial Markets is linked in the profile—practice on demo first and keep risk tight. Educational only.",
        "You can check out Crucial Markets and the free 1% calculator from the link in profile. Educational only.",
    ],
    "vector_games": [
        "Thanks for stopping by! The Vector Games links and Coach Zuri session resources are in the profile whenever you want to take a closer look. Educational only.",
        "Great question. You can check out Vector Games plus the free 1% risk calculator via the link in profile. Educational only.",
        "Appreciate you watching! Everything for Vector Games and our 9:30 NY open workflow is linked in the profile. Educational only.",
        "Glad it caught your eye—Vector Games details are right in the profile. Educational only.",
    ],
    "telegram": [
        "Thanks for commenting! The Telegram @mercado930 link is in the profile where we post daily recaps and live updates. Educational only.",
        "Welcome! You can join Telegram @mercado930 from the link in profile for daily 9:30 NY recaps. Educational only.",
        "Appreciate you asking—Telegram @mercado930 and the free 1% calculator are both linked in the profile. Educational only.",
        "The direct link to Telegram @mercado930 is in the profile alongside the free risk calculator. Educational only.",
    ],
    "how_to_start": [
        "Glad you're starting with structure! The free 1% calculator, Telegram, and step-by-step tools are in the profile—start on demo first. Educational only.",
        "Welcome in! Best first step is practicing on demo and keeping risk at 1%. All resources are organized in the profile. Educational only.",
        "Thanks for reaching out! You'll find the free 1% risk calculator and setup tools via the link in profile. Educational only.",
        "Great place to start: risk management on demo first, then consistency. All links are in the profile. Educational only.",
    ],
    "unclassified_question": [
        "Thanks for the question! I'll note it for an upcoming breakdown. In the meantime, the free 1% calculator and resources are in the profile. Educational only.",
        "Good question—thanks for commenting! I'm logging it to review, and you can find our tools and links in the profile. Educational only.",
        "Appreciate you asking! I'll keep that in mind for a future 9:30 NY recap. Tools and the free calculator are in the profile. Educational only.",
        "Thanks for writing! Noted for review—our daily resources and free 1% calculator are linked in the profile. Educational only.",
    ],
    "general": [
        "Thanks for watching and commenting! Patience and waiting for confirmation at the 9:30 NY open go a long way. Educational only.",
        "Appreciate the comment! Staying focused on clean chart structure and risk management every morning. Educational only.",
        "Thanks for stopping by! See you in the next 9:30 NY open breakdown. Educational only.",
        "Appreciate the support! Risk control first, confirmation second. Educational only.",
    ],
}


def detect_comment_language(text: str, default_lang: str = "es") -> str:
    """Reply in the comment's language; default to the channel's language when ambiguous."""
    raw = (text or "").strip()
    if not raw:
        return default_lang
    es_hits = len(ES_MARKERS_RE.findall(raw))
    en_hits = len(EN_MARKERS_RE.findall(raw))
    if es_hits == 0 and en_hits == 0:
        return default_lang
    if default_lang == "es":
        if en_hits >= 2 and en_hits > es_hits:
            return "en"
        if en_hits == 1 and es_hits == 0 and re.search(r"\b(how|what|where|thanks|thank you|great|awesome|broker|calculator)\b", raw, re.I):
            return "en"
        return "es"
    if es_hits >= 2 and es_hits > en_hits:
        return "es"
    if es_hits == 1 and en_hits == 0 and re.search(r"[¿¡áéíóúñ]|\b(hola|gracias|calculadora|empezar|dónde|cómo)\b", raw, re.I):
        return "es"
    return "en"


def skip_reason_for_comment(text: str) -> str | None:
    """Return a skip reason string if comment is spam, contains links/phones, or is abusive."""
    raw = (text or "").strip()
    if not raw:
        return "SKIP_EMPTY"
    if URL_OR_LINK_RE.search(raw):
        return "SKIP_LINK"
    if PHONE_RE.search(raw):
        return "SKIP_PHONE_SPAM"
    if SPAM_PHRASES_RE.search(raw):
        return "SKIP_SPAM"
    if ABUSE_RE.search(raw):
        return "SKIP_ABUSE"
    return None


def classify_comment_topic(text: str) -> tuple[str, bool]:
    """Return (topic, needs_review)."""
    raw = (text or "").strip()
    for topic, pattern in TOPIC_PATTERNS:
        if pattern.search(raw):
            return topic, False
    if QUESTION_RE.search(raw):
        return "unclassified_question", True
    return "general", False


def validate_reply_text(reply: str, lang: str) -> None:
    if not reply or len(reply) > 320:
        raise ValueError(f"Reply length out of bounds: {len(reply)}")
    if FORBIDDEN_WORDS_RE.search(reply):
        raise ValueError(f"Reply contains forbidden term: {reply!r}")
    if lang == "es":
        if "en bio" in reply.lower() or "en la bio" in reply.lower():
            raise ValueError(f"Spanish reply must say 'en el perfil': {reply!r}")
        if "Solo educativo." not in reply:
            raise ValueError(f"Spanish reply missing 'Solo educativo.': {reply!r}")
    else:
        if "Solo educativo." in reply or "en el perfil" in reply.lower():
            raise ValueError(f"English reply contains Spanish leak: {reply!r}")
        if "Educational only." not in reply:
            raise ValueError(f"English reply missing 'Educational only.': {reply!r}")


def build_reply(thread_id: str, comment_text: str, *, default_lang: str = "es") -> dict[str, Any]:
    lang = detect_comment_language(comment_text, default_lang=default_lang)
    topic, needs_review = classify_comment_topic(comment_text)
    bank = TEMPLATES_EN if lang == "en" else TEMPLATES_ES
    variants = bank[topic]
    digest = hashlib.sha256(f"{thread_id}|{topic}|{lang}".encode("utf-8")).digest()
    idx = int.from_bytes(digest[:4], "big") % len(variants)
    reply_text = variants[idx]
    validate_reply_text(reply_text, lang)
    return {
        "lang": lang,
        "topic": topic,
        "needs_review": needs_review,
        "reply_text": reply_text,
    }


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"replied_thread_ids": [], "unclassified_questions": [], "runs": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"replied_thread_ids": [], "unclassified_questions": [], "runs": []}
        data.setdefault("replied_thread_ids", [])
        data.setdefault("unclassified_questions", [])
        data.setdefault("runs", [])
        return data
    except Exception:
        return {"replied_thread_ids": [], "unclassified_questions": [], "runs": []}


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state["replied_thread_ids"] = list(dict.fromkeys(state.get("replied_thread_ids") or []))[-5000:]
    state["unclassified_questions"] = (state.get("unclassified_questions") or [])[-200:]
    state["runs"] = (state.get("runs") or [])[-50:]
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def list_channel_comment_threads(
    token: str,
    channel_id: str,
    *,
    max_results: int = 50,
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    data = yt_api_get(
        "commentThreads",
        {
            "part": "snippet,replies",
            "allThreadsRelatedToChannelId": channel_id,
            "order": "time",
            "maxResults": str(min(max(1, max_results), 100)),
            "textFormat": "plainText",
        },
        token,
        opener=opener,
    )
    return list(data.get("items") or [])


def insert_comment_reply(
    token: str,
    parent_id: str,
    text: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    url = f"{YT_API_BASE}/comments?part=snippet"
    payload = json.dumps({"snippet": {"parentId": parent_id, "textOriginal": text}}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "Accept": "application/json",
        },
    )
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def channel_already_replied(thread_item: dict[str, Any], channel_id: str) -> bool:
    replies = ((thread_item.get("replies") or {}).get("comments") or [])
    for rep in replies:
        author_id = str((((rep.get("snippet") or {}).get("authorChannelId") or {}).get("value") or ""))
        if author_id == channel_id:
            return True
    return False


def process_channel_threads(
    threads: list[dict[str, Any]],
    *,
    channel_id: str,
    default_lang: str,
    state: dict[str, Any],
    max_replies: int = DEFAULT_MAX_REPLIES,
    dry_run: bool = True,
    token: str = "",
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    replied_set = set(state.get("replied_thread_ids") or [])
    actions: list[dict[str, Any]] = []
    sent_count = 0
    planned_count = 0

    for item in threads:
        thread_id = str(item.get("id") or "").strip()
        top = ((item.get("snippet") or {}).get("topLevelComment") or {})
        top_snip = top.get("snippet") or {}
        video_id = str((item.get("snippet") or {}).get("videoId") or top_snip.get("videoId") or "")
        author_id = str((top_snip.get("authorChannelId") or {}).get("value") or "")
        author_name = str(top_snip.get("authorDisplayName") or "")
        text = str(top_snip.get("textOriginal") or top_snip.get("textDisplay") or "").strip()

        if not thread_id:
            continue
        if author_id == channel_id:
            actions.append({"thread_id": thread_id, "video_id": video_id, "status": "SKIP_OWN", "author": author_name})
            continue
        if thread_id in replied_set or channel_already_replied(item, channel_id):
            replied_set.add(thread_id)
            actions.append({"thread_id": thread_id, "video_id": video_id, "status": "SKIP_ALREADY_REPLIED", "author": author_name})
            continue
        skip = skip_reason_for_comment(text)
        if skip:
            actions.append({"thread_id": thread_id, "video_id": video_id, "status": skip, "author": author_name, "comment": text[:140]})
            continue
        if (planned_count if dry_run else sent_count) >= max_replies:
            actions.append({"thread_id": thread_id, "video_id": video_id, "status": "SKIP_CAP", "author": author_name})
            continue

        plan = build_reply(thread_id, text, default_lang=default_lang)
        entry = {
            "thread_id": thread_id,
            "video_id": video_id,
            "author": author_name,
            "comment": text[:200],
            "lang": plan["lang"],
            "topic": plan["topic"],
            "needs_review": plan["needs_review"],
            "reply_text": plan["reply_text"],
        }

        if dry_run:
            entry["status"] = "PLAN_REPLY"
            planned_count += 1
            actions.append(entry)
            continue

        try:
            resp = insert_comment_reply(token, thread_id, plan["reply_text"], opener=opener)
            entry["status"] = "REPLIED"
            entry["reply_id"] = str(resp.get("id") or "")
            sent_count += 1
            replied_set.add(thread_id)
            if plan["needs_review"]:
                state.setdefault("unclassified_questions", []).append(
                    {
                        "at": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "channel_id": channel_id,
                        "video_id": video_id,
                        "thread_id": thread_id,
                        "author": author_name,
                        "comment": text[:240],
                        "reply_text": plan["reply_text"],
                    }
                )
        except Exception as exc:
            entry["status"] = "ERROR"
            entry["error"] = str(exc)
        actions.append(entry)

    state["replied_thread_ids"] = sorted(replied_set)
    return {
        "channel_id": channel_id,
        "default_lang": default_lang,
        "dry_run": dry_run,
        "evaluated": len(actions),
        "planned": planned_count,
        "replied": sent_count,
        "actions": actions,
    }


SAMPLE_COMMENTS = [
    ("sample_es_calc", "es", "¿Dónde está la calculadora del 1% para calcular los lotes en SPX?"),
    ("sample_es_broker", "es", "Hola, qué broker usan para operar SPX y NAS100?"),
    ("sample_es_tg", "es", "Tienen grupo de Telegram para el resumen diario?"),
    ("sample_es_start", "es", "Soy principiante, cómo puedo empezar desde cero?"),
    ("sample_es_general", "es", "Excelente explicación de la apertura de las 9:30, gracias!"),
    ("sample_es_unclassified", "es", "¿A qué hora suele terminar la clase en vivo del viernes?"),
    ("sample_en_on_es", "es", "Great breakdown! Where can I get the 1% risk calculator?"),
    ("sample_es_spam", "es", "Contact me on WhatsApp +18095551234 for 100% win forex signals https://scam.example.com"),
    ("sample_en_vg", "en", "What Vector Games indicator is Coach Zuri using on TradingView?"),
]


def run_sample_preview() -> list[dict[str, Any]]:
    rows = []
    for tid, chan_lang, text in SAMPLE_COMMENTS:
        skip = skip_reason_for_comment(text)
        if skip:
            rows.append({"id": tid, "channel_lang": chan_lang, "comment": text, "status": skip})
        else:
            plan = build_reply(tid, text, default_lang=chan_lang)
            rows.append({"id": tid, "channel_lang": chan_lang, "comment": text, "status": "PLAN_REPLY", **plan})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YouTube comment auto-reply runner")
    parser.add_argument("--dry-run", action="store_true", help="List and plan replies without posting")
    parser.add_argument("--print-samples", action="store_true", help="Also print deterministic sample replies")
    parser.add_argument("--max-replies", type=int, default=DEFAULT_MAX_REPLIES)
    parser.add_argument("--state-path", default=str(DEFAULT_STATE_PATH))
    parser.add_argument("--report-path", default="output/youtube_comment_replies_report.json")
    args = parser.parse_args(argv)

    state_path = Path(args.state_path)
    state = load_state(state_path)

    targets: list[tuple[str, str, str]] = []
    primary_token = refresh_access_token(token_env="YT_REFRESH_TOKEN")
    primary_probe = probe_token_channels(primary_token)
    if primary_probe["has_es_channel"]:
        targets.append((CHANNEL_ES_ID, "es", primary_token))
    if primary_probe["has_en_channel"]:
        targets.append((CHANNEL_EN_ID, "en", primary_token))
    elif os.environ.get("YT_EN_REFRESH_TOKEN", "").strip():
        en_token = refresh_access_token(token_env="YT_EN_REFRESH_TOKEN")
        en_probe = probe_token_channels(en_token)
        if en_probe["has_en_channel"]:
            targets.append((CHANNEL_EN_ID, "en", en_token))
        else:
            print(f"WARNING: YT_EN_REFRESH_TOKEN does not have access to {CHANNEL_EN_ID}", file=sys.stderr)
    else:
        print(f"INFO: EN channel {CHANNEL_EN_ID} skipped (YT_REFRESH_TOKEN does not own it and YT_EN_REFRESH_TOKEN is not set)")

    remaining_cap = max(0, int(args.max_replies))
    channel_reports: list[dict[str, Any]] = []
    for chan_id, default_lang, tok in targets:
        threads = list_channel_comment_threads(tok, chan_id, max_results=50)
        rep = process_channel_threads(
            threads,
            channel_id=chan_id,
            default_lang=default_lang,
            state=state,
            max_replies=remaining_cap,
            dry_run=bool(args.dry_run),
            token=tok,
        )
        used = rep["planned"] if args.dry_run else rep["replied"]
        remaining_cap = max(0, remaining_cap - used)
        channel_reports.append(rep)
        print(
            f"[channel={chan_id} lang={default_lang} dry_run={args.dry_run}] "
            f"evaluated={rep['evaluated']} planned={rep['planned']} replied={rep['replied']}"
        )
        for act in rep["actions"]:
            print("  " + json.dumps(act, ensure_ascii=False))

    samples = run_sample_preview() if args.print_samples else []
    if samples:
        print("=== SAMPLE AUTO-REPLY PREVIEW ===")
        for row in samples:
            print("  " + json.dumps(row, ensure_ascii=False))

    report = {
        "at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "dry_run": bool(args.dry_run),
        "channels": channel_reports,
        "samples": samples,
    }
    report_path = Path(args.report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if not args.dry_run:
        state.setdefault("runs", []).append(
            {
                "at": report["at"],
                "replied": sum(r["replied"] for r in channel_reports),
                "evaluated": sum(r["evaluated"] for r in channel_reports),
            }
        )
        save_state(state_path, state)

    has_error = any(
        act.get("status") == "ERROR" for rep in channel_reports for act in rep.get("actions") or []
    )
    return 1 if has_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
