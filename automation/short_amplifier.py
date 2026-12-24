#!/usr/bin/env python3
"""Instant Spanish amplification after a Mercado 930 YouTube Short publishes.

Posts the Short to @mercado930, writes a copy-ready X draft, and optionally
sends that draft as a private preview. Never auto-posts to X.

Usage:
  python3 automation/short_amplifier.py --dry-run --video-id tD_6vPI1fDo --title "..."
  python3 automation/short_amplifier.py --meta output/shorts/meta.json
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

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
BOT = REPO / "bot"
if str(BOT) not in sys.path:
    sys.path.insert(0, str(BOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import click_tracker as clicks  # noqa: E402

TOKEN_ENV = "MERCADO930_BOT_TOKEN"
CHANNEL = "@mercado930"
CALC_ES = "https://andygold777.github.io/mercado930/es/calculadora/"
DISCLAIMER = "Solo educativo."
X_LIMIT = 275
BANNED = ("guild", "quest", "raid", "gremio", "en bio", "$100 trading bot")


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def bot_token() -> str:
    return _env(TOKEN_ENV) or _env("TELEGRAM_BOT_TOKEN")


def _assert_clean_spanish(text: str) -> None:
    low = (text or "").lower()
    for bad in BANNED:
        if bad in low:
            raise ValueError(f"banned copy in amplifier: {bad}")
    if "educational only" in low:
        raise ValueError("English disclaimer leaked into Spanish copy")
    if "garantiz" in low and "no garantiza" not in low and "sin garantía" not in low:
        raise ValueError("profit-guarantee wording is not allowed")


def youtube_watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def amplifier_links(hook_id: str = "", video_id: str = "") -> dict[str, str]:
    return {
        "calc": clicks.tracked_url("calc_es", src="short_amp", hook_id=hook_id, video_id=video_id, utm_medium="short_amp"),
        "vg": clicks.tracked_url("vg", src="short_amp", hook_id=hook_id, video_id=video_id, utm_medium="short_amp"),
        "cm": clicks.tracked_url("cm", src="short_amp", hook_id=hook_id, video_id=video_id, utm_medium="short_amp"),
    }


def telegram_caption(title: str, video_id: str) -> str:
    clean_title = " ".join(str(title or "RECAP 9:30 NY").split())
    text = (
        f"RECAP 9:30 NY\n"
        f"{clean_title}\n\n"
        f"{youtube_watch_url(video_id)}\n\n"
        "Espera confirmación en SPX, NAS100 y US30. El riesgo se queda en 1%.\n"
        "Calculadora y mapa diario en el perfil.\n\n"
        f"{DISCLAIMER}"
    )
    _assert_clean_spanish(text)
    return text


def telegram_markup(hook_id: str = "", video_id: str = "") -> dict[str, Any]:
    links = amplifier_links(hook_id=hook_id, video_id=video_id)
    return {
        "inline_keyboard": [
            [{"text": "Calculadora 1%", "url": links["calc"]}],
            [{"text": "Vector Games", "url": links["vg"]}],
            [{"text": "Crucial Markets", "url": links["cm"]}],
        ]
    }


def telegram_payload(
    title: str,
    video_id: str,
    hook_id: str = "",
    chat_id: str = CHANNEL,
) -> dict[str, Any]:
    return {
        "chat_id": chat_id,
        "text": telegram_caption(title, video_id),
        "reply_markup": telegram_markup(hook_id=hook_id, video_id=video_id),
        "disable_web_page_preview": False,
    }


def build_x_post(title: str, video_id: str) -> str:
    watch = youtube_watch_url(video_id)
    calc = f"{CALC_ES}?utm_source=x&utm_medium=short_amp&utm_campaign=daily_short"
    core = (
        f"RECAP 9:30 NY. {title.strip()} "
        f"Confirmación SPX · NAS100 · US30. Riesgo 1%. "
        f"{watch} {calc} {DISCLAIMER}"
    )
    text = " ".join(core.split())
    if len(text) > X_LIMIT:
        budget = X_LIMIT - len(f"RECAP 9:30 NY.  {watch} {calc} {DISCLAIMER}") - 1
        short_title = title.strip()[: max(12, budget)].rstrip()
        text = " ".join(
            f"RECAP 9:30 NY. {short_title} {watch} {calc} {DISCLAIMER}".split()
        )
    if len(text) > X_LIMIT:
        text = text[: X_LIMIT - 1].rstrip() + "…"
    _assert_clean_spanish(text)
    if len(text) > X_LIMIT:
        raise RuntimeError("X draft exceeded 275 characters")
    return text


def write_x_draft(text: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "x_post_es.txt"
    path.write_text(text.strip() + "\n", encoding="utf-8")
    return path


def telegram_api(method: str, payload: dict[str, Any], token: str | None = None, opener=None) -> dict[str, Any]:
    tok = (token or bot_token()).strip()
    if not tok:
        raise RuntimeError(f"{TOKEN_ENV} is not set")
    url = f"https://api.telegram.org/bot{tok}/{method}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"Telegram {method} failed: {detail}") from exc
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} error: {data}")
    return data


def send_admin_preview(text: str, token: str | None = None, opener=None) -> dict[str, Any] | None:
    chat = _env("TELEGRAM_ADMIN_CHAT_ID")
    if not chat:
        return None
    preview = (
        "Vista previa X (no se publica sola):\n\n"
        f"{text}"
    )
    return telegram_api(
        "sendMessage",
        {
            "chat_id": chat,
            "text": preview,
            "disable_web_page_preview": True,
        },
        token=token,
        opener=opener,
    )


def amplify_short(
    *,
    video_id: str,
    title: str,
    hook_id: str = "",
    out_dir: str | Path | None = None,
    lang: str = "es",
    dry_run: bool = False,
    token: str | None = None,
    opener=None,
    chat_id: str = CHANNEL,
) -> dict[str, Any]:
    if lang != "es":
        return {"status": "skipped_lang", "lang": lang}
    vid = str(video_id or "").strip()
    if not vid:
        return {"status": "skipped_no_video"}
    caption = telegram_caption(title, vid)
    payload = telegram_payload(title, vid, hook_id=hook_id, chat_id=chat_id)
    x_post = build_x_post(title, vid)
    target_dir = Path(out_dir) if out_dir else (REPO / "output" / "shorts")
    x_path = write_x_draft(x_post, target_dir)
    report: dict[str, Any] = {
        "status": "dry_run" if dry_run else "ok",
        "video_id": vid,
        "telegram_payload": payload,
        "x_post": x_post,
        "x_post_path": str(x_path),
        "x_chars": len(x_post),
        "auto_post_x": False,
        "dry_run": bool(dry_run),
    }
    if dry_run:
        return report
    tok = (token or bot_token()).strip()
    if tok:
        try:
            telegram_api("sendMessage", payload, token=tok, opener=opener)
            report["telegram"] = "sent"
        except Exception as exc:
            report["telegram"] = f"error: {exc}"
        try:
            preview = send_admin_preview(x_post, token=tok, opener=opener)
            report["admin_preview"] = "sent" if preview else "skipped"
        except Exception as exc:
            report["admin_preview"] = f"error: {exc}"
    else:
        report["telegram"] = "skipped_no_token"
        report["admin_preview"] = "skipped_no_token"
    report["status"] = "ok"
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Amplify a published Mercado 930 Short")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--meta", default=None)
    parser.add_argument("--video-id", default=None)
    parser.add_argument("--title", default="RECAP 9:30 NY")
    parser.add_argument("--hook-id", default="")
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--lang", default="es")
    parser.add_argument("--chat-id", default=CHANNEL)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    video_id = args.video_id or ""
    title = args.title
    hook_id = args.hook_id
    out_dir = args.out_dir
    lang = args.lang
    if args.meta:
        meta = json.loads(Path(args.meta).read_text(encoding="utf-8"))
        video_id = video_id or str(meta.get("youtube_id") or meta.get("video_id") or "")
        snippet = meta.get("youtube_snippet") if isinstance(meta.get("youtube_snippet"), dict) else {}
        title = str(meta.get("youtube_title") or snippet.get("title") or title)
        hook_id = hook_id or str(meta.get("hook_id") or "")
        lang = str(meta.get("lang") or lang)
        if not out_dir:
            out_dir = str(Path(args.meta).resolve().parent)
    report = amplify_short(
        video_id=video_id,
        title=title,
        hook_id=hook_id,
        out_dir=out_dir,
        lang=lang,
        dry_run=args.dry_run,
        chat_id=args.chat_id,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("status") in {"ok", "dry_run", "skipped_lang", "skipped_no_video"} else 1


if __name__ == "__main__":
    sys.exit(main())
