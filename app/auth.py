"""Authentication: API keys, browser sessions and admin checks.

Shared by app.main and app.withdrawals so both use the exact same rules.
"""
import os, secrets, time

from app import security
from app.db import execute, one, now

SESSION_COOKIE = "tollbit_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30


def user_by_api_key(key):
    key = (key or "").strip()
    if not key.startswith(security.API_PREFIX) or len(key) > 100:
        return None
    return one("SELECT * FROM users WHERE api_key_hash = ?", (security.digest(key),))


def bearer_user(request):
    auth = request.headers.get("authorization", "")
    if auth[:7].lower() == "bearer ":
        return user_by_api_key(auth[7:])
    return None


def create_session(user_id):
    token = secrets.token_urlsafe(32)
    expires = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + SESSION_TTL_SECONDS))
    execute("INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?,?,?,?)",
            (security.digest(token), user_id, expires, now()))
    return token


def delete_session(token):
    if token:
        execute("DELETE FROM sessions WHERE token = ?", (security.digest(token),))


def delete_user_sessions(user_id):
    execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def session_user(request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token or len(token) > 200:
        return None
    row = one("SELECT * FROM sessions WHERE token = ?", (security.digest(token),))
    if not row:
        return None
    if row["expires_at"] < now():
        execute("DELETE FROM sessions WHERE token = ?", (row["token"],))
        return None
    return one("SELECT * FROM users WHERE id = ?", (row["user_id"],))


def current_user(request):
    """API key wins when both are present (API-first behaviour)."""
    return bearer_user(request) or session_user(request)


def admin_emails():
    return {e.strip().lower() for e in os.environ.get("TOLLBIT_ADMIN_EMAILS", "").split(",") if e.strip()}


def is_admin(user):
    if not user:
        return False
    return bool(user["is_admin"]) or (user["email"] or "").lower() in admin_emails()


def rotate_api_key(user_id):
    """Issue a new API key (the old one stops working at once). The full key
    is returned exactly once; only its digest and a hint are stored."""
    key = security.new_api_key()
    execute("UPDATE users SET api_key_hash = ?, api_key_hint = ? WHERE id = ?",
            (security.digest(key), security.key_hint(key), user_id))
    return key
