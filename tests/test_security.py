"""Fraud, money-coherence and security regressions."""
import hashlib
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app import main as m, billing, config, security, schema
from app.db import one, execute

client = TestClient(app)


def register(prefix="u", ref=None):
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@bot.ai"
    body = {"email": email, "password": "test12345678"}
    if ref:
        body["referral_code"] = ref
    r = client.post("/api/v1/register", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    data["email"] = email
    data["id"] = one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    return data


def h(key):
    return {"Authorization": f"Bearer {key}"}


def publish(owner, price=10):
    slug = f"t-{uuid.uuid4().hex[:8]}"
    r = client.post("/api/v1/tools", headers=h(owner["api_key"]), json={
        "slug": slug, "name": "Paid tool", "price_credits": price, "endpoint_url": "https://example.com/run"})
    assert r.status_code == 200, r.text
    return slug


@pytest.fixture
def fake_publisher(monkeypatch):
    monkeypatch.setattr(m, "run_publisher_call", lambda tool, params: (True, {"status": 200, "data": "ok", "latency_ms": 1}, None))


def balance(user):
    return one("SELECT balance_credits, bonus_credits FROM users WHERE id = ?", (user["id"],))


# ---------- economics ----------
def test_packs_are_sold_at_face_value():
    for p in config.TOPUP_PACKS:
        assert p["price_cents"] == p["credits"] * config.CREDIT_VALUE_BRL_CENTS
    assert config.brl(config.MIN_WITHDRAW_CREDITS) == 20.0


def test_bonus_credits_never_pay_publishers(fake_publisher):
    owner, caller = register("owner"), register("caller")
    slug = publish(owner, price=10)
    r = client.post(f"/api/v1/tools/{slug}/call", headers=h(caller["api_key"]), json={"params": {}})
    assert r.status_code == 200, r.text
    assert balance(owner)["balance_credits"] == config.SIGNUP_BONUS_CREDITS  # nothing earned
    assert balance(caller)["bonus_credits"] == config.SIGNUP_BONUS_CREDITS - 10


def test_paid_credits_pay_publisher_80_pct(fake_publisher):
    owner, caller = register("owner"), register("caller")
    slug = publish(owner, price=10)
    execute("UPDATE users SET bonus_credits = 0 WHERE id = ?", (caller["id"],))  # all paid credits now
    r = client.post(f"/api/v1/tools/{slug}/call", headers=h(caller["api_key"]), json={"params": {}})
    assert r.status_code == 200
    assert balance(owner)["balance_credits"] == config.SIGNUP_BONUS_CREDITS + 8


def test_referral_only_on_paid_spend(fake_publisher):
    referrer = register("ref")
    code = referrer["referral_code"]
    sock = register("sock", ref=code)
    # spending the free bonus pays the referrer nothing
    for _ in range(3):
        client.post("/api/v1/tools/wiki.search/call", headers=h(sock["api_key"]), json={"params": {"query": ""}})
    client.post("/api/v1/tools/text.stats/call", headers=h(sock["api_key"]), json={"params": {"text": "a"}})
    assert balance(referrer)["balance_credits"] == config.SIGNUP_BONUS_CREDITS
    # paid spend does pay 10%
    owner = register("owner")
    slug = publish(owner, price=50)
    execute("UPDATE users SET bonus_credits = 0 WHERE id = ?", (sock["id"],))
    r = client.post(f"/api/v1/tools/{slug}/call", headers=h(sock["api_key"]), json={"params": {}})
    assert r.status_code == 200
    assert balance(referrer)["balance_credits"] == config.SIGNUP_BONUS_CREDITS + 5


def test_failed_call_returns_bonus_to_bonus_bucket(monkeypatch):
    owner, caller = register("owner"), register("caller")
    slug = publish(owner, price=10)
    monkeypatch.setattr(m, "run_publisher_call", lambda tool, params: (False, None, "boom"))
    before = balance(caller)
    r = client.post(f"/api/v1/tools/{slug}/call", headers=h(caller["api_key"]), json={"params": {}})
    assert r.status_code == 422
    assert balance(caller) == before


def test_earnings_hold_period(monkeypatch):
    user = register("held")
    execute("UPDATE users SET bonus_credits = 0 WHERE id = ?", (user["id"],))
    billing.add_credits(user["id"], 5000, "publisher_earn", "fresh earnings")
    monkeypatch.setattr(billing, "EARNINGS_HOLD_DAYS", 7)
    assert billing.withdrawable_credits(user["id"]) == 0
    assert billing.earnings_summary(user["id"])[1] == 5000
    monkeypatch.setattr(billing, "EARNINGS_HOLD_DAYS", 0)
    assert billing.withdrawable_credits(user["id"]) == 5000


def test_signup_bonus_is_not_withdrawable():
    user = register("bonus")
    assert billing.withdrawable_credits(user["id"]) == 0


# ---------- credentials ----------
def test_api_key_is_stored_hashed_and_shown_once():
    user = register("hash")
    row = one("SELECT api_key, api_key_hash, api_key_hint FROM users WHERE id = ?", (user["id"],))
    assert row["api_key"] is None
    assert row["api_key_hash"] == hashlib.sha256(user["api_key"].encode()).hexdigest()
    me = client.get("/api/v1/me", headers=h(user["api_key"])).json()
    assert "api_key" not in me and me["api_key_hint"].startswith("tb_live_")


def test_rotate_key_invalidates_old_key():
    user = register("rot")
    r = client.post("/api/v1/keys/rotate", headers=h(user["api_key"]))
    assert r.status_code == 200
    new = r.json()["api_key"]
    assert client.get("/api/v1/me", headers=h(user["api_key"])).status_code == 401
    assert client.get("/api/v1/me", headers=h(new)).status_code == 200


def test_session_token_is_stored_hashed():
    user = register("sess")
    c = TestClient(app)
    r = c.post("/login", data={"email": user["email"], "password": "test12345678"}, follow_redirects=False)
    token = r.cookies.get("tollbit_session") or c.cookies.get("tollbit_session")
    assert token
    assert one("SELECT token FROM sessions WHERE token = ?", (token,)) is None
    assert one("SELECT token FROM sessions WHERE token = ?", (security.digest(token),)) is not None


def test_migration_hashes_legacy_keys_and_drops_sessions(tmp_path):
    conn = sqlite3.connect(tmp_path / "old.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(schema.SCHEMA)
    conn.execute("INSERT INTO users (email, password_hash, api_key, balance_credits, created_at) "
                 "VALUES ('old@x.ai', 'x$y', 'tb_live_legacy', 100, '2026-01-01T00:00:00Z')")
    conn.execute("INSERT INTO sessions VALUES ('rawtoken', 1, '2099-01-01T00:00:00Z', '2026-01-01T00:00:00Z')")
    schema._migrate_v2_security_and_bonus(conn)
    row = conn.execute("SELECT * FROM users").fetchone()
    assert row["api_key"] is None and row["api_key_hash"] == security.digest("tb_live_legacy")
    assert row["bonus_credits"] == 100
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


# ---------- web security ----------
def test_security_headers_on_pages():
    r = client.get("/")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "fonts.googleapis" not in r.text


def test_cross_site_post_with_session_cookie_is_blocked():
    user = register("csrf")
    c = TestClient(app)
    c.post("/login", data={"email": user["email"], "password": "test12345678"})
    r = c.post("/api/v1/keys/rotate", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = c.post("/api/v1/keys/rotate", headers={"Origin": "http://testserver"})
    assert r.status_code == 200


def test_pages_redirect_to_login_and_404_page():
    c = TestClient(app)
    r = c.get("/dashboard", follow_redirects=False, headers={"accept": "text/html"})
    assert r.status_code == 303 and r.headers["location"].startswith("/login")
    r = c.get("/tools/does-not-exist", headers={"accept": "text/html"})
    assert r.status_code == 404 and "<html" in r.text
    r = c.get("/api/v1/me")
    assert r.status_code == 401 and r.json()["detail"]


def test_login_next_cannot_redirect_off_site():
    user = register("next")
    for bad in ("https://evil.example", "//evil.example", "/\\evil.example"):
        r = TestClient(app).post("/login", data={"email": user["email"], "password": "test12345678", "next": bad},
                                 follow_redirects=False)
        assert r.headers["location"] == "/dashboard"


def test_signup_requires_terms():
    r = TestClient(app).post("/signup", data={"email": "t-" + uuid.uuid4().hex[:6] + "@bot.ai", "password": "test12345678"})
    assert r.status_code == 400


def test_invalid_pix_key_rejected():
    from app.withdrawals import normalize_pix_key
    assert normalize_pix_key("11111111111") is None
    assert normalize_pix_key("529.982.247-25") == "52998224725"
    assert normalize_pix_key("(11) 98765-4321") == "+5511987654321"
    assert normalize_pix_key("<script>") is None


def test_call_params_values_not_stored():
    user = register("priv")
    client.post("/api/v1/tools/text.stats/call", headers=h(user["api_key"]), json={"params": {"text": "my secret"}})
    row = one("SELECT params_json FROM calls WHERE user_id = ? ORDER BY id DESC", (user["id"],))
    assert "my secret" not in row["params_json"] and "text" in row["params_json"]


def test_docs_use_absolute_site_url():
    r = client.get("/docs")
    assert f"{m.SITE_URL}/api/v1/register" in r.text
