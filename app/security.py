"""Password hashing, API keys and other secrets.

Secrets that grant access (API keys, session tokens) are stored only as
SHA-256 digests: a copy of the database alone cannot be used to log in or to
spend anyone's credits.
"""
import hashlib, hmac, secrets

API_PREFIX = "tb_live_"
PBKDF2_ROUNDS = 200_000
MAX_PASSWORD_LEN = 256      # PBKDF2 cost grows with input size: cap it


def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS)
    return salt + "$" + dk.hex()


def verify_password(pw, stored):
    if not pw or len(pw) > MAX_PASSWORD_LEN:
        return False
    try:
        salt, digest = stored.split("$", 1)
    except Exception:
        return False
    return hmac.compare_digest(hash_password(pw, salt).split("$", 1)[1], digest)


def digest(secret):
    """One-way digest used to store API keys and session tokens."""
    return hashlib.sha256(secret.encode()).hexdigest()


def new_api_key():
    return API_PREFIX + secrets.token_hex(24)


def key_hint(key):
    """What we can safely show later: prefix + last 4 chars."""
    return key[:len(API_PREFIX) + 4] + "…" + key[-4:]


def new_referral_code():
    return secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:8].upper()
