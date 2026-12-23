#!/usr/bin/env python3
"""Strict zero-fabrication announcement extractor for Coach Zuri class transcripts.

Finds ONE real announcement that Coach Zuri explicitly makes in the class, in two
categories:

1. tool_update - an explicit update / new version / new feature / release of his
   ATM or VG tools (e.g. "let me give you guys the new update on VG",
   "Can you explain the new VG, please?"). Display pill: NOVEDAD EN CLASE: VG.
2. macro_news - an explicit macro/market news event (CPI / inflation, PPI, PCE,
   FOMC / Fed / Powell, NFP / payrolls / jobs report, GDP, earnings, red folder news).
   Display pill: NOTICIA EN CLASE: CPI.

Zero fabrication rules:
- A keyword alone is never enough. Generic chatter ("bad news", "big news",
  "give you guys an update", "Black Friday deal", a song lyric saying "FOMC")
  is rejected. Tool updates need an update word tied to the tool name (ATM / VG)
  in the same short caption window.
- Macro events need the event name plus news context (news, report, announcement,
  data, today/yesterday/tomorrow, release...) ; bare lyric mentions are rejected.
- Returns None when nothing explicit is found, so the Short shows nothing.

When several announcements exist, exactly one is returned (highest priority:
explicit tool update first, then named macro events, then red-folder news), so
the Short stays clean and short.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import win_rate_extractor as wre

WINDOW_LINES = 3
WINDOW_MAX_GAP_S = 14.0

_UPDATE_RE = re.compile(
    r"\b(updates?|updated|updating|new\s+version|version|new\s+features?|features?|"
    r"coming\s+out|just\s+dropped|dropped|new\s+indicators?|release[sd]?|releasing|"
    r"upgrade[sd]?|fixes)\b",
    re.IGNORECASE,
)
_TOOL_TOK = r"(atm|a\.t\.m\.?|vg|v\.g\.?|bg)"
# Update phrases that explicitly tie the update to a tool ("new VG", "update on VG",
# "VG update", "updated ATM", "new update on uh VG", "one more update to do for VG").
_TOOL_UPDATE_TIED_RE = re.compile(
    r"(?:\b(?:new|updated|upgraded|latest)\s+(?:uh\s+|the\s+|um\s+)?" + _TOOL_TOK + r"\b)"
    r"|(?:\b(?:updates?|updated|updating|new\s+version|new\s+features?|upgrade[sd]?|fixes)\b"
    r"(?:\s+\w+){0,4}?\s+(?:on|for|to|of|in)\s+(?:the\s+)?(?:uh\s+)?" + _TOOL_TOK + r"\b)"
    r"|(?:\b" + _TOOL_TOK + r"\s+(?:uh\s+)?(?:updates?|updated|upgrade[sd]?|new\s+version|new\s+features?)\b)",
    re.IGNORECASE,
)

MACRO_EVENTS: list[tuple[str, re.Pattern[str], str, str]] = [
    ("CPI", re.compile(r"\b(cpi|consumer\s+price\s+index|inflation\s+(?:report|data|numbers?))\b", re.I), "CPI", "inflación C P I"),
    ("PPI", re.compile(r"\b(ppi|producer\s+price\s+index)\b", re.I), "PPI", "P P I"),
    ("PCE", re.compile(r"\bpce\b", re.I), "PCE", "P C E"),
    ("FOMC", re.compile(r"\b(fomc|fed|federal\s+reserve|powell|jerome\s+powell|interest\s+rates?\s+(?:decision|announcement|hike|cut)|rate\s+(?:decision|hike|cut))\b", re.I), "FED", "la Fed"),
    ("NFP", re.compile(r"\b(nfp|non[\s-]?farm(?:\s+payrolls?)?|payrolls|jobs\s+report|unemployment\s+(?:report|numbers?|claims)|jobless\s+claims)\b", re.I), "NFP", "empleo NFP"),
    ("GDP", re.compile(r"\b(gdp|gross\s+domestic\s+product)\b", re.I), "GDP", "PIB"),
    ("EARNINGS", re.compile(r"\bearnings(?:\s+(?:season|reports?))?\b", re.I), "EARNINGS", "resultados corporativos"),
    ("RED_FOLDER", re.compile(r"\bred\s+folders?(?:\s+folders?)?\b", re.I), "NOTICIAS ROJAS", "noticias rojas"),
]
_NEWS_CONTEXT_RE = re.compile(
    r"\b(news|report|reports|announcement|announced|data|numbers|release[sd]?|"
    r"today|yesterday|tomorrow|this\s+morning|tonight|this\s+week|coming\s+out|"
    r"calendar|wait|waiting|watch\s+out)\b",
    re.I,
)
_FED_FALSE_RE = re.compile(r"\bfed\s+(up|the|him|her|them|me|you|us)\b", re.I)
_RED_FOLDER_CONTEXT_RE = re.compile(r"\b(news|trade|trading|treat|day|days|avoid|wait|yesterday|today|tomorrow)\b", re.I)


def _norm_tool(tok: str) -> str:
    t = tok.lower().replace(".", "")
    return "ATM" if t == "atm" else "VG"  # auto-captions sometimes write VG as "BG"


def _windows(lines: list[dict[str, Any]]) -> list[tuple[str, float | None]]:
    out = []
    for i in range(len(lines)):
        parts = []
        start = lines[i].get("start")
        for j in range(i, min(len(lines), i + WINDOW_LINES)):
            sj = lines[j].get("start")
            if start is not None and sj is not None and float(sj) - float(start) > WINDOW_MAX_GAP_S:
                break
            parts.append(str(lines[j].get("text") or ""))
        out.append((re.sub(r"\s+", " ", " ".join(parts)).strip(), start))
    return out


def _load_lines(transcript: Any, source_video_id: str | None) -> tuple[list[dict[str, Any]], str | None]:
    if isinstance(transcript, list):
        return ([{"start": c.get("start"), "text": wre._clean(str(c.get("text", "")))} for c in transcript],
                source_video_id)
    p = Path(str(transcript))
    is_path = False
    try:
        is_path = len(str(transcript)) < 1024 and p.exists()
    except OSError:
        is_path = False
    if is_path:
        return wre.load_transcript_lines(p), source_video_id or wre.video_id_from_path(p)
    return wre.parse_transcript(str(transcript)), source_video_id


def find_announcements(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for text, start in _windows(lines):
        if not text:
            continue
        m = _TOOL_UPDATE_TIED_RE.search(text)
        if m and _UPDATE_RE.search(text + " new"):
            tool = _norm_tool(next(g for g in m.groups() if g))
            found.append({
                "category": "tool_update",
                "event_code": tool + "_UPDATE",
                "tool": tool,
                "display_pill": "NOVEDAD EN CLASE: " + tool,
                "spoken_es": "Con novedad de " + ("A T M" if tool == "ATM" else "V G") + " anunciada en clase,",
                "raw_quote": text,
                "timestamp_sec": None if start is None else round(float(start), 3),
                "priority": 3,
            })
        for code, pat, pill, spoken in MACRO_EVENTS:
            mm = pat.search(text)
            if not mm:
                continue
            if code == "FOMC" and _FED_FALSE_RE.search(text) and not re.search(r"\b(fomc|powell|federal)\b", text, re.I):
                continue
            if code == "RED_FOLDER":
                if not _RED_FOLDER_CONTEXT_RE.search(text):
                    continue
            elif not _NEWS_CONTEXT_RE.search(text):
                continue  # bare mention (e.g. song lyric "FOMC.") is not a news discussion
            if code in ("CPI", "PPI", "PCE", "NFP"):
                spoken_es = "Con noticia de " + spoken + " en el radar,"
            elif code == "FOMC":
                spoken_es = "El coach habló de la noticia de la Fed,"
            else:
                spoken_es = "El coach mencionó " + spoken + " en la clase,"
            found.append({
                "category": "macro_news",
                "event_code": code,
                "display_pill": "NOTICIA EN CLASE: " + pill,
                "spoken_es": spoken_es,
                "raw_quote": text,
                "timestamp_sec": None if start is None else round(float(start), 3),
                "priority": 1 if code == "RED_FOLDER" else 2,
            })
    best: dict[tuple[str, str], dict[str, Any]] = {}
    for f in found:
        key = (f["category"], f["event_code"])
        cur = best.get(key)
        if cur is None or (f["timestamp_sec"] or 0) < (cur["timestamp_sec"] or 0):
            best[key] = f
    return sorted(best.values(), key=lambda f: (-f["priority"], f["timestamp_sec"] or 0.0))


def extract_class_announcement(
    transcript: Any,
    *,
    source_video_id: str | None = None,
) -> dict[str, Any] | None:
    """Return the single highest-priority explicit announcement, or None."""
    lines, vid = _load_lines(transcript, source_video_id)
    items = find_announcements(lines)
    if not items:
        return None
    top = dict(items[0])
    top["timestamp_hms"] = wre.fmt_hms(top.get("timestamp_sec"))
    top["source_video_id"] = vid
    top["candidates"] = [
        {k: x.get(k) for k in ("category", "event_code", "timestamp_sec", "raw_quote")} for x in items
    ]
    return top


def validate_announcement_copy(item: dict[str, Any]) -> tuple[bool, list[str]]:
    problems: list[str] = []
    spoken = str(item.get("spoken_es") or "")
    pill = str(item.get("display_pill") or "")
    quote = str(item.get("raw_quote") or "")
    if item.get("category") == "tool_update":
        tool = str(item.get("tool") or "")
        if tool not in ("ATM", "VG") or tool not in pill or not pill.startswith("NOVEDAD EN CLASE"):
            problems.append("tool_mismatch")
        if not _TOOL_UPDATE_TIED_RE.search(quote):
            problems.append("quote_missing_tool_update")
    elif item.get("category") == "macro_news":
        if not pill.startswith("NOTICIA EN CLASE"):
            problems.append("pill_format")
    else:
        problems.append("unknown_category")
    if not spoken or not quote:
        problems.append("missing_copy")
    if re.search(r"\b(garantiz|seguro|vas a ganar)\b", spoken, re.I):
        problems.append("hype")
    return (not problems, problems)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract an explicit Coach Zuri announcement (tool update or macro news).")
    ap.add_argument("transcript")
    ap.add_argument("--video-id", default=None)
    a = ap.parse_args(argv)
    print(json.dumps(extract_class_announcement(a.transcript, source_video_id=a.video_id), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
