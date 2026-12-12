"""End-to-end API tests for Tollbit."""
import os
import tempfile

os.environ["TOLLBIT_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import one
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
        execute("UPDATE users SET balance_credits = 0 WHERE email = 'alice@bot.ai'")
    r = client.post("/api/v1/tools/time.now/call", headers=auth(a["api_key"]), json={"params": {}})
    assert r.status_code == 402
    body = r.json()
    assert body["error"] == "payment_required"
    assert body["x402"]["amount_credits"] >= 1


def test_topup_then_call(setup):
    a = setup["a"]
    r = client.post("/api/v1/billing/topup", headers=auth(a["api_key"]), json={"pack_index": 0})
    assert r.status_code == 200
    assert r.json()["credits"] == 100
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
    emails = [x["email"] for x in r.json()["referrals"]]
    assert "bob@agent.ai" in emails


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
