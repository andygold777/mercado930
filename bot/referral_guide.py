#!/usr/bin/env python3
"""Guía gratuita de Mercado 930 desbloqueada con una invitación al canal."""
from __future__ import annotations

import json
import secrets
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
PDF_PATH = HERE / "assets" / "guia_5_reglas_zuri.pdf"
CHANNEL = "@mercado930"
CHANNEL_ID = -1005729088599
CHANNEL_URL = "https://t.me/mercado930"
BOT_URL = "https://t.me/mercado930_bot"
GUIDE_CALLBACK = "guia_gratis"
STATUS_CALLBACK = "guia_estado"
MAX_ATTEMPTS = 3

CAPTION = (
    "¡Desbloqueaste tu guía! Aquí tienes «Las 5 reglas de Coach Zuri para la apertura de las 9:30 NY».\n\n"
    "Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti.\n"
    "Solo educativo."
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _wf():
    import welcome_funnel
    return welcome_funnel


@contextmanager
def db(path=None):
    p = Path(path) if path else _wf().resolve_events_db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS referral_links (
                user_id INTEGER PRIMARY KEY,
                invite_link TEXT UNIQUE,
                invite_name TEXT NOT NULL,
                fallback_code TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                delivery_status TEXT NOT NULL DEFAULT 'locked',
                delivery_attempts INTEGER NOT NULL DEFAULT 0,
                delivered_at TEXT,
                last_error TEXT
            );
            CREATE TABLE IF NOT EXISTS referrals (
                joined_user_id INTEGER PRIMARY KEY,
                referrer_user_id INTEGER NOT NULL,
                invite_link TEXT,
                source TEXT NOT NULL,
                joined_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals(referrer_user_id);
            CREATE TABLE IF NOT EXISTS referral_channel_members (
                user_id INTEGER PRIMARY KEY,
                first_seen_at TEXT NOT NULL,
                is_member INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS referral_pending (
                friend_user_id INTEGER PRIMARY KEY,
                referrer_user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        with conn:
            yield conn
    finally:
        conn.close()


def safe_error(exc: Exception, token: str | None = None) -> str:
    text = f"{type(exc).__name__}: {exc}"
    tok = token or _wf().bot_token()
    if tok:
        text = text.replace(tok, "[oculto]")
    return text[:300]


def api(method: str, payload: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    return _wf().telegram_api(method, payload, token=token)


def send(chat_id: int, text: str, markup: dict | None = None, token: str | None = None):
    payload: dict[str, Any] = {"text": text}
    if markup:
        payload["reply_markup"] = markup
    return _wf().send_payload(chat_id, payload, token=token)


def send_document(chat_id: int, token: str | None = None) -> dict[str, Any]:
    wf = _wf()
    tok = (token or wf.bot_token()).strip()
    if not tok:
        raise RuntimeError(f"{wf.TOKEN_ENV} is not set")
    boundary = "----Mercado930" + uuid.uuid4().hex
    fields = {
        "chat_id": str(chat_id),
        "caption": CAPTION,
        "reply_markup": json.dumps({"inline_keyboard": [[
            {"text": "Empezar con Coach Zuri en 3 pasos", "url": "https://andygold777.github.io/mercado930/empieza/"}
        ]]}, ensure_ascii=False),
    }
    body = bytearray()
    for key, value in fields.items():
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode())
    body.extend(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; "
        "filename=\"Mercado930_5_reglas_Coach_Zuri.pdf\"\r\nContent-Type: application/pdf\r\n\r\n".encode()
    )
    body.extend(PDF_PATH.read_bytes())
    body.extend(f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"{wf.API_ROOT}/bot{tok}/sendDocument",
        data=bytes(body),
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"Telegram sendDocument failed ({exc.code}): {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Telegram sendDocument connection error: {type(exc.reason).__name__}") from None
    if not data.get("ok"):
        raise RuntimeError("Telegram sendDocument error")
    return data


def admin_permissions(token: str | None = None) -> dict[str, Any]:
    me = api("getMe", {}, token)["result"]
    return api("getChatMember", {"chat_id": CHANNEL, "user_id": me["id"]}, token)["result"]


def get_link(user_id: int):
    with db() as c:
        row = c.execute("SELECT * FROM referral_links WHERE user_id=?", (user_id,)).fetchone()
        return dict(row) if row else None


def ensure_link(user_id: int, token: str | None = None) -> dict[str, Any]:
    with db() as c:
        c.execute(
            "INSERT OR IGNORE INTO referral_links(user_id,invite_name,fallback_code,created_at) VALUES(?,?,?,?)",
            (user_id, f"ref_{user_id}"[:32], secrets.token_urlsafe(9), now()),
        )
    row = get_link(user_id)
    assert row is not None
    if row["invite_link"]:
        return row
    try:
        perms = admin_permissions(token)
        if perms.get("status") not in ("administrator", "creator") or (
            perms.get("status") == "administrator" and not perms.get("can_invite_users")
        ):
            raise RuntimeError("El bot no tiene permiso para crear invitaciones al canal")
        result = api("createChatInviteLink", {"chat_id": CHANNEL, "name": row["invite_name"]}, token)["result"]
        link = result["invite_link"]
        with db() as c:
            c.execute("UPDATE referral_links SET invite_link=? WHERE user_id=?", (link, user_id))
    except Exception as exc:
        print(f"referral link error: {safe_error(exc, token)}", file=sys.stderr)
    return get_link(user_id) or row


def share_url(link: str) -> str:
    return "https://t.me/share/url?" + urllib.parse.urlencode({
        "url": link,
        "text": "Te invito a Mercado 930 para aprender las reglas de Coach Zuri para la apertura de las 9:30 NY.",
    })


def referral_count(user_id: int) -> int:
    with db() as c:
        return int(c.execute("SELECT COUNT(*) FROM referrals WHERE referrer_user_id=?", (user_id,)).fetchone()[0])


def deliver(user_id: int, token: str | None = None, *, manual: bool = False) -> bool:
    """Send once automatically. A manual resend only follows an explicit user request."""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM referral_links WHERE user_id=?", (user_id,)).fetchone()
        count = c.execute("SELECT COUNT(*) FROM referrals WHERE referrer_user_id=?", (user_id,)).fetchone()[0]
        if not row or count < 1 or row["delivery_status"] == "sending":
            return False
        if not manual:
            if row["delivery_status"] not in ("locked", "pending", "failed"):
                return False
            if row["delivery_attempts"] >= MAX_ATTEMPTS:
                return False
        c.execute(
            "UPDATE referral_links SET delivery_status='sending', delivery_attempts=delivery_attempts+1 WHERE user_id=?",
            (user_id,),
        )
    try:
        send_document(user_id, token)
    except Exception as exc:
        err = safe_error(exc, token)
        status = "blocked" if "(403)" in err else "failed"
        with db() as c:
            c.execute("UPDATE referral_links SET delivery_status=?, last_error=? WHERE user_id=?", (status, err, user_id))
        print(f"referral delivery error: {err}", file=sys.stderr)
        return False
    with db() as c:
        c.execute(
            "UPDATE referral_links SET delivery_status='sent', delivered_at=?, last_error=NULL WHERE user_id=?",
            (now(), user_id),
        )
    return True


def retry_pending(token: str | None = None) -> int:
    with db() as c:
        rows = c.execute(
            "SELECT user_id FROM referral_links WHERE delivery_status IN ('pending','failed') AND delivery_attempts < ?",
            (MAX_ATTEMPTS,),
        ).fetchall()
    return sum(1 for r in rows if deliver(int(r["user_id"]), token))


def is_member(member: dict[str, Any]) -> bool:
    status = member.get("status")
    if status in ("creator", "administrator", "member"):
        return True
    return status == "restricted" and bool(member.get("is_member"))


def process_chat_member(change: dict[str, Any], token: str | None = None) -> dict[str, Any]:
    chat = change.get("chat") or {}
    if chat.get("id") != CHANNEL_ID and str(chat.get("username") or "").lower() != CHANNEL[1:].lower():
        return {"kind": "ignored"}
    old = change.get("old_chat_member") or {}
    new = change.get("new_chat_member") or {}
    user = new.get("user") or {}
    joined = user.get("id")
    if not isinstance(joined, int):
        return {"kind": "ignored"}

    currently = is_member(new)
    just_joined = currently and not is_member(old)
    referrer = None

    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        seen = c.execute("SELECT 1 FROM referral_channel_members WHERE user_id=?", (joined,)).fetchone()
        c.execute(
            """INSERT INTO referral_channel_members(user_id,first_seen_at,is_member) VALUES(?,?,?)
               ON CONFLICT(user_id) DO UPDATE SET is_member=excluded.is_member""",
            (joined, now(), int(currently)),
        )
        if just_joined and not seen and not user.get("is_bot"):
            invite = change.get("invite_link") or {}
            source = "invite_link"
            if invite.get("invite_link"):
                row = c.execute(
                    "SELECT user_id FROM referral_links WHERE invite_link=?", (invite["invite_link"],)
                ).fetchone()
                if row:
                    referrer = int(row["user_id"])
            else:
                # Fallback: the new member first opened a referrer's bot link, then joined publicly.
                row = c.execute(
                    "SELECT referrer_user_id FROM referral_pending WHERE friend_user_id=?", (joined,)
                ).fetchone()
                if row:
                    referrer = int(row["referrer_user_id"])
                    source = "bot_fallback"
            if referrer == joined:
                referrer = None
            if referrer is not None:
                cur = c.execute(
                    "INSERT OR IGNORE INTO referrals(joined_user_id,referrer_user_id,invite_link,source,joined_at) VALUES(?,?,?,?,?)",
                    (joined, referrer, invite.get("invite_link"), source, now()),
                )
                if cur.rowcount:
                    c.execute(
                        "UPDATE referral_links SET delivery_status='pending' WHERE user_id=? AND delivery_status='locked'",
                        (referrer,),
                    )
                else:
                    referrer = None
        if just_joined:
            c.execute("DELETE FROM referral_pending WHERE friend_user_id=?", (joined,))

    sent = deliver(referrer, token) if referrer is not None else False
    return {"kind": "chat_member", "joined": just_joined, "referrer": referrer, "sent": sent}


def show_guide(user_id: int, token: str | None = None) -> dict[str, Any]:
    count = referral_count(user_id)
    if count >= 1:
        sent = deliver(user_id, token, manual=True)
        if not sent:
            send(user_id, "Tu guía ya está desbloqueada, pero no pude enviarla ahora. Inténtalo de nuevo en unos minutos con /guia.", token=token)
        return {"kind": "guia", "chat_id": user_id, "sent": sent}

    row = ensure_link(user_id, token)
    link = row.get("invite_link")
    fallback = f"{BOT_URL}?start=ref_{row['fallback_code']}"
    primary = link or fallback
    text = (
        "Guía gratis: las 5 reglas de Coach Zuri para la apertura de las 9:30 NY\n\n"
        "Invita a 1 persona nueva al canal @mercado930 con tu enlace personal. "
        "Cuando se una, te envío la guía aquí automáticamente.\n\n"
        f"Tu enlace: {primary}\n\n"
        "Consulta tu avance con /mireferido.\n"
        "Solo educativo."
    )
    if not link:
        text = (
            "Guía gratis: las 5 reglas de Coach Zuri para la apertura de las 9:30 NY\n\n"
            "Este es tu enlace alternativo. Compártelo con 1 persona nueva: cuando lo abra y se una al canal "
            "@mercado930, te envío la guía aquí automáticamente.\n\n"
            f"Tu enlace: {primary}\n\n"
            "Consulta tu avance con /mireferido.\nSolo educativo."
        )
    buttons = [
        [{"text": "Compartir mi invitación", "url": share_url(primary)}],
        [{"text": "Entrar a @mercado930", "url": CHANNEL_URL}],
        [{"text": "Ver mi avance", "callback_data": STATUS_CALLBACK}],
    ]
    send(user_id, text, {"inline_keyboard": buttons}, token)
    return {"kind": "guia", "chat_id": user_id, "sent": False}


def show_status(user_id: int, token: str | None = None) -> dict[str, Any]:
    count = referral_count(user_id)
    row = get_link(user_id)
    if count >= 1:
        if row and row["delivery_status"] != "sent":
            # Retry a previously failed delivery, responding with the document itself.
            if deliver(user_id, token, manual=True):
                return {"kind": "mireferido", "chat_id": user_id, "count": count}
            send(user_id, f"Personas nuevas invitadas: {count}. Tu guía está desbloqueada. Escribe /guia para recibirla.", token=token)
        else:
            send(
                user_id,
                f"Personas nuevas invitadas: {count}.\nTu guía está desbloqueada y ya te la envié. "
                "Si quieres recibirla de nuevo, escribe /guia.",
                {"inline_keyboard": [[{"text": "Recibir mi guía", "callback_data": GUIDE_CALLBACK}]]},
                token,
            )
    else:
        send(
            user_id,
            "Personas nuevas invitadas: 0.\nTe falta 1 invitación para desbloquear la guía gratis: "
            "las 5 reglas de Coach Zuri para la apertura de las 9:30 NY.",
            {"inline_keyboard": [[{"text": "Obtener mi enlace de invitación", "callback_data": GUIDE_CALLBACK}]]},
            token,
        )
    return {"kind": "mireferido", "chat_id": user_id, "count": count}


def register_fallback(friend_id: int, code: str, token: str | None = None) -> bool:
    with db() as c:
        row = c.execute("SELECT user_id FROM referral_links WHERE fallback_code=?", (code,)).fetchone()
        if not row or int(row["user_id"]) == friend_id:
            return False
        if c.execute("SELECT 1 FROM referral_channel_members WHERE user_id=?", (friend_id,)).fetchone():
            return False
        referrer = int(row["user_id"])
    try:
        member = api("getChatMember", {"chat_id": CHANNEL, "user_id": friend_id}, token)["result"]
        if is_member(member):
            return False
    except Exception as exc:
        print(f"referral membership check error: {safe_error(exc, token)}", file=sys.stderr)
        return False
    with db() as c:
        c.execute(
            "INSERT OR IGNORE INTO referral_pending(friend_user_id,referrer_user_id,created_at) VALUES(?,?,?)",
            (friend_id, referrer, now()),
        )
    return True


def handle(update: dict[str, Any], token: str | None = None, dry_run: bool = False):
    """Return None when this update is unrelated to the referral guide."""
    if not isinstance(update, dict):
        return None
    if isinstance(update.get("chat_member"), dict):
        if dry_run:
            return {"kind": "chat_member"}
        return process_chat_member(update["chat_member"], token)

    action = None
    user: dict[str, Any] = {}
    chat: dict[str, Any] = {}
    callback = update.get("callback_query")
    if isinstance(callback, dict):
        data = callback.get("data")
        if data not in (GUIDE_CALLBACK, STATUS_CALLBACK):
            return None
        action = "guia" if data == GUIDE_CALLBACK else "mireferido"
        user = callback.get("from") or {}
        chat = (callback.get("message") or {}).get("chat") or {}
    else:
        message = update.get("message")
        if not isinstance(message, dict):
            return None
        parts = str(message.get("text") or "").strip().split()
        if not parts:
            return None
        command = parts[0].lower()
        if "@" in command:
            command, target = command.split("@", 1)
            if target != "mercado930_bot":
                return None
        arg = parts[1] if len(parts) > 1 else ""
        user = message.get("from") or {}
        chat = message.get("chat") or {}
        if command == "/guia" or (command == "/start" and arg.lower() == "guia"):
            action = "guia"
        elif command == "/mireferido":
            action = "mireferido"
        elif command == "/start" and arg.startswith("ref_"):
            if dry_run:
                return {"kind": "referral_start"}
            uid = user.get("id")
            if chat.get("type") == "private" and isinstance(uid, int) and not user.get("is_bot"):
                try:
                    register_fallback(uid, arg[4:], token)
                except Exception as exc:
                    print(f"referral fallback error: {safe_error(exc, token)}", file=sys.stderr)
                wf = _wf()
                wf.schedule_start_followup(uid, chat_type="private")
                payload = wf.build_step("step_1")
                payload["reply_markup"]["inline_keyboard"].insert(
                    0, [{"text": "Entrar a @mercado930", "url": CHANNEL_URL}]
                )
                payload["text"] = "Te invitaron a Mercado 930. Entra al canal @mercado930 para seguir las lecciones diarias.\n\n" + payload["text"]
                wf.send_payload(uid, payload, token=token)
                return {"kind": "referral_start", "chat_id": uid}
            return {"kind": "ignored"}
        else:
            return None

    uid = user.get("id")
    if dry_run:
        return {"kind": action, "chat_id": uid}
    if isinstance(callback, dict) and callback.get("id"):
        try:
            api("answerCallbackQuery", {"callback_query_id": callback["id"]}, token)
        except Exception:
            pass
    if not isinstance(uid, int) or user.get("is_bot"):
        return {"kind": "ignored"}
    if chat.get("type") != "private":
        target = chat.get("id")
        if isinstance(callback, dict):
            # A channel callback cannot assume the user has opened a private chat.
            target = uid
        if target is not None and not isinstance(callback, dict):
            send(target, "Abre el chat privado para pedir tu guía.", {
                "inline_keyboard": [[{"text": "Pedir la guía gratis", "url": f"{BOT_URL}?start=guia"}]]
            }, token)
        return {"kind": "ignored"}
    try:
        return show_guide(uid, token) if action == "guia" else show_status(uid, token)
    except Exception as exc:
        print(f"referral error: {safe_error(exc, token)}", file=sys.stderr)
        send(uid, "No pude completar tu solicitud ahora. Inténtalo de nuevo en unos minutos con /guia.", token=token)
        return {"kind": "referral_error", "chat_id": uid}
