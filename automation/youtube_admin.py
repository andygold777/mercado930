#!/usr/bin/env python3
"""YouTube channel probe and duplicate-Short cleanup utility.

Used by .github/workflows/youtube-maintenance.yml to:
  1. Probe which YouTube channel(s) YT_REFRESH_TOKEN (and optionally
     YT_EN_REFRESH_TOKEN) can act on via channels.list(mine=true).
  2. List Shorts published in an AST date window (default 2026-12-27..2026-12-29),
     choose exactly ONE to keep per day (highest viewCount; earliest publishedAt
     on ties), and print a dry-run deletion plan.
  3. Delete ONLY explicitly passed video IDs (--delete-ids ... --confirm-delete)
     after enforcing hard safety guards (never delete Hc2tLWA_-Gg, never delete
     outside the approved window, never delete the last remaining video of a day).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

AST_TZ = dt.timezone(dt.timedelta(hours=-4))
YT_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_API_BASE = "https://www.googleapis.com/youtube/v3"

CHANNEL_ES_ID = "UCMMRqgos55yR-7Eu-t7Fd7A"
CHANNEL_EN_ID = "UCDcMtdU4XiumK5PbBopNotA"
PROTECTED_VIDEO_IDS = frozenset({"Hc2tLWA_-Gg"})
DEFAULT_SINCE = "2026-12-27"
DEFAULT_UNTIL = "2026-12-29"


def refresh_access_token(
    *,
    client_id: str | None = None,
    client_secret: str | None = None,
    refresh_token: str | None = None,
    token_env: str = "YT_REFRESH_TOKEN",
    opener: Callable[..., Any] | None = None,
) -> str:
    cid = (client_id if client_id is not None else os.environ.get("YT_CLIENT_ID", "")).strip()
    csec = (client_secret if client_secret is not None else os.environ.get("YT_CLIENT_SECRET", "")).strip()
    rtok = (refresh_token if refresh_token is not None else os.environ.get(token_env, "")).strip()
    if not (cid and csec and rtok):
        raise RuntimeError(f"Missing YouTube OAuth env vars (YT_CLIENT_ID, YT_CLIENT_SECRET, {token_env})")
    body = urllib.parse.urlencode(
        {
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": rtok,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    req = urllib.request.Request(YT_TOKEN_URL, data=body, method="POST")
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    token = payload.get("access_token")
    if not token:
        raise RuntimeError(f"YouTube token refresh failed: {payload}")
    return str(token)


def yt_api_get(
    endpoint: str,
    params: dict[str, str],
    token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    url = f"{YT_API_BASE}/{endpoint.lstrip('/')}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        method="GET",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def yt_api_delete(
    endpoint: str,
    params: dict[str, str],
    token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> int:
    url = f"{YT_API_BASE}/{endpoint.lstrip('/')}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(
        url,
        method="DELETE",
        headers={"Authorization": f"Bearer {token}"},
    )
    open_fn = opener or urllib.request.urlopen
    with open_fn(req, timeout=30) as resp:
        return int(getattr(resp, "status", 204))


def parse_ast_date(iso_ts: str) -> str:
    raw = (iso_ts or "").strip()
    if not raw:
        return ""
    parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(AST_TZ).date().isoformat()


def probe_token_channels(
    token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    data = yt_api_get(
        "channels",
        {"part": "id,snippet,contentDetails", "mine": "true", "maxResults": "50"},
        token,
        opener=opener,
    )
    channels = []
    for item in data.get("items") or []:
        cid = str(item.get("id") or "")
        snip = item.get("snippet") or {}
        rel = ((item.get("contentDetails") or {}).get("relatedPlaylists") or {})
        channels.append(
            {
                "id": cid,
                "title": str(snip.get("title") or ""),
                "customUrl": str(snip.get("customUrl") or ""),
                "uploads_playlist": str(rel.get("uploads") or ""),
            }
        )
    ids = {c["id"] for c in channels}
    return {
        "channels": channels,
        "has_es_channel": CHANNEL_ES_ID in ids,
        "has_en_channel": CHANNEL_EN_ID in ids,
    }


def list_channel_videos_in_window(
    token: str,
    uploads_playlist_id: str,
    *,
    since_date: str = DEFAULT_SINCE,
    until_date: str = DEFAULT_UNTIL,
    max_pages: int = 5,
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    video_ids: list[str] = []
    page_token = ""
    for _ in range(max_pages):
        params = {
            "part": "contentDetails,snippet",
            "playlistId": uploads_playlist_id,
            "maxResults": "50",
        }
        if page_token:
            params["pageToken"] = page_token
        page = yt_api_get("playlistItems", params, token, opener=opener)
        items = page.get("items") or []
        if not items:
            break
        reached_older = False
        for item in items:
            cd = item.get("contentDetails") or {}
            snip = item.get("snippet") or {}
            vid = str(cd.get("videoId") or (snip.get("resourceId") or {}).get("videoId") or "").strip()
            pub = str(cd.get("videoPublishedAt") or snip.get("publishedAt") or "").strip()
            if not vid:
                continue
            day = parse_ast_date(pub) if pub else ""
            if day and day < since_date:
                reached_older = True
            if not day or (since_date <= day <= until_date):
                video_ids.append(vid)
        page_token = str(page.get("nextPageToken") or "")
        if not page_token or reached_older:
            break

    if not video_ids:
        return []

    videos: list[dict[str, Any]] = []
    for idx in range(0, len(video_ids), 50):
        batch = video_ids[idx : idx + 50]
        resp = yt_api_get(
            "videos",
            {"part": "snippet,statistics,status", "id": ",".join(batch)},
            token,
            opener=opener,
        )
        for item in resp.get("items") or []:
            vid = str(item.get("id") or "")
            snip = item.get("snippet") or {}
            stats = item.get("statistics") or {}
            pub = str(snip.get("publishedAt") or "")
            day = parse_ast_date(pub)
            if not (since_date <= day <= until_date):
                continue
            videos.append(
                {
                    "id": vid,
                    "ast_date": day,
                    "published_at": pub,
                    "views": int(stats.get("viewCount") or 0),
                    "likes": int(stats.get("likeCount") or 0),
                    "comments": int(stats.get("commentCount") or 0),
                    "title": str(snip.get("title") or ""),
                    "privacy": str((item.get("status") or {}).get("privacyStatus") or ""),
                }
            )
    return videos


def plan_duplicate_cleanup(
    videos: list[dict[str, Any]],
    *,
    since_date: str = DEFAULT_SINCE,
    until_date: str = DEFAULT_UNTIL,
    protected_ids: frozenset[str] = PROTECTED_VIDEO_IDS,
) -> dict[str, Any]:
    """Keep exactly ONE video per AST day: highest views, earliest published_at on tie."""
    by_day: dict[str, list[dict[str, Any]]] = {}
    for v in videos:
        day = str(v.get("ast_date") or parse_ast_date(str(v.get("published_at") or "")))
        if not (since_date <= day <= until_date):
            continue
        by_day.setdefault(day, []).append(dict(v, ast_date=day))

    kept: list[dict[str, Any]] = []
    to_delete: list[dict[str, Any]] = []
    days_plan: dict[str, dict[str, Any]] = {}

    for day in sorted(by_day.keys()):
        day_videos = sorted(
            by_day[day],
            key=lambda x: (-int(x.get("views") or 0), str(x.get("published_at") or ""), str(x.get("id") or "")),
        )
        winner = day_videos[0]
        kept.append(winner)
        day_deletes: list[dict[str, Any]] = []
        for candidate in day_videos[1:]:
            if str(candidate.get("id") or "") in protected_ids:
                kept.append(candidate)
                continue
            to_delete.append(candidate)
            day_deletes.append(candidate)
        days_plan[day] = {"keep": winner, "delete": day_deletes}

    return {
        "since_date": since_date,
        "until_date": until_date,
        "days": days_plan,
        "kept": kept,
        "delete": to_delete,
        "kept_ids": [v["id"] for v in kept],
        "delete_ids": [v["id"] for v in to_delete],
    }


def validate_explicit_delete_ids(
    requested_ids: list[str],
    videos: list[dict[str, Any]],
    *,
    since_date: str = DEFAULT_SINCE,
    until_date: str = DEFAULT_UNTIL,
    protected_ids: frozenset[str] = PROTECTED_VIDEO_IDS,
) -> list[str]:
    """Validate explicit delete IDs against safety guards before calling videos.delete."""
    cleaned = [vid.strip() for vid in requested_ids if vid.strip()]
    if not cleaned:
        raise ValueError("No video IDs provided to delete")
    seen: list[str] = []
    for vid in cleaned:
        if vid not in seen:
            seen.append(vid)

    for vid in seen:
        if vid in protected_ids:
            raise ValueError(f"Refusing to delete protected video ID: {vid}")

    by_id = {str(v["id"]): v for v in videos}
    by_day: dict[str, list[str]] = {}
    for v in videos:
        day = str(v.get("ast_date") or parse_ast_date(str(v.get("published_at") or "")))
        by_day.setdefault(day, []).append(str(v["id"]))

    for vid in seen:
        if vid not in by_id:
            raise ValueError(
                f"Refusing to delete {vid}: not found in approved window {since_date}..{until_date} AST"
            )
        day = str(by_id[vid].get("ast_date") or parse_ast_date(str(by_id[vid].get("published_at") or "")))
        if not (since_date <= day <= until_date):
            raise ValueError(f"Refusing to delete {vid}: date {day} outside {since_date}..{until_date}")

    # Ensure at least one video remains on every day that had videos.
    delete_set = set(seen)
    for day, vids in by_day.items():
        remaining = [v for v in vids if v not in delete_set]
        if not remaining:
            raise ValueError(f"Refusing to delete all videos for day {day}: {vids}")

    return seen


def execute_deletions(
    token: str,
    delete_ids: list[str],
    videos: list[dict[str, Any]],
    *,
    since_date: str = DEFAULT_SINCE,
    until_date: str = DEFAULT_UNTIL,
    confirm_delete: bool = False,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    validated = validate_explicit_delete_ids(
        delete_ids, videos, since_date=since_date, until_date=until_date
    )
    if not confirm_delete:
        return {"dry_run": True, "would_delete": validated, "deleted": [], "errors": []}

    deleted: list[str] = []
    errors: list[dict[str, str]] = []
    for vid in validated:
        try:
            status = yt_api_delete("videos", {"id": vid}, token, opener=opener)
            print(f"DELETED {vid} (HTTP {status})")
            deleted.append(vid)
        except Exception as exc:
            print(f"ERROR deleting {vid}: {exc}", file=sys.stderr)
            errors.append({"id": vid, "error": str(exc)})
    return {"dry_run": False, "deleted": deleted, "errors": errors}




def yt_api_put(
    endpoint: str,
    params: dict[str, str],
    payload: dict[str, Any],
    token: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    url = f"{YT_API_BASE}/{endpoint.lstrip('/')}?{urllib.parse.urlencode(params)}"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"YouTube API PUT {endpoint} failed HTTP {exc.code}: {body}") from exc


def inspect_videos(
    token: str,
    video_ids: list[str],
    *,
    opener: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    cleaned = [vid.strip() for vid in video_ids if vid.strip()]
    if not cleaned:
        return []
    resp = yt_api_get(
        "videos",
        {"part": "snippet,status", "id": ",".join(cleaned)},
        token,
        opener=opener,
    )
    out: list[dict[str, Any]] = []
    for item in resp.get("items") or []:
        snip = item.get("snippet") or {}
        st = item.get("status") or {}
        out.append(
            {
                "id": str(item.get("id") or ""),
                "title": str(snip.get("title") or ""),
                "publishedAt": snip.get("publishedAt"),
                "privacyStatus": st.get("privacyStatus"),
                "publishAt": st.get("publishAt"),
                "uploadStatus": st.get("uploadStatus"),
                "embeddable": st.get("embeddable"),
                "license": st.get("license"),
                "publicStatsViewable": st.get("publicStatsViewable"),
                "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids"),
            }
        )
    return out


def _base_status_payload(current: dict[str, Any]) -> dict[str, Any]:
    status: dict[str, Any] = {"privacyStatus": "private"}
    for key in ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids"):
        if current.get(key) is not None:
            status[key] = current[key]
    return status


def unschedule_videos(
    token: str,
    video_ids: list[str],
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    cleaned = [vid.strip() for vid in video_ids if vid.strip()]
    if not cleaned:
        raise ValueError("No video IDs provided to unschedule")
    before = {v["id"]: v for v in inspect_videos(token, cleaned, opener=opener)}
    updated: list[str] = []
    errors: list[dict[str, str]] = []
    for vid in cleaned:
        cur = before.get(vid)
        if not cur:
            errors.append({"id": vid, "error": "Video not found via videos.list"})
            continue
        status_obj = _base_status_payload(cur)
        # Explicitly omit publishAt while keeping privacyStatus=private to clear schedule.
        try:
            yt_api_put(
                "videos",
                {"part": "status"},
                {"id": vid, "status": status_obj},
                token,
                opener=opener,
            )
            updated.append(vid)
        except Exception as exc:
            errors.append({"id": vid, "error": str(exc)})
    after = inspect_videos(token, cleaned, opener=opener)
    for item in after:
        if item.get("privacyStatus") != "private" or item.get("publishAt"):
            errors.append(
                {
                    "id": item["id"],
                    "error": f"Post-update verification failed: privacyStatus={item.get('privacyStatus')} publishAt={item.get('publishAt')}",
                }
            )
    return {"updated": updated, "after": after, "errors": errors}


def reschedule_video(
    token: str,
    video_id: str,
    publish_at_iso: str,
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    vid = video_id.strip()
    iso = publish_at_iso.strip()
    if not vid or not iso:
        raise ValueError("Both video_id and publish_at_iso are required for reschedule")
    before_list = inspect_videos(token, [vid], opener=opener)
    if not before_list:
        raise RuntimeError(f"Video {vid} not found via videos.list")
    status_obj = _base_status_payload(before_list[0])
    status_obj["publishAt"] = iso
    yt_api_put(
        "videos",
        {"part": "status"},
        {"id": vid, "status": status_obj},
        token,
        opener=opener,
    )
    after = inspect_videos(token, [vid], opener=opener)
    return {"updated": vid, "after": after}


def delete_private_videos(
    token: str,
    video_ids: list[str],
    *,
    opener: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    cleaned = [vid.strip() for vid in video_ids if vid.strip()]
    if not cleaned:
        raise ValueError("No video IDs provided")
    for vid in cleaned:
        if vid in PROTECTED_VIDEO_IDS:
            raise ValueError(f"Refusing to delete protected video ID: {vid}")
    current = {v["id"]: v for v in inspect_videos(token, cleaned, opener=opener)}
    deleted: list[str] = []
    errors: list[dict[str, str]] = []
    for vid in cleaned:
        info = current.get(vid)
        if not info:
            errors.append({"id": vid, "error": "Video not found"})
            continue
        if info.get("privacyStatus") != "private":
            errors.append({"id": vid, "error": f"Refusing to delete non-private video ({info.get('privacyStatus')})"})
            continue
        try:
            status = yt_api_delete("videos", {"id": vid}, token, opener=opener)
            deleted.append(vid)
            print(f"DELETED PRIVATE {vid} (HTTP {status})")
        except Exception as exc:
            errors.append({"id": vid, "error": str(exc)})
    return {"deleted": deleted, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YouTube channel probe, schedule admin & duplicate cleanup")
    parser.add_argument(
        "--action",
        required=True,
        choices=["probe", "plan_dedupe", "delete_duplicates", "inspect", "unschedule", "reschedule", "delete_private", "sync_playlists"],
    )
    parser.add_argument("--since", default=DEFAULT_SINCE, help="Start AST date YYYY-MM-DD")
    parser.add_argument("--until", default=DEFAULT_UNTIL, help="End AST date YYYY-MM-DD")
    parser.add_argument("--delete-ids", default="", help="Comma-separated video IDs to delete")
    parser.add_argument("--confirm-delete", action="store_true", help="Actually execute videos.delete")
    parser.add_argument("--video-ids", default="", help="Comma-separated video IDs for inspect/unschedule/reschedule/delete_private")
    parser.add_argument("--publish-at", default="", help="ISO-8601 publishAt timestamp for reschedule")
    parser.add_argument("--check-ids", default="", help="Comma-separated video IDs to inspect after the action")
    parser.add_argument("--dry-run", action="store_true", help="Dry-run mode (for sync_playlists)")
    args = parser.parse_args(argv)

    token = refresh_access_token(token_env="YT_REFRESH_TOKEN")

    if args.action == "sync_playlists":
        from automation.training_library import sync_youtube_playlists
        res = sync_youtube_playlists(token, dry_run=args.dry_run, save=False)
        print("=== SYNC PLAYLISTS RESULT ===")
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.action == "inspect":
        vids = [x.strip() for x in args.video_ids.split(",") if x.strip()]
        res = inspect_videos(token, vids)
        print("=== VIDEO STATUS ===")
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    if args.action == "unschedule":
        vids = [x.strip() for x in args.video_ids.split(",") if x.strip()]
        res = unschedule_videos(token, vids)
        print("=== UNSCHEDULE RESULT ===")
        print(json.dumps(res, indent=2, ensure_ascii=False))
        if args.check_ids.strip():
            check_vids = [x.strip() for x in args.check_ids.split(",") if x.strip()]
            print("=== CHECK VIDEO STATUS ===")
            print(json.dumps(inspect_videos(token, check_vids), indent=2, ensure_ascii=False))
        return 1 if res.get("errors") else 0

    if args.action == "reschedule":
        vids = [x.strip() for x in args.video_ids.split(",") if x.strip()]
        if len(vids) != 1:
            raise ValueError("reschedule requires exactly one video ID in --video-ids")
        res = reschedule_video(token, vids[0], args.publish_at)
        print("=== RESCHEDULE RESULT ===")
        print(json.dumps(res, indent=2, ensure_ascii=False))
        if args.check_ids.strip():
            check_vids = [x.strip() for x in args.check_ids.split(",") if x.strip()]
            print("=== CHECK VIDEO STATUS ===")
            print(json.dumps(inspect_videos(token, check_vids), indent=2, ensure_ascii=False))
        return 0

    if args.action == "delete_private":
        vids = [x.strip() for x in args.video_ids.split(",") if x.strip()]
        res = delete_private_videos(token, vids)
        print("=== DELETE PRIVATE RESULT ===")
        print(json.dumps(res, indent=2, ensure_ascii=False))
        if args.check_ids.strip():
            check_vids = [x.strip() for x in args.check_ids.split(",") if x.strip()]
            print("=== CHECK VIDEO STATUS ===")
            print(json.dumps(inspect_videos(token, check_vids), indent=2, ensure_ascii=False))
        return 1 if res.get("errors") else 0

    probe = probe_token_channels(token)
    print("=== PRIMARY TOKEN (YT_REFRESH_TOKEN) CHANNEL PROBE ===")
    print(json.dumps(probe, indent=2, ensure_ascii=False))

    if os.environ.get("YT_EN_REFRESH_TOKEN", "").strip():
        try:
            en_token = refresh_access_token(token_env="YT_EN_REFRESH_TOKEN")
            en_probe = probe_token_channels(en_token)
            print("=== EN TOKEN (YT_EN_REFRESH_TOKEN) CHANNEL PROBE ===")
            print(json.dumps(en_probe, indent=2, ensure_ascii=False))
        except Exception as exc:
            print(f"=== EN TOKEN PROBE FAILED: {exc} ===", file=sys.stderr)
    else:
        print("=== EN TOKEN (YT_EN_REFRESH_TOKEN): NOT SET ===")

    if args.action == "probe":
        return 0

    es_chan = next((c for c in probe["channels"] if c["id"] == CHANNEL_ES_ID), None)
    if not es_chan or not es_chan.get("uploads_playlist"):
        raise RuntimeError(f"Primary token does not have access to ES channel {CHANNEL_ES_ID}")

    videos = list_channel_videos_in_window(
        token,
        es_chan["uploads_playlist"],
        since_date=args.since,
        until_date=args.until,
    )
    plan = plan_duplicate_cleanup(videos, since_date=args.since, until_date=args.until)

    print(f"=== DUPLICATE CLEANUP PLAN ({args.since}..{args.until} AST) ===")
    for day, info in plan["days"].items():
        k = info["keep"]
        print(f"[{day}] KEEP   {k['id']}  views={k['views']}  pub={k['published_at']}  title={k['title']}")
        for d in info["delete"]:
            print(f"[{day}] DELETE {d['id']}  views={d['views']}  pub={d['published_at']}  title={d['title']}")
    print("KEPT_IDS=" + ",".join(plan["kept_ids"]))
    print("DELETE_IDS=" + ",".join(plan["delete_ids"]))

    if args.action == "plan_dedupe":
        return 0

    requested = [x.strip() for x in args.delete_ids.split(",") if x.strip()]
    result = execute_deletions(
        token,
        requested,
        videos,
        since_date=args.since,
        until_date=args.until,
        confirm_delete=args.confirm_delete,
    )
    print("=== DELETE RESULT ===")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if result.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
