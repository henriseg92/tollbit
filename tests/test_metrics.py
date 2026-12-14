"""Funnel metrics: visits, attribution, paywall hits, MCP handshakes, admin report."""
import os
import tempfile
import uuid

os.environ.setdefault("TOLLBIT_DB", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient

from app.main import app
from app.db import execute, scalar
from app import db as _database, tools_builtin as _tb, schema as _schema, metrics

_schema.init_schema()
with _database.db() as _c:
    _tb.seed_builtins(_c)

BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Firefox/130.0"}


def count(kind, source=None):
    if source is None:
        return scalar("SELECT COUNT(*) FROM events WHERE kind = ?", (kind,), default=0)
    return scalar("SELECT COUNT(*) FROM events WHERE kind = ? AND source = ?", (kind, source), default=0)


def fresh():
    return TestClient(app)


def register(c, source=None):
    email = f"m-{uuid.uuid4().hex[:10]}@bot.ai"
    url = "/api/v1/register" + (f"?utm_source={source}" if source else "")
    r = c.post(url, json={"email": email, "password": "test12345678"})
    assert r.status_code == 200, r.text
    return email, r.json()["api_key"]


def test_visit_counted_once_per_day_with_utm_source():
    c = fresh()
    before = count("visit", "smithery")
    r = c.get("/?utm_source=Smithery", headers=BROWSER)
    assert r.status_code == 200
    assert "tb_v" in r.cookies and r.cookies.get("tb_src") == "smithery"
    c.get("/marketplace", headers=BROWSER)  # same browser, same day: not a new visit
    assert count("visit", "smithery") == before + 1


def test_bots_and_non_html_are_not_visits():
    c = fresh()
    before = count("visit")
    c.get("/", headers={"User-Agent": "Googlebot/2.1"})
    c.get("/healthz", headers=BROWSER)
    c.get("/llms.txt", headers=BROWSER)
    assert count("visit") == before


def test_external_referrer_is_the_source_but_own_site_is_not():
    before_ext = count("visit", "glama.ai")
    fresh().get("/docs", headers={**BROWSER, "Referer": "https://www.glama.ai/mcp/servers/x"})
    assert count("visit", "glama.ai") == before_ext + 1
    before_direct = count("visit", "direct")
    fresh().get("/", headers={**BROWSER, "Referer": "https://tollbit.online/docs"})
    assert count("visit", "direct") == before_direct + 1


def test_source_is_sanitised():
    assert metrics.clean_source("  Dev.To<script>  ") == "dev.toscript"
    assert metrics.clean_source("x" * 200) == "x" * 60
    assert metrics.clean_source("") is None


def test_api_signup_records_source():
    before = count("signup_api", "mcp.so")
    register(fresh(), "mcp.so")
    assert count("signup_api", "mcp.so") == before + 1
    before_api = count("signup_api", "api")
    register(fresh())
    assert count("signup_api", "api") == before_api + 1


def test_web_signup_is_attributed_to_the_first_source():
    c = fresh()
    c.get("/?utm_source=devto", headers=BROWSER)
    before = count("signup_web", "devto")
    r = c.post("/signup", data={"email": f"w-{uuid.uuid4().hex[:8]}@bot.ai", "password": "test12345678",
                                "accept_terms": "on"}, headers=BROWSER, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert count("signup_web", "devto") == before + 1


def test_paywall_hit_is_recorded():
    c = fresh()
    email, key = register(c)
    execute("UPDATE users SET balance_credits = 0, bonus_credits = 0 WHERE email = ?", (email,))
    before = count("payment_required", "time.now")
    r = c.post("/api/v1/tools/time.now/call", json={"params": {}}, headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 402
    assert count("payment_required", "time.now") == before + 1


def test_mcp_handshake_and_unauthorized_are_recorded():
    c = fresh()
    _, key = register(c)
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "Claude Desktop", "version": "1"}}}
    before = count("mcp_initialize", "claudedesktop")
    r = c.post("/mcp", json=init, headers={"Authorization": f"Bearer {key}"})
    assert r.status_code == 200
    assert count("mcp_initialize", "claudedesktop") == before + 1
    before_401 = count("mcp_unauthorized")
    call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "time.now", "arguments": {}}}
    assert c.post("/mcp", json=call).status_code == 401
    assert count("mcp_unauthorized") == before_401 + 1


def test_funnel_report_shape():
    f = metrics.funnel(30)
    for k in ("visits", "signups", "activated", "paywall_users", "checkouts", "paid", "revenue_cents"):
        assert isinstance(f[k], int)
    assert f["visits"] >= 1 and f["signups"] >= 1
    assert any(s["source"] == "smithery" for s in metrics.sources(30))
    assert metrics.daily(14)[0]["day"]


def test_admin_page_shows_funnel():
    c = fresh()
    email, _ = register(c)
    execute("UPDATE users SET is_admin = 1 WHERE email = ?", (email,))
    r = c.post("/login", data={"email": email, "password": "test12345678"}, follow_redirects=False)
    assert r.status_code == 303
    r = c.get("/admin")
    assert r.status_code == 200, r.text
    for label in ("Funil", "Por dia", "Origem", "bateram no 402"):
        assert label in r.text


def test_metrics_failure_never_breaks_a_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr(metrics, "execute", boom)
    r = fresh().get("/?utm_source=x", headers=BROWSER)
    assert r.status_code == 200


def test_mcp_discovery_is_public_but_calls_need_a_key():
    c = fresh()
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r.status_code == 200
    assert "api/v1/register" in r.json()["result"]["instructions"]
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert r.status_code == 200
    assert any(t["name"] == "time.now" for t in r.json()["result"]["tools"])
    assert c.post("/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "ping"}).json()["result"] == {}
    assert c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                             "params": {"name": "time.now", "arguments": {}}})
    assert r.status_code == 401
    assert r.json()["id"] == 4 and r.json()["error"]["code"] == -32001
    # a bad key is treated like no key: still no free calls
    r = c.post("/mcp", headers={"Authorization": "Bearer tb_live_nope"},
               json={"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "time.now"}})
    assert r.status_code == 401
