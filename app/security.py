import hashlib, hmac, secrets, os

SECRET = os.environ.get("TOLLBIT_SECRET", "dev-secret-change-me")
API_PREFIX = "tb_live_"

def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return salt + "$" + dk.hex()

def verify_password(pw, stored):
    try:
        salt, _ = stored.split("$", 1)
    except Exception:
        return False
    return hmac.compare_digest(hash_password(pw, salt).split("$", 1)[1], stored.split("$", 1)[1])

def new_api_key():
    return API_PREFIX + secrets.token_hex(24)

def new_referral_code():
    return secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8].upper()

def sign(data, secret=SECRET):
    return hmac.new(secret.encode(), data.encode(), hashlib.sha256).hexdigest()

def constant_eq(a, b):
    return hmac.compare_digest(str(a), str(b))
