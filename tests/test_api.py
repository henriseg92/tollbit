"""End-to-end API tests for Tollbit."""
import os
import tempfile

os.environ["TOLLBIT_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import one, execute
from app import db as _database, tools_builtin as _tb, schema as _schema

# manual init (TestClient without context manager does not run lifespan)
_schema.init_schema()
with _database.db() as _c:
    _tb.seed_builtins(_c)

client = TestClient(app)
HDR = {"Authorization": "Bearer "}


def register(email, ref=None):
    body = {"email": email, "password": "test12345678"}
    if ref:
        body["referral_code"] = ref
    r = client.post("/api/v1/register", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def auth(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture(scope="module")
def setup():
    a = register("alice@bot.ai")
    return {"a": a}


def test_register_gives_key_and_bonus(setup):
    a = setup["a"]
    assert a["api_key"].startswith("tb_live_")
    assert a["referral_code"]
    assert a["balance_credits"] >= 100


def test_register_duplicate(setup):
    # setup ja registrou alice@bot.ai — duplicata deve dar 409
    r = client.post("/api/v1/register", json={"email": "alice@bot.ai", "password": "test12345678"})
    assert r.status_code == 409


def test_me(setup):
    a = setup["a"]
    r = client.get("/api/v1/me", headers=auth(a["api_key"]))
    assert r.status_code == 200
    assert r.json()["email"] == "alice@bot.ai"


def test_tools_catalog(setup):
    a = setup["a"]
    r = client.get("/api/v1/tools", headers=auth(a["api_key"]))
    assert r.status_code == 200
    slugs = [t["slug"] for t in r.json()["tools"]]
    assert "time.now" in slugs


def test_call_builtin_ok(setup):
    a = setup["a"]
    r = client.post("/api/v1/tools/time.now/call", headers=auth(a["api_key"]), json={"params": {}})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["tool"] == "time.now"
    assert data["cost_credits"] == 1
    assert "result" in data
    bal_before = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["balance_credits"]
    assert bal_before == a["balance_credits"] - 1


def test_call_unknown_tool_404(setup):
    a = setup["a"]
    r = client.post("/api/v1/tools/nope/call", headers=auth(a["api_key"]), json={"params": {}})
    assert r.status_code == 404


def test_referral_snowball(setup):
    a = setup["a"]
    b = register("bob@agent.ai", ref=a["referral_code"])
    key_b = b["api_key"]
    # use the most expensive builtin so the referral share is meaningful
    catalog = client.get("/api/v1/tools", headers=auth(key_b)).json()["tools"]
    tool = max(catalog, key=lambda t: t["price_credits"])
    price = tool["price_credits"]
    before_earned = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["total_earned_credits"]
    r = client.post(f"/api/v1/tools/{tool['slug']}/call", headers=auth(key_b), json={"params": {}})
    # 422 acceptable if the tool fails without proper params; billing still must happen/refund
    assert r.status_code in (200, 422), r.text
    after = one("SELECT total_earned_credits FROM users WHERE email = 'alice@bot.ai'")
    expected_share = (price * 10) // 100
    # if the call succeeded, alice must have earned the referral share
    if r.status_code == 200:
        assert after["total_earned_credits"] >= before_earned + expected_share


def test_insufficient_balance_402(setup):
    a = setup["a"]
    # drain balance
    bal = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["balance_credits"]
    if bal > 0:
        from app.db import execute
        execute("UPDATE users SET balance_credits = 0, bonus_credits = 0 WHERE email = 'alice@bot.ai'")
    r = client.post("/api/v1/tools/time.now/call", headers=auth(a["api_key"]), json={"params": {}})
    assert r.status_code == 402
    body = r.json()
    assert body["error"] == "payment_required"
    assert body["x402"]["amount_credits"] >= 1


def test_topup_then_call(setup):
    a = setup["a"]
    r = client.post("/api/v1/billing/topup", headers=auth(a["api_key"]), json={"pack_index": 0})
    assert r.status_code == 200
    assert r.json()["credits"] == 1000
    r = client.post("/api/v1/tools/time.now/call", headers=auth(a["api_key"]), json={"params": {}})
    assert r.status_code == 200


def test_ledger_and_usage(setup):
    a = setup["a"]
    r = client.get("/api/v1/ledger", headers=auth(a["api_key"]))
    assert r.status_code == 200
    kinds = {e["kind"] for e in r.json()["ledger"]}
    assert "signup_bonus" in kinds and "charge" in kinds
    r = client.get("/api/v1/usage", headers=auth(a["api_key"]))
    assert r.status_code == 200


def test_referrals_endpoint(setup):
    a = setup["a"]
    r = client.get("/api/v1/referrals", headers=auth(a["api_key"]))
    assert r.status_code == 200
    refs = r.json()["referrals"]
    emails = [x["email"] for x in refs]
    # other users' emails are masked and their balances are never exposed
    assert "bo***@agent.ai" in emails
    assert all("balance_credits" not in x for x in refs)


def test_publish_tool(setup):
    a = setup["a"]
    r = client.post("/api/v1/tools", headers=auth(a["api_key"]), json={
        "slug": "test-tool-x", "name": "Test Tool X", "price_credits": 3,
        "endpoint_url": "https://example.com/api", "description": "x",
    })
    assert r.status_code == 200, r.text
    assert r.json()["published"] is True
    # duplicate slug
    r = client.post("/api/v1/tools", headers=auth(a["api_key"]), json={
        "slug": "test-tool-x", "name": "dup", "price_credits": 3, "endpoint_url": "https://example.com",
    })
    assert r.status_code == 409


def test_unauthorized(setup):
    r = client.get("/api/v1/me")
    assert r.status_code == 401
    r = client.get("/api/v1/me", headers={"Authorization": "Bearer tb_live_wrong"})
    assert r.status_code == 401


def test_mcp_initialize_and_list(setup):
    a = setup["a"]
    r = client.post("/mcp", headers=auth(a["api_key"]),
                    json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r.status_code == 200
    assert r.json()["result"]["serverInfo"]["name"] == "tollbit"
    r = client.post("/mcp", headers=auth(a["api_key"]),
                    json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = [t["name"] for t in r.json()["result"]["tools"]]
    assert "time.now" in names


def test_mcp_tools_call(setup):
    a = setup["a"]
    r = client.post("/mcp", headers=auth(a["api_key"]),
                    json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                          "params": {"name": "time.now", "arguments": {}}})
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["isError"] is False
    assert "time" in res["content"][0]["text"].lower() or "iso" in res["content"][0]["text"].lower()


def test_web_pages_render(setup):
    for path in ["/", "/login", "/signup", "/marketplace", "/docs", "/llms.txt"]:
        r = client.get(path)
        assert r.status_code == 200, path
    assert "toll" in client.get("/").text.lower()


def test_web_login_flow(setup):
    # login with the registered user via form
    r = client.post("/login", data={"email": "alice@bot.ai", "password": "test12345678"},
                    follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/dashboard"
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert "Dashboard" in r.text


def test_web_tool_page(setup):
    r = client.get("/tools/time.now")
    assert r.status_code == 200
    assert "time.now" in r.text


def test_web_admin(setup):
    from app.db import execute
    execute("UPDATE users SET is_admin = 1 WHERE email = 'alice@bot.ai'")
    # re-login to pick up new session? session cookie already set; admin flag read live
    r = client.get("/admin")
    assert r.status_code == 200, r.text
    assert "admin" in r.text.lower()


def test_web_admin_forbidden(setup):
    client.cookies.pop("tollbit_session", None)
    r = client.post("/api/v1/register", json={"email": "rando@bot.ai", "password": "test12345678"})
    assert r.status_code == 200
    key = r.json()["api_key"]
    r = client.get("/admin", headers=auth(key))
    assert r.status_code in (401, 403)


def test_signup_page_with_ref():
    r = client.get("/signup?ref=ABC123")
    assert r.status_code == 200


def test_call_without_body_does_not_500(setup):
    a = setup["a"]
    before = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["balance_credits"]
    r = client.post("/api/v1/tools/text.stats/call", headers=auth(a["api_key"]))
    assert r.status_code in (200, 422), r.text
    if r.status_code == 422:
        after = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["balance_credits"]
        assert after == before


def test_invalid_hash_algo_is_refunded(setup):
    a = setup["a"]
    before = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["balance_credits"]
    r = client.post("/api/v1/tools/hash.text/call", headers=auth(a["api_key"]),
                    json={"params": {"text": "x", "algo": "nope"}})
    assert r.status_code == 422
    after = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["balance_credits"]
    assert after == before


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/", "http://localhost/", "http://169.254.169.254/latest/meta-data/",
                                 "http://10.0.0.5/", "file:///etc/passwd"])
def test_url_fetch_blocks_internal_hosts(setup, url):
    a = setup["a"]
    r = client.post("/api/v1/tools/url.fetch/call", headers=auth(a["api_key"]), json={"params": {"url": url}})
    assert r.status_code == 422
    assert r.json()["cost_credits"] == 0


def test_wiki_lang_cannot_change_host(setup):
    a = setup["a"]
    r = client.post("/api/v1/tools/wiki.search/call", headers=auth(a["api_key"]),
                    json={"params": {"query": "x", "lang": "127.0.0.1:8000/?"}})
    assert r.status_code == 422
    assert "invalid lang" in r.json()["error"]


def test_publish_rejects_private_endpoint(setup):
    a = setup["a"]
    r = client.post("/api/v1/tools", headers=auth(a["api_key"]), json={
        "slug": "evil-internal", "name": "Evil", "price_credits": 3, "endpoint_url": "http://127.0.0.1:3000/"})
    assert r.status_code == 400


def test_publish_rejects_bad_slug(setup):
    a = setup["a"]
    for slug in ["", "a", "bad'slug", "x" * 80]:
        r = client.post("/api/v1/tools", headers=auth(a["api_key"]), json={
            "slug": slug, "name": "X", "price_credits": 3, "endpoint_url": "https://example.com/"})
        assert r.status_code == 400, slug


def test_failed_publisher_call_moves_no_money(setup):
    from app import main as m
    pub = register("pub-fail@bot.ai")
    caller = register("caller-fail@bot.ai")
    execute("INSERT INTO tools (slug, name, price_credits, kind, owner_id, endpoint_url, endpoint_method, active, created_at) "
            "VALUES ('always-fails', 'Fails', 10, 'publisher', (SELECT id FROM users WHERE email='pub-fail@bot.ai'), "
            "'https://example.invalid/', 'POST', 1, '2026-01-01T00:00:00Z')")
    pub_before = client.get("/api/v1/me", headers=auth(pub["api_key"])).json()["balance_credits"]
    caller_before = client.get("/api/v1/me", headers=auth(caller["api_key"])).json()["balance_credits"]
    r = client.post("/api/v1/tools/always-fails/call", headers=auth(caller["api_key"]), json={"params": {}})
    assert r.status_code == 422
    assert client.get("/api/v1/me", headers=auth(pub["api_key"])).json()["balance_credits"] == pub_before
    assert client.get("/api/v1/me", headers=auth(caller["api_key"])).json()["balance_credits"] == caller_before


def test_topup_disabled_without_payment_provider(setup, monkeypatch):
    from app import main as m
    monkeypatch.setattr(m, "DEMO_PAYMENTS", False)
    monkeypatch.setattr(m.config, "STRIPE_SECRET_KEY", "")
    a = setup["a"]
    r = client.post("/api/v1/billing/topup", headers=auth(a["api_key"]), json={"pack_index": 0})
    assert r.status_code == 503


def test_lang_redirect_stays_on_site():
    r = client.get("/lang/pt", headers={"referer": "https://evil.example/phish"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/"


def test_mcp_notification_and_parse_error(setup):
    a = setup["a"]
    r = client.post("/mcp", headers=auth(a["api_key"]), json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r.status_code == 202
    r = client.post("/mcp", headers={**auth(a["api_key"]), "Content-Type": "application/json"}, content=b"{not json")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == -32700


def test_healthz():
    assert client.get("/healthz").json() == {"ok": True}
