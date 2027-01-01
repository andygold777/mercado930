#!/usr/bin/env python3
"""Spanish Training Library ("Método Coach Zuri en español") for Mercado 930.

Manages:
  1. Lesson database (automation/state/training_library.json)
  2. Auto-classification into Coach Zuri curriculum modules & gap reporting
  3. Idempotent YouTube playlist sync (ONLY playlists & playlistItems create/update/insert;
     NEVER deletes playlists/videos and NEVER touches video privacy)
  4. Static site generator for /curso/ (site/curso/index.html) + sitemap.xml registration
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
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LIBRARY_PATH = REPO_ROOT / "automation" / "state" / "training_library.json"
DEFAULT_CURSO_OUTPUT_PATH = REPO_ROOT / "site" / "curso" / "index.html"
DEFAULT_SITEMAP_PATH = REPO_ROOT / "site" / "sitemap.xml"

CHANNEL_ES_ID = "UCMMRqgos55yR-7Eu-t7Fd7A"
SITE_BASE_URL = "https://andygold777.github.io/mercado930"
CURSO_CANONICAL_URL = f"{SITE_BASE_URL}/curso/"
EMPIEZA_TRACKED_URL = (
    "https://207-246-95-46.sslip.io/go/empieza"
    "?src=curso&utm_source=site&utm_medium=training&utm_campaign=curso_zuri&utm_content=curso_cta"
)
TELEGRAM_TRACKED_URL = (
    "https://207-246-95-46.sslip.io/go/tg"
    "?src=curso&utm_source=site&utm_medium=training&utm_campaign=curso_zuri&utm_content=guia_telegram"
)
AFFILIATE_DISCLOSURE_ES = (
    "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti."
)

YT_API_BASE = "https://www.googleapis.com/youtube/v3"

ALLOWED_MODULES = (
    "modulo-1-mentalidad-riesgo",
    "modulo-2-apertura-930",
    "modulo-3-confirmacion-entradas",
    "modulo-4-cuando-no-operar",
    "modulo-5-operaciones-en-vivo",
)
ALLOWED_LEVELS = ("básico", "intermedio", "avanzado")
ALLOWED_STATUSES = ("public", "scheduled", "private")
ELIGIBLE_PLAYLIST_STATUSES = frozenset({"public", "scheduled"})

FORBIDDEN_PATTERNS = (
    (r"\ben\s+bio\b", "Usa 'en el perfil' en lugar de 'en bio'."),
    (r"\b(guild|quest|raid|gremio)\b", "Sin palabras de videojuegos/RPG."),
    (
        r"\b(ganancias\s+garantizadas|dinero\s+f[aá]cil|hazte\s+rico|100%\s+seguro)\b",
        "Sin promesas de ganancias ni exageraciones.",
    ),
)

MODULE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "modulo-4-cuando-no-operar",
        (
            "no operar",
            "rango estrecho",
            "día trampa",
            "dia trampa",
            "quedarse fuera",
            "sobrelotear",
            "sin alertas",
            "no tocar",
        ),
    ),
    (
        "modulo-1-mentalidad-riesgo",
        (
            "1%",
            "0.5%",
            "demo",
            "mentalidad",
            "emociones",
            "pérdida",
            "perdida",
            "pánico",
            "panico",
            "10% al día",
            "10% al dia",
            "proteger tu cuenta",
            "gestión de riesgo",
            "gestion de riesgo",
        ),
    ),
    (
        "modulo-3-confirmacion-entradas",
        (
            "empareja",
            "emparejar",
            "retroceso",
            "confirmación",
            "confirmacion",
            "señal atm",
            "senal atm",
            "temporizador",
            "entrada",
        ),
    ),
    (
        "modulo-5-operaciones-en-vivo",
        (
            "en vivo",
            "cuenta regresiva",
            "clase en vivo",
            "revisión",
            "revision",
            "sesión en vivo",
            "sesion en vivo",
        ),
    ),
    (
        "modulo-2-apertura-930",
        (
            "9:30",
            "apertura",
            "campana",
            "mapa de nueva york",
            "mapa ny",
            "pre-apertura",
        ),
    ),
)


def _utc_now_iso(now: dt.datetime | None = None) -> str:
    current = now or dt.datetime.now(dt.timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=dt.timezone.utc)
    return current.astimezone(dt.timezone.utc).isoformat()


def load_library(library_path: Path = DEFAULT_LIBRARY_PATH) -> dict[str, Any]:
    return json.loads(Path(library_path).read_text(encoding="utf-8"))


def save_library(
    data: dict[str, Any],
    library_path: Path = DEFAULT_LIBRARY_PATH,
    *,
    now: dt.datetime | None = None,
) -> Path:
    data["updated_at"] = _utc_now_iso(now)
    path = Path(library_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def validate_spanish_text(text: str, *, context: str = "text") -> list[str]:
    errors: list[str] = []
    for pattern, reason in FORBIDDEN_PATTERNS:
        if re.search(pattern, text or "", flags=re.IGNORECASE):
            errors.append(f"{context}: {reason}")
    return errors


def validate_library(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    modules = data.get("modules") or []
    lessons = data.get("lessons") or []

    module_ids = [str(m.get("id") or "") for m in modules]
    if len(module_ids) != len(set(module_ids)):
        errors.append("Duplicate module IDs found.")
    for mid in module_ids:
        if mid not in ALLOWED_MODULES:
            errors.append(f"Unknown module ID: {mid}")

    master = data.get("master_playlist") or {}
    if "Solo educativo." not in str(master.get("description") or ""):
        errors.append("master_playlist.description must contain 'Solo educativo.'")
    errors.extend(validate_spanish_text(str(master.get("description") or ""), context="master_playlist"))

    for mod in modules:
        mid = str(mod.get("id") or "unknown")
        pdesc = str(mod.get("playlist_description") or "")
        if "Solo educativo." not in pdesc:
            errors.append(f"{mid}: playlist_description must contain 'Solo educativo.'")
        errors.extend(validate_spanish_text(pdesc, context=f"{mid}.playlist_description"))

    seen_ids: set[str] = set()
    seen_videos: set[str] = set()
    for lesson in lessons:
        lid = str(lesson.get("lesson_id") or "")
        if not lid:
            errors.append("Lesson missing lesson_id.")
            continue
        if lid in seen_ids:
            errors.append(f"Duplicate lesson_id: {lid}")
        seen_ids.add(lid)

        ctype = str(lesson.get("content_type") or "")
        if ctype not in ("short", "article"):
            errors.append(f"{lid}: invalid content_type={ctype!r}")

        vid = lesson.get("video_id")
        if ctype == "short":
            if not vid:
                errors.append(f"{lid}: short lesson missing video_id")
            elif vid in seen_videos:
                errors.append(f"Duplicate video_id: {vid}")
            else:
                seen_videos.add(str(vid))

        mod_id = str(lesson.get("module") or "")
        if mod_id not in module_ids:
            errors.append(f"{lid}: unknown module={mod_id!r}")

        level = str(lesson.get("level") or "")
        if level not in ALLOWED_LEVELS:
            errors.append(f"{lid}: invalid level={level!r}")

        status = str(lesson.get("status") or "")
        if status not in ALLOWED_STATUSES:
            errors.append(f"{lid}: invalid status={status!r}")

        for field in ("title", "rule", "key_quote"):
            val = str(lesson.get(field) or "").strip()
            if not val:
                errors.append(f"{lid}: missing {field}")
            errors.extend(validate_spanish_text(val, context=f"{lid}.{field}"))

    return errors


def classify_lesson(
    title: str,
    rule: str = "",
    tags: list[str] | None = None,
    *,
    module_hint: str | None = None,
    level_hint: str | None = None,
) -> tuple[str, str]:
    """Classify a clip/lesson into one of the 5 Coach Zuri curriculum modules + level."""
    chosen_module = ""
    if module_hint and module_hint in ALLOWED_MODULES:
        chosen_module = module_hint
    else:
        haystack = " ".join([title or "", rule or "", " ".join(tags or [])]).lower()
        best_mod = "modulo-2-apertura-930"
        best_score = 0
        for mod_id, keywords in MODULE_KEYWORDS:
            score = sum(1 for kw in keywords if kw in haystack)
            if score > best_score:
                best_score = score
                best_mod = mod_id
        chosen_module = best_mod

    if level_hint and level_hint in ALLOWED_LEVELS:
        chosen_level = level_hint
    elif chosen_module in ("modulo-1-mentalidad-riesgo", "modulo-2-apertura-930"):
        chosen_level = "básico"
    elif chosen_module == "modulo-5-operaciones-en-vivo":
        chosen_level = "avanzado"
    else:
        chosen_level = "intermedio"

    return chosen_module, chosen_level


def _extract_instruments(text: str) -> list[str]:
    found: list[str] = []
    upper = (text or "").upper()
    for sym in ("SPX", "NAS100", "US30", "XAUUSD"):
        if sym in upper:
            found.append(sym)
    return found or ["SPX", "NAS100"]


def upsert_lesson(
    entry: dict[str, Any],
    *,
    library_path: Path = DEFAULT_LIBRARY_PATH,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Idempotently add or update a lesson in training_library.json."""
    data = load_library(library_path)
    lessons: list[dict[str, Any]] = list(data.get("lessons") or [])

    module_id, level = classify_lesson(
        str(entry.get("title") or ""),
        str(entry.get("rule") or ""),
        list(entry.get("tags") or []),
        module_hint=entry.get("module"),
        level_hint=entry.get("level"),
    )

    video_id = entry.get("video_id")
    lesson_id = str(entry.get("lesson_id") or (f"short:{video_id}" if video_id else ""))
    if not lesson_id:
        raise ValueError("upsert_lesson requires lesson_id or video_id")

    existing_idx: int | None = None
    for idx, cur in enumerate(lessons):
        if cur.get("lesson_id") == lesson_id or (video_id and cur.get("video_id") == video_id):
            existing_idx = idx
            break

    if existing_idx is not None:
        current = dict(lessons[existing_idx])
        lesson_order = int(entry.get("lesson_order") or current.get("lesson_order") or 1)
    else:
        mod_orders = [int(x.get("lesson_order") or 0) for x in lessons if x.get("module") == module_id]
        lesson_order = int(entry.get("lesson_order") or (max(mod_orders, default=0) + 1))

    normalized = {
        "lesson_id": lesson_id,
        "content_type": str(entry.get("content_type") or ("short" if video_id else "article")),
        "video_id": video_id,
        "article_slug": entry.get("article_slug"),
        "article_url": entry.get("article_url"),
        "source_live_video_id": entry.get("source_live_video_id"),
        "source_timestamp_s": entry.get("source_timestamp_s"),
        "date": str(entry.get("date") or dt.date.today().isoformat()),
        "module": module_id,
        "lesson_order": lesson_order,
        "title": str(entry.get("title") or "").strip(),
        "rule": str(entry.get("rule") or "").strip(),
        "key_quote": str(entry.get("key_quote") or entry.get("rule") or "").strip(),
        "level": level,
        "instruments": list(entry.get("instruments") or _extract_instruments(
            f"{entry.get('title', '')} {entry.get('rule', '')}"
        )),
        "tags": list(entry.get("tags") or []),
        "related_lessons": list(entry.get("related_lessons") or []),
        "status": str(entry.get("status") or "scheduled"),
    }

    if existing_idx is not None:
        lessons[existing_idx] = normalized
    else:
        lessons.append(normalized)

    data["lessons"] = lessons
    save_library(data, library_path=library_path, now=now)
    return normalized


