#!/usr/bin/env python3
"""Helper to re-authorize YouTube OAuth refresh tokens with yt-analytics.readonly.

Produces a one-click Google OAuth consent URL and can catch the redirect on
localhost:8085 (or exchange a copy-pasted ?code=...) and save the refresh token
directly into GitHub Actions secrets without printing the token.

Usage:
  # 1. Print one-click consent URL for Mercado 930 (ES) or Andrew Trades Daily (EN):
  YT_CLIENT_ID=... python3 automation/youtube_oauth_reauth.py --channel es --print-url
  YT_CLIENT_ID=... python3 automation/youtube_oauth_reauth.py --channel en --print-url

  # 2. Local callback catcher + save directly to GitHub secret:
  YT_CLIENT_ID=... YT_CLIENT_SECRET=... python3 automation/youtube_oauth_reauth.py --channel es --listen --save-gh-secret

  # 3. Copy-paste code exchange:
  YT_CLIENT_ID=... YT_CLIENT_SECRET=... python3 automation/youtube_oauth_reauth.py --channel es --exchange-code "4/0..." --save-gh-secret
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DEFAULT_REDIRECT_URI = "http://localhost:8085/"
DEFAULT_REPO = "andygold777/mercado930"

CHANNEL_CONFIG: dict[str, dict[str, Any]] = {
    "es": {
        "name": "Mercado 930 (ES)",
        "secret_name": "YT_REFRESH_TOKEN",
        "scopes": [
            "https://www.googleapis.com/auth/youtube.force-ssl",
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/yt-analytics.readonly",
        ],
    },
    "en": {
        "name": "Andrew Trades Daily (EN)",
        "secret_name": "YT_EN_REFRESH_TOKEN",
        "scopes": [
            "https://www.googleapis.com/auth/youtube.force-ssl",
            "https://www.googleapis.com/auth/youtube.readonly",
            "https://www.googleapis.com/auth/yt-analytics.readonly",
        ],
    },
}


def build_consent_url(
    client_id: str,
    channel: str = "es",
    redirect_uri: str = DEFAULT_REDIRECT_URI,
) -> str:
    cfg = CHANNEL_CONFIG[channel]
    params = {
        "client_id": client_id.strip(),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(cfg["scopes"]),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    return f"{AUTH_URL}?{urllib.parse.urlencode(params)}"


def exchange_code(
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str = DEFAULT_REDIRECT_URI,
) -> dict[str, Any]:
    payload = urllib.parse.urlencode(
        {
            "code": code.strip(),
            "client_id": client_id.strip(),
            "client_secret": client_secret.strip(),
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        TOKEN_URL,
        data=payload,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def save_github_secret(secret_name: str, secret_value: str, repo: str = DEFAULT_REPO) -> None:
    proc = subprocess.run(
        ["gh", "secret", "set", secret_name, "-R", repo],
        input=secret_value,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gh secret set {secret_name} failed: {proc.stderr.strip()}")


def wait_for_local_code(port: int = 8085) -> str:
    captured: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if "code" in qs:
                captured["code"] = qs["code"][0]
                body = b"<h1>OK! Authorization code received. You can close this tab.</h1>"
                self.send_response(200)
            else:
                captured["error"] = qs.get("error", ["missing_code"])[0]
                body = b"<h1>Missing code. Check terminal.</h1>"
                self.send_response(400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    try:
        server.handle_request()
    finally:
        server.server_close()
    if "code" not in captured:
        raise RuntimeError(f"OAuth callback error: {captured.get('error', 'unknown')}")
    return captured["code"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YouTube OAuth re-auth helper (read-only analytics scope)")
    parser.add_argument("--channel", choices=["es", "en"], default="es")
    parser.add_argument("--client-id", default=os.environ.get("YT_CLIENT_ID", ""))
    parser.add_argument("--client-secret", default=os.environ.get("YT_CLIENT_SECRET", ""))
    parser.add_argument("--redirect-uri", default=DEFAULT_REDIRECT_URI)
    parser.add_argument("--print-url", action="store_true")
    parser.add_argument("--listen", action="store_true")
    parser.add_argument("--exchange-code", default="")
    parser.add_argument("--save-gh-secret", action="store_true")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    args = parser.parse_args(argv)

    cfg = CHANNEL_CONFIG[args.channel]
    if not args.client_id.strip():
        print("ERROR: pass --client-id or set YT_CLIENT_ID", file=sys.stderr)
        return 1

    url = build_consent_url(args.client_id, channel=args.channel, redirect_uri=args.redirect_uri)
    if args.print_url or (not args.listen and not args.exchange_code):
        print(f"Channel: {cfg['name']} -> GitHub secret: {cfg['secret_name']}")
        print("Scopes:", ", ".join(cfg["scopes"]))
        print("Consent URL:")
        print(url)
        if not args.listen and not args.exchange_code:
            return 0

    if not args.client_secret.strip():
        print("ERROR: pass --client-secret or set YT_CLIENT_SECRET to exchange code", file=sys.stderr)
        return 1

    code = args.exchange_code.strip()
    if args.listen:
        parsed = urllib.parse.urlparse(args.redirect_uri)
        port = parsed.port or 8085
        print(f"Open this URL in your browser (sign into the Google account for {cfg['name']}):")
        print(url)
        print(f"Waiting for OAuth callback on http://127.0.0.1:{port}/ ...")
        code = wait_for_local_code(port)

    token_data = exchange_code(code, args.client_id, args.client_secret, args.redirect_uri)
    refresh_token = str(token_data.get("refresh_token") or "").strip()
    if not refresh_token:
        print("ERROR: Google did not return a refresh_token (ensure prompt=consent & access_type=offline).", file=sys.stderr)
        return 1

    granted_scopes = str(token_data.get("scope") or "").split()
    print("Granted scopes:", granted_scopes)
    if args.save_gh_secret:
        save_github_secret(cfg["secret_name"], refresh_token, repo=args.repo)
        print(f"Saved new refresh token to GitHub secret {cfg['secret_name']} in {args.repo}.")
    else:
        print("Token obtained successfully. Re-run with --save-gh-secret to store it in GitHub Actions secrets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
