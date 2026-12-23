#!/usr/bin/env python3
"""Strict zero-fabrication win-rate extractor for Coach Zuri class transcripts.

Returns a structured, fully attributed result ONLY when the class transcript
explicitly states a performance record (e.g. "my record ... 92.7%", "92.7% accurate
over the last four years", "the exact win rate"). Risk percentages (1%, 3% max),
account gains, TP-hit percentages, game progress, "100% out" and vague figures are
rejected. When nothing explicit is found the extractor returns ``None`` so the
Short renders as ``RECAP 9:30 NY`` without any number.

Every displayed / spoken line is an attribution ("En la clase, Coach Zuri reportó...")
and is checked against the finance-honesty rules (no guarantees, no hype).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

RECAP_BADGE = "RECAP 9:30 NY"
COACH_NAME = "Coach Zuri"

# ---------------------------------------------------------------------------
# Transcript parsing (YouTube VTT with word timings, SRT, plain text, JSON cues)
# ---------------------------------------------------------------------------
_TS = r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
_CUE_RE = re.compile(rf"^\s*{_TS}\s*-->\s*{_TS}")
_WORD_TS_RE = re.compile(rf"<({_TS[1:-1]})>")
_TAG_RE = re.compile(r"<[^>]+>")


def _ts_to_sec(h: str | None, m: str, s: str, ms: str) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def fmt_hms(sec: float | None) -> str | None:
    if sec is None:
        return None
    sec = max(0, int(sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _clean(text: str) -> str:
    text = _TAG_RE.sub(" ", text)
    text = (text.replace("&nbsp;", " ").replace("&gt;", ">").replace("&lt;", "<")
            .replace("&amp;", "&").replace("[music]", " ").replace("[Music]", " "))
    return re.sub(r"\s+", " ", text).strip()


def parse_transcript(raw: str) -> list[dict[str, Any]]:
    """Return de-duplicated caption lines: [{"start": float|None, "text": str}].

    Handles YouTube rolling auto-captions (each line appears twice) and inline
    word timings; plain text falls back to sentence-sized lines without times.
    """
    raw = str(raw or "")
    stripped = raw.lstrip()
    if stripped.startswith("[") or stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict):
                data = data.get("cues") or data.get("segments") or []
            out = []
            for c in data:
                t = _clean(str(c.get("text", "")))
                if t:
                    out.append({"start": float(c.get("start", 0.0)), "text": t})
            return out
        except (json.JSONDecodeError, AttributeError, TypeError, ValueError):
            pass

    lines = raw.splitlines()
    has_cues = any(_CUE_RE.match(ln) for ln in lines)
    out: list[dict[str, Any]] = []
    prev_txt = ""
    if not has_cues:
        for ln in lines:
            t = _clean(ln)
            if t:
                out.append({"start": None, "text": t})
        return out

    i = 0
    while i < len(lines):
        m = _CUE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        cue_start = _ts_to_sec(*m.groups()[:4])
        i += 1
        body: list[str] = []
        while i < len(lines) and lines[i].strip() and not _CUE_RE.match(lines[i]):
            body.append(lines[i])
            i += 1
        for ln in body:
            txt = _clean(ln)
            if not txt or txt == prev_txt:
                continue  # rolling repeat of the previous emitted line
            prev_txt = txt
            # Timestamp of a spoken percentage = its inline word timing when present.
            word_times: list[tuple[int, float]] = []
            plain = ""
            pos = 0
            cur_t = cue_start
            for wm in _WORD_TS_RE.finditer(ln):
                plain_piece = _clean(ln[pos:wm.start()])
                plain = (plain + " " + plain_piece).strip()
                cur_t = _ts_to_sec(*wm.groups())
                word_times.append((len(plain), cur_t))
                pos = wm.end()
            pct_t = cue_start
            pm = _PCT_RE.search(txt)
            if pm and word_times:
                before = [t for off, t in word_times if off <= pm.start() + 1]
                pct_t = before[-1] if before else cue_start
            out.append({"start": round(cue_start, 3), "text": txt, "pct_time": round(pct_t, 3)})
    out.sort(key=lambda c: (c["start"] if c["start"] is not None else 0.0))
    return out


def load_transcript_lines(path: Path | str) -> list[dict[str, Any]]:
    return parse_transcript(Path(path).read_text(encoding="utf-8", errors="replace"))


def video_id_from_path(path: Path | str) -> str | None:
    name = Path(path).name
    m = re.match(r"^([A-Za-z0-9_-]{11})(?:[._]|$)", name)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Candidate detection
# ---------------------------------------------------------------------------
_PCT_RE = re.compile(
    r"(?<!\d)(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:%|percent\b|per\s+cent\b|por\s+ciento\b)",
    re.IGNORECASE,
)
# Performance framing that must appear close to the number.
_PERF_RE = re.compile(
    r"\b(win[\s-]?rate|win\s+percentage|winning\s+percentage|accura(?:te|cy)|record|r[eé]cord|"
    r"efectividad|tasa\s+de\s+(?:acierto|éxito|exito)|porcentaje\s+de\s+(?:acierto|ganancia)s?)\b",
    re.IGNORECASE,
)
_WINRATE_WORD_RE = re.compile(r"\b(win[\s-]?rate|win\s+percentage|winning\s+percentage|efectividad)\b", re.IGNORECASE)
# "92% chance" / probability framing is a forward-looking claim -> never use it.
_CHANCE_RE = re.compile(r"^\s*(chance|probab|probabilidad|odds|opportunit)", re.IGNORECASE)
# What follows a risk / account / position percentage.
_RISK_AFTER_RE = re.compile(
    r"^\s*(max\b|maximo|máximo|risk|increase|growth|loss|a\s+day|per\s+trade|of\s+(?:a|your|the)\b|out\b|done\b|"
    r"free\b|combined|increase|increase\b)",
    re.IGNORECASE,
)
_RISK_BEFORE_RE = re.compile(
    r"(risk\w*|arriesg\w*|lose|lost|losing|perd\w*|up|down|make|making|made|grow\w*|growth|hit|hitting|"
    r"aimed\s+for|same|account|cuenta|gain\w*|profit|max|drop(?:s|ped)?\s+to|odds|tp\s?\d|tp\d)\s*$|"
    r"\b100\s*$",
    re.IGNORECASE,
)
_TP_CONTEXT_RE = re.compile(r"\b(tp\s?\d|take\s+profit|hit\s+percentages?|percentages?\s+of\s+tp)\b", re.IGNORECASE)
_TOOL_CONTEXT_RE = re.compile(
    r"\b(tools?|indicators?|ratings?|rated|arrows?|flechas?|herramientas?|colou?rs?|trading\s*view)\b", re.IGNORECASE,
)
_SELF_ATTRIB_RE = re.compile(
    r"\b(my|our|i'?m|i\s+am|we'?re|we\s+are|we'?ve|i'?ve|one\s+of\s+us|mi|mis|nuestro|nuestra|yo|soy|somos|tengo|tenemos)\b",
    re.IGNORECASE,
)
_GAME_CONTEXT_RE = re.compile(r"\b(of\s+the\s+game|del\s+juego|gta|lambo|health|level)\b|\bgame\s+(done|finished|complete)", re.IGNORECASE)
_HORIZON_RE = re.compile(
    r"\b(?:(?:over|for|in|during|en)\s+)?(?:the\s+|los\s+|las\s+)?(?:last|past|últimos|ultimos|últimas|ultimas)\s+"
    r"((?:\d+(?:[.,]\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|half|a|and|\s)+?)\s+(years?|months?|weeks?|años?|meses|semanas?)\b"
    r"|\b(?:(?:over|for|in)\s+)?(?:the\s+)?(?:last|past)\s+(three|two|four|five)(?:\s+uh)*\s+and\s+a\s+half\s+(years?|months?)\b",
    re.IGNORECASE,
)

_EN_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _horizon_es(window: str) -> str | None:
    """Translate an explicitly stated look-back horizon (e.g. 'past 4 years') to Spanish."""
    half = re.search(r"\b(?:last|past)(?:\s+uh)*\s+(three|two|four|five)(?:\s+uh)*\s+and(?:\s+a)?\s+half\s+(years?|months?)\b", window, re.I)
    if half:
        n = _EN_NUM[half.group(1).lower()]
        unit = "años" if half.group(2).lower().startswith("year") else "meses"
        return f"{n} años y medio" if unit == "años" else f"{n} meses y medio"
    m = _HORIZON_RE.search(window)
    if not m or not m.group(1):
        return None
    num_txt = m.group(1).strip().lower()
    unit = m.group(2).lower()
    if num_txt in _EN_NUM:
        num = str(_EN_NUM[num_txt])
    elif re.fullmatch(r"\d+(?:[.,]\d+)?", num_txt):
        num = num_txt.replace(".", ",")
    else:
        return None
    if unit.startswith(("year", "año")):
        u = "año" if num == "1" else "años"
    elif unit.startswith(("month", "mes")):
        u = "mes" if num == "1" else "meses"
    else:
        u = "semana" if num == "1" else "semanas"
    return f"{num} {u}"


def _norm_pct(num: str) -> str:
    return num.replace(",", ".")


def _pct_es(num: str) -> str:
    return num.replace(".", ",")


@dataclass
class WinRateMention:
    raw_quote: str
    timestamp_sec: float | None
    timestamp_hms: str | None
    value_pct: str
    metric: str
    horizon_es: str | None
    display_badge: str
    scoreboard_pill: str
    spoken_attribution: str
    source_video_id: str | None
    confidence: float
    context: str = ""
    candidates: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _metric_label(window_before: str, window_after: str) -> str:
    blob = f"{window_before} {window_after}"
    if _WINRATE_WORD_RE.search(blob):
        return "win_rate"
    if re.search(r"\baccura(?:te|cy)\b", blob, re.I):
        return "accuracy"
    if re.search(r"\br[eé]cord\b", blob, re.I):
        return "record"
    return "win_rate"


def build_spoken_attribution(value_pct: str, metric: str, horizon_es: str | None) -> str:
    v = _pct_es(value_pct)  # "92,7" - Edge es-MX reads the decimal comma naturally
    noun, art = {
        "win_rate": ("efectividad", "una"),
        "accuracy": ("precisión", "una"),
        "record": ("récord", "un"),
    }.get(metric, ("efectividad", "una"))
    tail = ""  # horizon stays in the structured result; omitted from speech to protect pacing
    return f"En la clase, {COACH_NAME} reportó {art} {noun} de {v} por ciento{tail}."


def build_scoreboard_pill(value_pct: str) -> str:
    return f"CLASE {COACH_NAME.upper()}: {_pct_es(value_pct)}%"


def find_win_rate_mentions(
    lines: list[dict[str, Any]],
    *,
    source_video_id: str | None = None,
    context_lines: int = 4,
) -> list[WinRateMention]:
    """Return every explicit, attributable performance statement (may be empty)."""
    found: list[WinRateMention] = []
    n = len(lines)
    for i, ln in enumerate(lines):
        text = ln["text"]
        for m in _PCT_RE.finditer(text):
            value = _norm_pct(m.group(1))
            try:
                val_f = float(value)
            except ValueError:
                continue
            if not (50.0 <= val_f < 100.0):
                continue  # 100% is never a reported win rate here; <50% is not a record claim
            before_same = text[: m.start()]
            after_same = text[m.end():]
            prev = [lines[j]["text"] for j in range(max(0, i - context_lines), i)]
            nxt = [lines[j]["text"] for j in range(i + 1, min(n, i + context_lines + 1))]
            before_ctx = " ".join(prev[-3:] + [before_same])
            after_ctx = " ".join([after_same] + nxt[:3])
            local = " ".join(prev[-2:] + [text] + nxt[:2])

            if _CHANCE_RE.search(after_same) or (not after_same.strip() and nxt and _CHANCE_RE.search(nxt[0])):
                continue
            if _RISK_AFTER_RE.search(after_same):
                continue
            if _RISK_BEFORE_RE.search(before_same.rstrip()) and not _PERF_RE.search(before_same):
                continue
            if _TP_CONTEXT_RE.search(local) or _GAME_CONTEXT_RE.search(local):
                continue
            if _TOOL_CONTEXT_RE.search(local):
                continue  # indicator/tool/arrow accuracy ratings are not a track record
            if not _SELF_ATTRIB_RE.search(local) and not _WINRATE_WORD_RE.search(local):
                continue  # must be stated about his own / the team's results

            perf_before = list(_PERF_RE.finditer(before_ctx))
            perf_after = _PERF_RE.search(after_ctx[:90])
            if not perf_before and not perf_after:
                continue
            # "record" alone is weak unless it is first-person / possessive nearby.
            perf_words = [p.group(0).lower() for p in perf_before] + ([perf_after.group(0).lower()] if perf_after else [])
            if all(w in ("record", "récord") for w in perf_words):
                if not re.search(r"\b(my|our|mi|nuestro)\s+r[eé]cord\b|\br[eé]cord\s+(right\s+now|is|es)\b", local, re.I):
                    continue

            metric = _metric_label(before_ctx[-160:], after_ctx[:90])
            horizon = _horizon_es(" ".join([before_same, after_ctx[:120]])) or _horizon_es(local)
            quote_parts = prev[-3:] + [text] + nxt[:2]
            raw_quote = " ".join(p for p in quote_parts if p).strip()
            conf = 0.6 + 0.15 * bool(perf_before) + 0.1 * bool(horizon) + 0.1 * ("." in value)
            ts = ln.get("pct_time", ln["start"])
            found.append(WinRateMention(
                raw_quote=raw_quote,
                timestamp_sec=ts,
                timestamp_hms=fmt_hms(ts),
                value_pct=value,
                metric=metric,
                horizon_es=horizon,
                display_badge=RECAP_BADGE,
                scoreboard_pill=build_scoreboard_pill(value),
                spoken_attribution=build_spoken_attribution(value, metric, horizon),
                source_video_id=source_video_id,
                confidence=round(min(conf, 0.99), 2),
                context=local,
            ))
    return found


def extract_win_rate(
    transcript: Path | str | list[dict[str, Any]],
    *,
    source_video_id: str | None = None,
) -> dict[str, Any] | None:
    """Strict extractor. Returns a dict for an explicit statement, else ``None``.

    ``transcript`` may be a path to .vtt/.srt/.txt/.json, raw transcript text, or
    a list of cue dicts ({"start", "text"}).
    """
    if isinstance(transcript, list):
        lines = [{"start": c.get("start"), "text": _clean(str(c.get("text", "")))} for c in transcript]
        vid = source_video_id
    else:
        p = Path(str(transcript))
        is_path = False
        try:
            is_path = len(str(transcript)) < 1024 and p.exists()
        except OSError:
            is_path = False
        if is_path:
            lines = load_transcript_lines(p)
            vid = source_video_id or video_id_from_path(p)
        else:
            lines = parse_transcript(str(transcript))
            vid = source_video_id
    mentions = find_win_rate_mentions(lines, source_video_id=vid)
    if not mentions:
        return None
    # Prefer the most precise explicit figure (e.g. 92.7 over a later rounded 92),
    # then the earliest statement.
    def key(mn: WinRateMention) -> tuple:
        decimals = len(mn.value_pct.split(".")[1]) if "." in mn.value_pct else 0
        return (-decimals, -mn.confidence, mn.timestamp_sec if mn.timestamp_sec is not None else 0.0)
    best = sorted(mentions, key=key)[0]
    best.candidates = [
        {"timestamp_hms": x.timestamp_hms, "value_pct": x.value_pct, "metric": x.metric, "raw_quote": x.raw_quote}
        for x in mentions
    ]
    return best.to_dict()


def validate_attribution_copy(text: str) -> tuple[bool, list[str]]:
    """Attribution must be transparent: names the class + coach, no guarantees/hype."""
    low = str(text or "").lower()
    problems: list[str] = []
    if "en la clase" not in low or "reportó" not in low:
        problems.append("missing_attribution")
    for bad in ("garantiz", "vas a ganar", "seguro", "en bio", "guild", "quest", "raid", "gremio"):
        if bad in low:
            problems.append(f"forbidden:{bad}")
    try:
        import v9_highlights as v9  # local import keeps module standalone-friendly
        ok, viol = v9.validate_honest_finance_copy(text, "es")
        if not ok:
            problems.extend(viol)
    except Exception:
        pass
    return (not problems, problems)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract an explicitly stated Coach Zuri win rate (zero fabrication).")
    ap.add_argument("transcript", help="Path to .vtt/.srt/.txt/.json transcript")
    ap.add_argument("--video-id", default=None)
    ap.add_argument("--all", action="store_true", help="Print every candidate mention")
    a = ap.parse_args(argv)
    res = extract_win_rate(a.transcript, source_video_id=a.video_id)
    if res and not a.all:
        res = {k: v for k, v in res.items() if k != "candidates"} | {"candidate_count": len(res["candidates"])}
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