def curriculum_gaps(*, library_path: Path = DEFAULT_LIBRARY_PATH) -> list[dict[str, Any]]:
    """Return modules ordered by fewest published/scheduled Shorts to guide daily clipping."""
    data = load_library(library_path)
    lessons = data.get("lessons") or []
    summary: list[dict[str, Any]] = []
    for mod in sorted(data.get("modules") or [], key=lambda m: int(m.get("order") or 0)):
        mid = str(mod["id"])
        mod_lessons = [x for x in lessons if x.get("module") == mid]
        shorts = [
            x for x in mod_lessons
            if x.get("content_type") == "short" and x.get("status") in ELIGIBLE_PLAYLIST_STATUSES
        ]
        articles = [x for x in mod_lessons if x.get("content_type") == "article"]
        summary.append(
            {
                "module_id": mid,
                "order": int(mod.get("order") or 0),
                "short_name": str(mod.get("short_name") or ""),
                "shorts_count": len(shorts),
                "articles_count": len(articles),
                "total_lessons": len(mod_lessons),
            }
        )
    return sorted(summary, key=lambda item: (item["shorts_count"], item["total_lessons"], item["order"]))


# ---------------------------------------------------------------------------
# YouTube Data API v3 Playlist Operations (strictly create/update/insert only)
# ---------------------------------------------------------------------------
def _yt_request(
    method: str,
    endpoint: str,
    params: dict[str, str],
    token: str,
    body: dict[str, Any] | None = None,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    if method.upper() not in ("GET", "POST", "PUT"):
        raise ValueError(f"Refusing disallowed HTTP method for playlist sync: {method}")
    clean_ep = endpoint.lstrip("/")
    if method.upper() != "GET" and clean_ep not in ("playlists", "playlistItems"):
        raise ValueError(f"Refusing write to non-playlist endpoint: {clean_ep}")

    url = f"{YT_API_BASE}/{clean_ep}?{urllib.parse.urlencode(params)}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    raw_body: bytes | None = None
    if body is not None:
        raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    req = urllib.request.Request(url, data=raw_body, method=method.upper(), headers=headers)
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_my_playlists(
    token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    playlists: list[dict[str, Any]] = []
    page_token = ""
    while True:
        params = {"part": "id,snippet,status", "mine": "true", "maxResults": "50"}
        if page_token:
            params["pageToken"] = page_token
        data = _yt_request("GET", "playlists", params, token, opener=opener)
        playlists.extend(data.get("items") or [])
        page_token = str(data.get("nextPageToken") or "")
        if not page_token:
            break
    return playlists


def list_playlist_video_ids(
    token: str,
    playlist_id: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> list[str]:
    vids: list[str] = []
    page_token = ""
    while True:
        params = {
            "part": "snippet",
            "playlistId": playlist_id,
            "maxResults": "50",
        }
        if page_token:
            params["pageToken"] = page_token
        try:
            data = _yt_request("GET", "playlistItems", params, token, opener=opener)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return vids
            raise
        for item in data.get("items") or []:
            vid = (((item.get("snippet") or {}).get("resourceId") or {}).get("videoId") or "")
            if vid:
                vids.append(str(vid))
        page_token = str(data.get("nextPageToken") or "")
        if not page_token:
            break
    return vids


def inspect_video_eligibility(
    token: str,
    video_ids: list[str],
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, str]:
    """Return map of video_id -> 'public' | 'scheduled' | 'private' | 'missing'."""
    cleaned = [v.strip() for v in video_ids if v and v.strip()]
    if not cleaned:
        return {}
    result: dict[str, str] = {v: "missing" for v in cleaned}
    for i in range(0, len(cleaned), 50):
        batch = cleaned[i : i + 50]
        data = _yt_request(
            "GET",
            "videos",
            {"part": "status", "id": ",".join(batch)},
            token,
            opener=opener,
        )
        for item in data.get("items") or []:
            vid = str(item.get("id") or "")
            st = item.get("status") or {}
            privacy = str(st.get("privacyStatus") or "")
            publish_at = str(st.get("publishAt") or "")
            if privacy == "public":
                result[vid] = "public"
            elif privacy == "private" and publish_at:
                result[vid] = "scheduled"
            else:
                result[vid] = "private"
    return result


def ensure_playlist(
    token: str,
    *,
    title: str,
    description: str,
    existing_playlists: list[dict[str, Any]],
    known_playlist_id: str | None = None,
    dry_run: bool = False,
    opener: Callable[..., Any] | None = None,
) -> tuple[str, str]:
    """Find an existing playlist by ID or title, or create it public. Updates snippet if changed."""
    by_id = {str(p.get("id") or ""): p for p in existing_playlists}
    by_title = {
        str((p.get("snippet") or {}).get("title") or "").strip().lower(): p
        for p in existing_playlists
    }

    match = (by_id.get(known_playlist_id) if known_playlist_id else None) or by_title.get(
        title.strip().lower()
    )

    if match:
        pid = str(match["id"])
        snip = match.get("snippet") or {}
        st = match.get("status") or {}
        needs_update = (
            str(snip.get("title") or "").strip() != title.strip()
            or str(snip.get("description") or "").strip() != description.strip()
            or str(st.get("privacyStatus") or "") != "public"
        )
        if needs_update and not dry_run:
            _yt_request(
                "PUT",
                "playlists",
                {"part": "snippet,status"},
                token,
                body={
                    "id": pid,
                    "snippet": {
                        "title": title,
                        "description": description,
                        "defaultLanguage": "es",
                    },
                    "status": {"privacyStatus": "public"},
                },
                opener=opener,
            )
            return pid, "updated"
        return pid, "existing"

    if dry_run:
        return f"DRY_RUN:{title}", "would_create"

    created = _yt_request(
        "POST",
        "playlists",
        {"part": "snippet,status"},
        token,
        body={
            "snippet": {
                "title": title,
                "description": description,
                "defaultLanguage": "es",
            },
            "status": {"privacyStatus": "public"},
        },
        opener=opener,
    )
    pid = str(created.get("id") or "")
    if not pid:
        raise RuntimeError(f"playlists.insert returned no id for {title!r}: {created}")
    existing_playlists.append(created)
    return pid, "created"


def insert_playlist_item(
    token: str,
    playlist_id: str,
    video_id: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    for attempt in range(5):
        try:
            res = _yt_request(
                "POST",
                "playlistItems",
                {"part": "snippet"},
                token,
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": video_id,
                        },
                    }
                },
                opener=opener,
            )
            if opener is None:
                time.sleep(0.5)
            return res
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            if exc.code in (404, 409, 500, 503) and attempt < 4:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(f"YouTube playlistItems.insert HTTP {exc.code} for {video_id} -> {playlist_id}: {err_body}") from exc
    raise RuntimeError(f"Failed to insert {video_id} into playlist {playlist_id}")


def sync_youtube_playlists(
    token: str,
    *,
    library_path: Path = DEFAULT_LIBRARY_PATH,
    dry_run: bool = False,
    save: bool = True,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Create/update all module playlists + master playlist and insert public/scheduled Shorts in order."""
    data = load_library(library_path)
    errors = validate_library(data)
    if errors:
        raise ValueError(f"training_library.json validation failed: {errors}")

    existing_playlists = list_my_playlists(token, opener=opener)
    lessons = list(data.get("lessons") or [])
    short_lessons = [
        x for x in lessons
        if x.get("content_type") == "short" and x.get("video_id")
    ]
    all_video_ids = [str(x["video_id"]) for x in short_lessons]
    eligibility = inspect_video_eligibility(token, all_video_ids, opener=opener)

    report_modules: list[dict[str, Any]] = []
    master_ordered_vids: list[str] = []

    modules_sorted = sorted(data.get("modules") or [], key=lambda m: int(m.get("order") or 0))
    for mod in modules_sorted:
        mid = str(mod["id"])
        pid, action = ensure_playlist(
            token,
            title=str(mod["playlist_title"]),
            description=str(mod["playlist_description"]),
            existing_playlists=existing_playlists,
            known_playlist_id=mod.get("playlist_id"),
            dry_run=dry_run,
            opener=opener,
        )
        url = f"https://www.youtube.com/playlist?list={pid}" if not pid.startswith("DRY_RUN:") else ""

        mod_shorts = sorted(
            [x for x in short_lessons if x.get("module") == mid],
            key=lambda x: (int(x.get("lesson_order") or 0), str(x.get("date") or "")),
        )
        present_vids = (
            set(list_playlist_video_ids(token, pid, opener=opener))
            if not dry_run and action != "created" and not pid.startswith("DRY_RUN:")
            else set()
        )

        added: list[str] = []
        skipped_ineligible: list[dict[str, str]] = []
        already_present: list[str] = []

        for lesson in mod_shorts:
            vid = str(lesson["video_id"])
            yt_status = eligibility.get(vid, "missing")
            local_status = str(lesson.get("status") or "")
            if yt_status not in ELIGIBLE_PLAYLIST_STATUSES or local_status not in ELIGIBLE_PLAYLIST_STATUSES:
                skipped_ineligible.append({"video_id": vid, "yt_status": yt_status, "local_status": local_status})
                continue
            master_ordered_vids.append(vid)
            if vid in present_vids:
                already_present.append(vid)
                continue
            if not dry_run:
                insert_playlist_item(token, pid, vid, opener=opener)
                present_vids.add(vid)
            added.append(vid)

        if not dry_run:
            mod["playlist_id"] = pid
            mod["playlist_url"] = url

        report_modules.append(
            {
                "module_id": mid,
                "order": int(mod.get("order") or 0),
                "playlist_id": pid,
                "playlist_url": url,
                "playlist_action": action,
                "added": added,
                "already_present": already_present,
                "skipped_ineligible": skipped_ineligible,
            }
        )

    master = data["master_playlist"]
    master_pid, master_action = ensure_playlist(
        token,
        title=str(master["title"]),
        description=str(master["description"]),
        existing_playlists=existing_playlists,
        known_playlist_id=master.get("playlist_id"),
        dry_run=dry_run,
        opener=opener,
    )
    master_url = (
        f"https://www.youtube.com/playlist?list={master_pid}"
        if not master_pid.startswith("DRY_RUN:")
        else ""
    )
    master_present = (
        set(list_playlist_video_ids(token, master_pid, opener=opener))
        if not dry_run and master_action != "created" and not master_pid.startswith("DRY_RUN:")
        else set()
    )
    master_added: list[str] = []
    master_already: list[str] = []
    seen_master: set[str] = set()
    for vid in master_ordered_vids:
        if vid in seen_master:
            continue
        seen_master.add(vid)
        if vid in master_present:
            master_already.append(vid)
            continue
        if not dry_run:
            insert_playlist_item(token, master_pid, vid, opener=opener)
            master_present.add(vid)
        master_added.append(vid)

    if not dry_run:
        master["playlist_id"] = master_pid
        master["playlist_url"] = master_url
        if save:
            save_library(data, library_path=library_path)

    return {
        "dry_run": dry_run,
        "master_playlist": {
            "playlist_id": master_pid,
            "playlist_url": master_url,
            "playlist_action": master_action,
            "added": master_added,
            "already_present": master_already,
        },
        "modules": report_modules,
    }


def add_video_to_training_playlists(
    token: str,
    *,
    video_id: str,
    module_id: str,
    library_path: Path = DEFAULT_LIBRARY_PATH,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Idempotently add a newly published/scheduled video to its module + master playlist."""
    data = load_library(library_path)
    target_ids: list[str] = []
    for mod in data.get("modules") or []:
        if mod.get("id") == module_id and mod.get("playlist_id"):
            target_ids.append(str(mod["playlist_id"]))
    master_pid = (data.get("master_playlist") or {}).get("playlist_id")
    if master_pid:
        target_ids.append(str(master_pid))

    added_to: list[str] = []
    already_in: list[str] = []
    for pid in target_ids:
        existing = set(list_playlist_video_ids(token, pid, opener=opener))
        if video_id in existing:
            already_in.append(pid)
            continue
        insert_playlist_item(token, pid, video_id, opener=opener)
        added_to.append(pid)

    return {"video_id": video_id, "added_to": added_to, "already_in": already_in}


# ---------------------------------------------------------------------------
# Static Site Generator: /curso/index.html + sitemap.xml
# ---------------------------------------------------------------------------
def render_curso_html(data: dict[str, Any]) -> str:
    modules = sorted(data.get("modules") or [], key=lambda m: int(m.get("order") or 0))
    lessons = list(data.get("lessons") or [])
    lesson_by_id = {str(x["lesson_id"]): x for x in lessons}

    total_shorts = sum(
        1 for x in lessons if x.get("content_type") == "short" and x.get("status") in ELIGIBLE_PLAYLIST_STATUSES
    )
    total_articles = sum(1 for x in lessons if x.get("content_type") == "article")
    master_url = str((data.get("master_playlist") or {}).get("playlist_url") or "")

    toc_items: list[str] = []
    module_sections: list[str] = []

    for mod in modules:
        mid = str(mod["id"])
        order = int(mod.get("order") or 0)
        mod_lessons = sorted(
            [x for x in lessons if x.get("module") == mid and x.get("status") in ELIGIBLE_PLAYLIST_STATUSES],
            key=lambda x: (int(x.get("lesson_order") or 0), str(x.get("date") or "")),
        )
        shorts_n = sum(1 for x in mod_lessons if x.get("content_type") == "short")
        articles_n = sum(1 for x in mod_lessons if x.get("content_type") == "article")
        count_parts = []
        if shorts_n:
            count_parts.append(f"{shorts_n} {'video' if shorts_n == 1 else 'videos'}")
        if articles_n:
            count_parts.append(f"{articles_n} {'guía' if articles_n == 1 else 'guías'}")
        count_label = " · ".join(count_parts) or "Próximamente"

        toc_items.append(
            f'<a href="#{html.escape(mid)}" class="step-card" '
            f'style="display:block;text-decoration:none;background:var(--ivory);border:1px solid var(--gold-hair);'
            f'border-radius:12px;padding:0.95rem 1.1rem;">'
            f'<div style="font-size:0.78rem;color:var(--taupe);text-transform:uppercase;letter-spacing:0.04em;">'
            f'Módulo {order} · {html.escape(count_label)}</div>'
            f'<div style="font-family:var(--font-display);font-size:1.05rem;color:var(--navy);margin-top:0.2rem;">'
            f'{html.escape(str(mod["short_name"]))}</div></a>'
        )

        cards_html: list[str] = []
        for idx, lesson in enumerate(mod_lessons, start=1):
            ctype = str(lesson.get("content_type") or "")
            title = html.escape(str(lesson.get("title") or ""))
            rule = html.escape(str(lesson.get("rule") or ""))
            quote = html.escape(str(lesson.get("key_quote") or ""))
            level = html.escape(str(lesson.get("level") or "básico"))
            date_str = html.escape(str(lesson.get("date") or ""))
            instruments = " · ".join(html.escape(str(i)) for i in (lesson.get("instruments") or []))

            # Related /aprende/ article link
            article_links: list[str] = []
            if ctype == "article" and lesson.get("article_slug"):
                slug = html.escape(str(lesson["article_slug"]))
                article_links.append(
                    f'<a class="btn" href="../aprende/{slug}/" '
                    f'style="display:inline-block;margin-top:0.65rem;">Leer guía completa en Aprende →</a>'
                )
            else:
                for rel_id in lesson.get("related_lessons") or []:
                    rel = lesson_by_id.get(str(rel_id))
                    if rel and rel.get("content_type") == "article" and rel.get("article_slug"):
                        slug = html.escape(str(rel["article_slug"]))
                        rel_title = html.escape(str(rel.get("title") or "Guía relacionada"))
                        article_links.append(
                            f'<a href="../aprende/{slug}/" style="display:inline-block;margin-top:0.65rem;'
                            f'color:var(--navy);font-weight:600;text-decoration:underline;">'
                            f'Leer nota relacionada: {rel_title} →</a>'
                        )
                        break

            media_block = ""
            if ctype == "short" and lesson.get("video_id"):
                vid = html.escape(str(lesson["video_id"]))
                media_block = (
                    f'<div style="position:relative;width:100%;max-width:300px;aspect-ratio:9/16;'
                    f'margin:0.85rem 0;border-radius:12px;overflow:hidden;background:#0E1A26;">'
                    f'<iframe src="https://www.youtube.com/embed/{vid}" title="{title}" '
                    f'loading="lazy" style="position:absolute;inset:0;width:100%;height:100%;border:0;" '
                    f'allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" '
                    f'allowfullscreen></iframe></div>'
                )

            badge = "Mini-entrenamiento en video" if ctype == "short" else "Guía escrita de sesión"
            cards_html.append(
                f'<article style="background:#fff;border:1px solid var(--gold-hair);border-radius:14px;'
                f'padding:1.25rem;display:grid;gap:0.45rem;">'
                f'<div style="display:flex;flex-wrap:wrap;gap:0.5rem;align-items:center;font-size:0.8rem;color:var(--taupe);">'
                f'<span>Lección {order}.{idx}</span><span>·</span><span>{badge}</span>'
                f'<span>·</span><span>Nivel: {level}</span>'
                f'<span>·</span><span>{instruments}</span><span>·</span><span>{date_str}</span></div>'
                f'<h3 style="font-family:var(--font-display);font-size:1.24rem;color:var(--navy);margin:0.15rem 0 0;">'
                f'{title}</h3>'
                f'<p style="margin:0.2rem 0 0;color:var(--ink);"><strong>Regla clave:</strong> {rule}</p>'
                f'<blockquote style="margin:0.35rem 0 0;padding:0.55rem 0.85rem;border-left:3px solid var(--gold);'
                f'background:var(--ivory);color:var(--ink);font-size:0.94rem;">“{quote}”</blockquote>'
                f'{media_block}'
                f'{"".join(article_links)}'
                f'</article>'
            )

        pl_url = str(mod.get("playlist_url") or "")
        pl_btn = (
            f'<a class="btn primary compact" href="{html.escape(pl_url)}" target="_blank" rel="noopener">'
            f'Ver lista del Módulo {order} en YouTube →</a>'
            if pl_url
            else ""
        )

        module_sections.append(
            f'<section id="{html.escape(mid)}" style="margin-top:2.4rem;scroll-margin-top:1.5rem;">'
            f'<div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:0.8rem;'
            f'border-bottom:1px solid var(--gold-hair);padding-bottom:0.8rem;margin-bottom:1.1rem;">'
            f'<div><div style="font-size:0.82rem;color:var(--taupe);text-transform:uppercase;letter-spacing:0.05em;">'
            f'Módulo {order} · {html.escape(count_label)}</div>'
            f'<h2 style="font-family:var(--font-display);font-size:1.55rem;color:var(--navy);margin:0.15rem 0 0.35rem;">'
            f'{html.escape(str(mod["title"]))}</h2>'
            f'<p style="margin:0;color:var(--ink);max-width:66ch;">{html.escape(str(mod["summary"]))}</p></div>'
            f'{pl_btn}</div>'
            f'<div style="display:grid;gap:1.1rem;">{"".join(cards_html)}</div>'
            f'</section>'
        )

    master_cta = (
        f'<a class="btn primary" href="{html.escape(master_url)}" target="_blank" rel="noopener">'
        f'Abrir curso completo en YouTube →</a>'
        if master_url
        else ""
    )

    course_jsonld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Course",
            "name": "Método Coach Zuri en español — Biblioteca de entrenamientos",
            "description": (
                "Currículo gratuito en español organizado por módulos a partir de las sesiones en vivo "
                "de Coach Zuri (@vectorgames_) sobre SPX, NAS100, US30 y gestión de riesgo del 1%."
            ),
            "provider": {
                "@type": "Organization",
                "name": "Mercado 930",
                "sameAs": f"{SITE_BASE_URL}/es/",
            },
            "inLanguage": "es",
            "isAccessibleForFree": True,
            "url": CURSO_CANONICAL_URL,
        },
        ensure_ascii=False,
        indent=2,
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Curso gratis: Método Coach Zuri en español · Mercado 930</title>
  <meta name="description" content="Biblioteca ordenada de mini-entrenamientos en español del método de Coach Zuri (@vectorgames_): gestión de riesgo del 1%, apertura 9:30 NY, confirmación en SPX y NAS100 y cuándo no operar.">
  <meta name="theme-color" content="#0E1A26">
  <link rel="canonical" href="{CURSO_CANONICAL_URL}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="Curso gratis: Método Coach Zuri en español · Mercado 930">
  <meta property="og:description" content="Entrenamientos cortos y ordenados por módulos basados en las sesiones en vivo de Coach Zuri sobre SPX, NAS100, US30 y riesgo del 1%. Solo educativo.">
  <meta property="og:url" content="{CURSO_CANONICAL_URL}">
  <meta property="og:locale" content="es_419">
  <meta property="og:image" content="{SITE_BASE_URL}/assets/french-vintage-hero.jpg">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="Curso gratis: Método Coach Zuri en español · Mercado 930">
  <meta name="twitter:description" content="Mini-entrenamientos en español organizados por módulos sobre la apertura de las 9:30 NY y la regla del 1%. Solo educativo.">
  <meta name="twitter:image" content="{SITE_BASE_URL}/assets/french-vintage-hero.jpg">
  <link rel="icon" href="../assets/logo.jpg">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Playfair+Display:wght@600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../assets/styles.css">
  <script type="application/ld+json">
{course_jsonld}
  </script>
</head>
<body>
  <header class="site">
    <div class="mast-rule" aria-hidden="true"></div>
    <div class="wrap nav">
      <a class="brand" href="../es/index.html">
        <img src="../assets/logo.jpg" alt="Escudo de Mercado 930" width="46" height="46">
        <span class="brand-lockup">
          <span class="brand-name">Mercado 930</span>
          <span class="brand-sub">Curso · Método Zuri en español</span>
        </span>
      </a>
      <div class="nav-end">
        <a class="btn compact" href="../aprende/">Aprende</a>
        <a class="btn primary compact" href="{EMPIEZA_TRACKED_URL}">Empieza en 3 pasos</a>
      </div>
    </div>
  </header>

  <main class="wrap" style="padding:2rem 1.25rem 3.5rem;max-width:980px;">
    <p style="font-size:0.85rem;color:var(--taupe);margin:0 0 0.4rem;">
      <a href="../es/index.html" style="color:var(--taupe);">Inicio</a> · Curso gratis en español
    </p>
    <h1 style="font-family:var(--font-display);font-size:clamp(1.9rem,4.2vw,2.75rem);color:var(--navy);margin:0 0 0.65rem;">
      Método Coach Zuri en español
    </h1>
    <p style="color:var(--ink);max-width:68ch;margin:0 0 1.25rem;font-size:1.03rem;">
      Cada sesión en vivo de Coach Zuri (@vectorgames_) se convierte en mini-entrenamientos ordenados por módulos para la comunidad latina: mentalidad y riesgo del 1%, la apertura de las 9:30 NY, confirmación entre SPX, NAS100 y US30, y cuándo quedarse fuera.
    </p>

    <div style="display:flex;flex-wrap:wrap;gap:0.75rem;align-items:center;margin-bottom:1.8rem;">
      {master_cta}
      <a class="btn" href="{EMPIEZA_TRACKED_URL}">Empieza con Zuri en 3 pasos →</a>
      <a class="btn" href="{TELEGRAM_TRACKED_URL}">Guía gratis en Telegram</a>
      <span style="font-size:0.86rem;color:var(--taupe);">{len(modules)} módulos · {total_shorts} videos · {total_articles} guías</span>
    </div>

    <section aria-label="Mapa de módulos" style="margin-bottom:1.8rem;">
      <h2 style="font-family:var(--font-display);font-size:1.25rem;color:var(--navy);margin:0 0 0.75rem;">
        Ruta recomendada (de principio a fin)
      </h2>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:0.8rem;">
        {"".join(toc_items)}
      </div>
    </section>

    {"".join(module_sections)}

    <section style="margin-top:2.8rem;background:var(--navy);color:var(--ivory);border-radius:16px;padding:1.65rem;">
      <h2 style="font-family:var(--font-display);font-size:1.45rem;margin:0 0 0.5rem;color:#fff;">
        ¿Listo para practicar en orden?
      </h2>
      <p style="margin:0 0 1.1rem;max-width:64ch;color:rgba(255,255,255,0.88);">
        Sigue los 3 pasos en una sola página: acompaña el en vivo de las 9:30 NY, abre tu cuenta en demo o real en Crucial Markets y calibra tu lote al 1% antes de operar.
      </p>
      <div style="display:flex;flex-wrap:wrap;gap:0.75rem;">
        <a class="btn primary" href="{EMPIEZA_TRACKED_URL}">Ir a Empieza en 3 pasos →</a>
        <a class="btn" href="{TELEGRAM_TRACKED_URL}" style="background:rgba(255,255,255,0.12);color:#fff;border-color:rgba(255,255,255,0.28);">Recibir guía gratis en Telegram</a>
      </div>
    </section>
  </main>

  <footer class="wrap" style="padding:1.5rem 1.25rem 2.5rem;border-top:1px solid var(--gold-hair);font-size:0.85rem;color:var(--taupe);">
    <p style="margin:0 0 0.45rem;">{AFFILIATE_DISCLOSURE_ES}</p>
    <p style="margin:0;">Mercado 930 · Enlaces también disponibles en el perfil. Solo educativo.</p>
  </footer>
</body>
</html>
"""


def update_sitemap_for_curso(
    *,
    sitemap_path: Path = DEFAULT_SITEMAP_PATH,
    today: str | None = None,
) -> bool:
    """Idempotently add /curso/ to site/sitemap.xml."""
    path = Path(sitemap_path)
    xml = path.read_text(encoding="utf-8")
    if f"<loc>{CURSO_CANONICAL_URL}</loc>" in xml:
        return False
    lastmod = today or dt.date.today().isoformat()
    entry = (
        f"  <url>\n"
        f"    <loc>{CURSO_CANONICAL_URL}</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        f'    <xhtml:link rel="alternate" hreflang="es" href="{CURSO_CANONICAL_URL}"/>\n'
        f"  </url>\n"
    )
    if "</urlset>" not in xml:
        raise ValueError(f"Invalid sitemap XML (missing </urlset>): {path}")
    updated = xml.replace("</urlset>", f"{entry}</urlset>", 1)
    path.write_text(updated, encoding="utf-8")
    return True


def build_curso_site(
    *,
    library_path: Path = DEFAULT_LIBRARY_PATH,
    output_path: Path = DEFAULT_CURSO_OUTPUT_PATH,
    sitemap_path: Path = DEFAULT_SITEMAP_PATH,
) -> dict[str, Any]:
    data = load_library(library_path)
    errors = validate_library(data)
    if errors:
        raise ValueError(f"training_library.json validation failed: {errors}")

    html_content = render_curso_html(data)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_content, encoding="utf-8")

    sitemap_added = False
    if sitemap_path and Path(sitemap_path).exists():
        sitemap_added = update_sitemap_for_curso(sitemap_path=sitemap_path)

    return {
        "output_path": str(out),
        "bytes": len(html_content.encode("utf-8")),
        "sitemap_added": sitemap_added,
        "lessons_count": len(data.get("lessons") or []),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mercado 930 Spanish Training Library CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate", help="Validate training_library.json schema & Spanish rules")
    sub.add_parser("gaps", help="Show curriculum modules ordered by fewest Shorts")
    sub.add_parser("render-site", help="Generate site/curso/index.html and update sitemap.xml")

    p_sync = sub.add_parser("sync-playlists", help="Create/sync YouTube playlists from training_library.json")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--no-save", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "validate":
        data = load_library()
        errs = validate_library(data)
        if errs:
            print(json.dumps({"ok": False, "errors": errs}, indent=2, ensure_ascii=False))
            return 1
        print(json.dumps({"ok": True, "lessons": len(data.get("lessons") or []), "modules": len(data.get("modules") or [])}, indent=2))
        return 0

    if args.cmd == "gaps":
        print(json.dumps(curriculum_gaps(), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "render-site":
        res = build_curso_site()
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "sync-playlists":
        from automation.youtube_admin import refresh_access_token
        token = refresh_access_token(token_env="YT_REFRESH_TOKEN")
        res = sync_youtube_playlists(token, dry_run=args.dry_run, save=not args.no_save)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
