"""Minimal OAuth 1.0a signer (HMAC-SHA1) using only the Python stdlib."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
import urllib.parse


def percent_encode(value: str) -> str:
    return urllib.parse.quote(str(value), safe="~-._")


def oauth1_header(
    method: str,
    url: str,
    consumer_key: str,
    consumer_secret: str,
    token: str,
    token_secret: str,
    extra_params: dict | None = None,
    nonce: str | None = None,
    timestamp: str | None = None,
) -> str:
    """Return an Authorization header value for OAuth 1.0a.

    JSON bodies and multipart file fields are not included in the signature
    base string, matching X media upload + API v2 tweet creation.
    Query-string parameters on `url` *are* included.
    """
    parsed = urllib.parse.urlparse(url)
    base_url = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
    oauth = {
        "oauth_consumer_key": consumer_key,
        "oauth_nonce": nonce or secrets.token_hex(16),
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": timestamp or str(int(time.time())),
        "oauth_token": token,
        "oauth_version": "1.0",
    }
    sign_params = {}
    sign_params.update(query)
    if extra_params:
        sign_params.update({k: str(v) for k, v in extra_params.items()})
    sign_params.update(oauth)

    encoded = [
        (percent_encode(k), percent_encode(v))
        for k, v in sign_params.items()
    ]
    encoded.sort()
    param_str = "&".join(f"{k}={v}" for k, v in encoded)
    base = "&".join([
        method.upper(),
        percent_encode(base_url),
        percent_encode(param_str),
    ])
    signing_key = f"{percent_encode(consumer_secret)}&{percent_encode(token_secret)}"
    digest = hmac.new(signing_key.encode("utf-8"), base.encode("utf-8"), hashlib.sha1).digest()
    oauth["oauth_signature"] = base64.b64encode(digest).decode("ascii")

    parts = ", ".join(
        f'{percent_encode(k)}="{percent_encode(v)}"'
        for k, v in sorted(oauth.items())
    )
    return "OAuth " + parts
