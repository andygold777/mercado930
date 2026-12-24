#!/usr/bin/env python3
"""Plug-and-play cross-post bridge for a rendered Mercado 930 Short.

Routes Spanish clips to @mercado930 and English clips to @andrewtradesdaily.
Adapters (first match wins per platform):
  1. Upload-Post  UPLOAD_POST_API_KEY
  2. Direct       TIKTOK_ACCESS_TOKEN / IG_ACCESS_TOKEN

Missing keys are a graceful no-op. --dry-run never hits the network.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

CHANNEL_ES = "@mercado930"
CHANNEL_EN = "@andrewtradesdaily"
HANDLE_ES = "mercado930"
HANDLE_EN = "andrewtradesdaily"

UPLOAD_POST_URL = "https://api.upload-post.com/api/upload"
TIKTOK_INIT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
IG_GRAPH_ROOT = "https://graph.facebook.com/v21.0"

LANG_CHANNEL = {
    "es": CHANNEL_ES,
    "en": CHANNEL_EN,
}


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def normalize_lang(lang: str | None) -> str:
    value = (lang or "es").strip().lower()
    if value in ("en", "eng", "english", "andrew", "andrew_en"):
        return "en"
    return "es"


def normalize_channel(channel: str | None, lang: str | None = None) -> str:
    raw = (channel or "").strip()
    lowered = raw.lower().lstrip("@")
    if lowered in (HANDLE_EN, "andrewtradesdaily", "andrew_en", "en"):
        return CHANNEL_EN
    if lowered in (HANDLE_ES, "mercado930", "mercado930_es", "es"):
        return CHANNEL_ES
    return LANG_CHANNEL[normalize_lang(lang)]


def resolve_route(lang: str | None, channel: str | None = None) -> dict[str, str]:
    lang_key = normalize_lang(lang)
    expected = LANG_CHANNEL[lang_key]
    resolved = normalize_channel(channel, lang_key) if channel else expected
    if resolved != expected:
        raise ValueError(
            f"language/channel mismatch: lang={lang_key} expects {expected}, got {resolved}"
        )
    return {
        "lang": lang_key,
        "channel": resolved,
        "handle": resolved.lstrip("@"),
        "upload_post_user": _env("UPLOAD_POST_USER_EN" if lang_key == "en" else "UPLOAD_POST_USER_ES")
        or resolved.lstrip("@"),
    }


def configured_adapters() -> dict[str, bool]:
    return {
        "upload_post": bool(_env("UPLOAD_POST_API_KEY")),
        "tiktok_direct": bool(_env("TIKTOK_ACCESS_TOKEN")),
        "instagram_direct": bool(_env("IG_ACCESS_TOKEN")),
    }


def _read_bytes(path: str | Path | None) -> bytes | None:
    if not path:
        return None
    target = Path(path)
    if not target.exists() or not target.is_file():
        return None
    return target.read_bytes()


def _multipart(fields: list[tuple[str, str]], files: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    boundary = "----m930pub" + os.urandom(8).hex()
    chunks: list[bytes] = []
    for name, value in fields:
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n"
            ).encode("utf-8")
        )
    for name, filename, data, content_type in files:
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
            + data
            + b"\r\n"
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), boundary


def _http_json(url: str, *, data: bytes, headers: dict[str, str], timeout: int = 120) -> dict[str, Any]:
    req = urllib.request.Request(url, data=data, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {raw[:500]}") from exc
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {"raw": raw}
    return payload if isinstance(payload, dict) else {"raw": payload}


def publish_upload_post(
    *,
    video_path: Path,
    cover_path: Path | None,
    caption: str,
    route: dict[str, str],
) -> dict[str, Any]:
    api_key = _env("UPLOAD_POST_API_KEY")
    video = _read_bytes(video_path)
    if not video:
        raise FileNotFoundError(f"video not found: {video_path}")
    fields = [
        ("user", route["upload_post_user"]),
        ("platform[]", "tiktok"),
        ("platform[]", "instagram"),
        ("title", caption[:2200]),
        ("tiktok_title", caption[:2200]),
        ("instagram_description", caption[:2200]),
        ("media_type", "REELS"),
        ("async_upload", "true"),
    ]
    files = [("video", video_path.name, video, "video/mp4")]
    cover = _read_bytes(cover_path) if cover_path else None
    if cover and cover_path is not None:
        files.append(("cover_image", cover_path.name, cover, "image/png"))
    body, boundary = _multipart(fields, files)
    payload = _http_json(
        UPLOAD_POST_URL,
        data=body,
        headers={
            "Authorization": f"Apikey {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    return {"adapter": "upload_post", "ok": True, "response": payload}


def publish_tiktok_direct(*, video_path: Path, caption: str) -> dict[str, Any]:
    token = _env("TIKTOK_ACCESS_TOKEN")
    size = video_path.stat().st_size if video_path.exists() else 0
    if size <= 0:
        raise FileNotFoundError(f"video not found: {video_path}")
    body = json.dumps({
        "post_info": {
            "title": caption[:2200],
            "privacy_level": "PUBLIC_TO_EVERYONE",
            "disable_duet": False,
            "disable_comment": False,
            "disable_stitch": False,
        },
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": size,
            "chunk_size": size,
            "total_chunk_count": 1,
        },
    }).encode("utf-8")
    payload = _http_json(
        TIKTOK_INIT_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        timeout=45,
    )
    return {"adapter": "tiktok_direct", "ok": True, "response": payload, "note": "init only; chunk upload is adapter-owned"}


def publish_instagram_direct(*, video_url: str, caption: str, cover_url: str | None = None) -> dict[str, Any]:
    token = _env("IG_ACCESS_TOKEN")
    ig_user = _env("IG_USER_ID")
    if not ig_user:
        return {
            "adapter": "instagram_direct",
            "ok": False,
            "skipped": True,
            "reason": "IG_USER_ID missing",
        }
    if not video_url:
        return {
            "adapter": "instagram_direct",
            "ok": False,
            "skipped": True,
            "reason": "Instagram Graph API needs a public video URL (IG_VIDEO_URL)",
        }
    params = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption[:2200],
        "access_token": token,
    }
    if cover_url:
        params["cover_url"] = cover_url
    body = urllib.parse.urlencode(params).encode("utf-8")
    payload = _http_json(
        f"{IG_GRAPH_ROOT}/{ig_user}/media",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=60,
    )
    return {"adapter": "instagram_direct", "ok": True, "response": payload}


def publish_short(
    video_path: str | Path,
    cover_path: str | Path | None = None,
    caption: str = "",
    lang: str = "es",
    channel: str | None = None,
    *,
    dry_run: bool = False,
    platforms: tuple[str, ...] = ("tiktok", "instagram"),
) -> dict[str, Any]:
    route = resolve_route(lang, channel)
    video = Path(video_path)
    cover = Path(cover_path) if cover_path else None
    adapters = configured_adapters()
    plan = {
        "video_path": str(video),
        "cover_path": str(cover) if cover else "",
        "caption": caption,
        "lang": route["lang"],
        "channel": route["channel"],
        "platforms": list(platforms),
        "adapters": adapters,
        "dry_run": bool(dry_run),
    }
    if dry_run:
        plan["status"] = "dry_run"
        plan["results"] = []
        return plan

    results: list[dict[str, Any]] = []
    if adapters["upload_post"]:
        try:
            results.append(
                publish_upload_post(
                    video_path=video,
                    cover_path=cover,
                    caption=caption,
                    route=route,
                )
            )
            plan["status"] = "published"
            plan["results"] = results
            return plan
        except Exception as exc:
            results.append({"adapter": "upload_post", "ok": False, "error": str(exc)})

    if "tiktok" in platforms:
        if adapters["tiktok_direct"]:
            try:
                results.append(publish_tiktok_direct(video_path=video, caption=caption))
            except Exception as exc:
                results.append({"adapter": "tiktok_direct", "ok": False, "error": str(exc)})
        else:
            results.append({
                "adapter": "tiktok",
                "ok": False,
                "skipped": True,
                "reason": "TIKTOK_ACCESS_TOKEN and UPLOAD_POST_API_KEY not configured",
            })

    if "instagram" in platforms:
        if adapters["instagram_direct"]:
            try:
                results.append(
                    publish_instagram_direct(
                        video_url=_env("IG_VIDEO_URL"),
                        caption=caption,
                        cover_url=_env("IG_COVER_URL") or None,
                    )
                )
            except Exception as exc:
                results.append({"adapter": "instagram_direct", "ok": False, "error": str(exc)})
        else:
            results.append({
                "adapter": "instagram",
                "ok": False,
                "skipped": True,
                "reason": "IG_ACCESS_TOKEN and UPLOAD_POST_API_KEY not configured",
            })

    published = any(item.get("ok") for item in results)
    skipped = results and all(item.get("skipped") for item in results)
    if published:
        plan["status"] = "published"
    elif skipped or not any(adapters.values()):
        plan["status"] = "noop"
        plan["reason"] = "optional API keys are not configured"
    else:
        plan["status"] = "error"
    plan["results"] = results
    return plan


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cross-post a Mercado 930 Short to TikTok and Instagram Reels")
    parser.add_argument("--video", required=True, help="Path to the rendered MP4")
    parser.add_argument("--cover", default="", help="Optional cover image")
    parser.add_argument("--caption", default="", help="Caption text")
    parser.add_argument("--caption-file", default="", help="Read caption from a file")
    parser.add_argument("--lang", default="es", choices=("es", "en"))
    parser.add_argument("--channel", default="", help="@mercado930 or @andrewtradesdaily")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    caption = args.caption
    if args.caption_file:
        caption = Path(args.caption_file).read_text(encoding="utf-8")
    report = publish_short(
        video_path=args.video,
        cover_path=args.cover or None,
        caption=caption,
        lang=args.lang,
        channel=args.channel or None,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report.get("status") in ("published", "dry_run", "noop"):
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
