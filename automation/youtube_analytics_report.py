#!/usr/bin/env python3
"""Read-only YouTube Data API v3 + YouTube Analytics API v2 report fetcher.

Never uploads, modifies, schedules, or deletes any video or channel setting.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

YT_TOKEN_URL = "https://oauth2.googleapis.com/token"
YT_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
YT_DATA_BASE = "https://www.googleapis.com/youtube/v3"
YT_ANALYTICS_BASE = "https://youtubeanalytics.googleapis.com/v2/reports"

ES_CHANNEL_ID = "UCMMRqgos55yR-7Eu-t7Fd7A"
EN_CHANNEL_ID = "UCDcMtdU4XiumK5PbBopNotA"
EXTRA_ES_IDS = [
    "9Wc9F_vx4XQ",
    "peu9pCEx26c",
    "NZkUXK3VfYc",
    "Hc2tLWA_-Gg",
    "vZB7H9k9LDo",
    "URP5Du7WvPE",
    "lZBrz19SV7E",
    "P3Ir9CTAMdc",
]


def _http_json(url: str, *, headers: dict[str, str] | None = None, data: bytes | None = None) -> tuple[int, Any]:
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"raw": body[:1000]}
        return exc.code, parsed


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    payload = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    ).encode("utf-8")
    status, data = _http_json(
        YT_TOKEN_URL,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data=payload,
    )
    if status != 200 or "access_token" not in data:
        raise RuntimeError(f"OAuth token refresh failed ({status}): {data}")
    return str(data["access_token"])


def yt_get(base: str, path: str, params: dict[str, str], token: str) -> tuple[int, Any]:
    qs = urllib.parse.urlencode(params)
    url = f"{base}/{path}?{qs}" if path else f"{base}?{qs}"
    return _http_json(url, headers={"Authorization": f"Bearer {token}"})


def fetch_videos_batched(video_ids: list[str], token: str) -> list[dict[str, Any]]:
    seen: set[str] = set()
    uniq = [v for v in video_ids if v and not (v in seen or seen.add(v))]
    out: list[dict[str, Any]] = []
    for i in range(0, len(uniq), 50):
        batch = uniq[i : i + 50]
        status, data = yt_get(
            YT_DATA_BASE,
            "videos",
            {"part": "snippet,contentDetails,statistics,status", "id": ",".join(batch)},
            token,
        )
        if status == 200:
            for item in data.get("items", []):
                sn = item.get("snippet", {})
                st = item.get("statistics", {})
                cd = item.get("contentDetails", {})
                vs = item.get("status", {})
                out.append(
                    {
                        "id": item.get("id"),
                        "channelId": sn.get("channelId"),
                        "title": sn.get("title"),
                        "publishedAt": sn.get("publishedAt"),
                        "duration": cd.get("duration"),
                        "privacyStatus": vs.get("privacyStatus"),
                        "publishAt": vs.get("publishAt"),
                        "viewCount": int(st.get("viewCount", 0)) if "viewCount" in st else None,
                        "likeCount": int(st.get("likeCount", 0)) if "likeCount" in st else None,
                        "commentCount": int(st.get("commentCount", 0)) if "commentCount" in st else None,
                    }
                )
    return out


def main() -> int:
    client_id = os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()
    if not (client_id and client_secret and refresh_token):
        print("Missing YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN", file=sys.stderr)
        return 1

    token = refresh_access_token(client_id, client_secret, refresh_token)

    # 1. Inspect scopes (never print token)
    ti_status, ti_data = _http_json(
        f"{YT_TOKENINFO_URL}?{urllib.parse.urlencode({'access_token': token})}"
    )
    scopes = ti_data.get("scope", "").split() if isinstance(ti_data, dict) else []

    # 2. Channels metadata & uploads playlists
    ch_status, ch_data = yt_get(
        YT_DATA_BASE,
        "channels",
        {"part": "snippet,statistics,contentDetails", "id": f"{ES_CHANNEL_ID},{EN_CHANNEL_ID}"},
        token,
    )
    channels: dict[str, Any] = {}
    uploads_playlists: dict[str, str] = {}
    if ch_status == 200:
        for item in ch_data.get("items", []):
            cid = item["id"]
            st = item.get("statistics", {})
            channels[cid] = {
                "title": item.get("snippet", {}).get("title"),
                "customUrl": item.get("snippet", {}).get("customUrl"),
                "subscriberCount": int(st.get("subscriberCount", 0)) if "subscriberCount" in st else None,
                "viewCount": int(st.get("viewCount", 0)) if "viewCount" in st else None,
                "videoCount": int(st.get("videoCount", 0)) if "videoCount" in st else None,
            }
            up = item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            if up:
                uploads_playlists[cid] = up

    # 3. Fetch uploads for both channels
    es_ids = list(EXTRA_ES_IDS)
    en_ids: list[str] = []
    for cid, pl_id in uploads_playlists.items():
        max_res = "50" if cid == ES_CHANNEL_ID else "25"
        pl_status, pl_data = yt_get(
            YT_DATA_BASE,
            "playlistItems",
            {"part": "contentDetails", "playlistId": pl_id, "maxResults": max_res},
            token,
        )
        if pl_status == 200:
            vids = [it.get("contentDetails", {}).get("videoId") for it in pl_data.get("items", [])]
            if cid == ES_CHANNEL_ID:
                es_ids.extend([v for v in vids if v])
            else:
                en_ids.extend([v for v in vids if v])

    es_videos = fetch_videos_batched(es_ids, token)
    en_videos = fetch_videos_batched(en_ids, token)

    # 4. YouTube Analytics API v2 (ES channel MINE)
    start_date = os.environ.get("START_DATE", "2026-12-01")
    end_date = os.environ.get("END_DATE", "2027-01-01")

    ch_ana_status, ch_ana_data = yt_get(
        YT_ANALYTICS_BASE,
        "",
        {
            "ids": "channel==MINE",
            "startDate": start_date,
            "endDate": end_date,
            "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained,subscribersLost",
        },
        token,
    )

    vid_ana_status, vid_ana_data = yt_get(
        YT_ANALYTICS_BASE,
        "",
        {
            "ids": "channel==MINE",
            "startDate": start_date,
            "endDate": end_date,
            "dimensions": "video",
            "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained,subscribersLost",
            "sort": "-views",
            "maxResults": "50",
        },
        token,
    )

    retention: dict[str, Any] = {}
    if vid_ana_status == 200:
        public_es_with_views = [
            v["id"] for v in es_videos if v.get("privacyStatus") == "public" and (v.get("viewCount") or 0) > 0
        ]
        for vid in public_es_with_views[:15]:
            r_status, r_data = yt_get(
                YT_ANALYTICS_BASE,
                "",
                {
                    "ids": "channel==MINE",
                    "startDate": start_date,
                    "endDate": end_date,
                    "dimensions": "elapsedVideoTimeRatio",
                    "metrics": "audienceWatchRatio,relativeRetentionPerformance",
                    "filters": f"video=={vid}",
                },
                token,
            )
            retention[vid] = {"status": r_status, "data": r_data}

    result = {
        "tokeninfo_status": ti_status,
        "scopes": scopes,
        "channels": channels,
        "es_videos": es_videos,
        "en_videos": en_videos,
        "analytics_window": {"startDate": start_date, "endDate": end_date},
        "channel_analytics": {"status": ch_ana_status, "data": ch_ana_data},
        "video_analytics": {"status": vid_ana_status, "data": vid_ana_data},
        "retention": retention,
    }
    print("===ANALYTICS_JSON_START===")
    print(json.dumps(result))
    print("===ANALYTICS_JSON_END===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
