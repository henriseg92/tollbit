import os
import tempfile

os.environ["TOLLBIT_DB"] = os.path.join(tempfile.mkdtemp(), "test_withdrawals.db")

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import one, execute
from app import db as _database, tools_builtin as _tb, schema as _schema, withdrawals as _wd

_schema.init_schema()
_wd.init_withdrawals_db()
with _database.db() as _c:
    _tb.seed_builtins(_c)

client = TestClient(app)


def register(email):
    r = client.post("/api/v1/register", json={"email": email, "password": "test12345678"})
    assert r.status_code == 200, r.text
    return r.json()


def auth(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.fixture(scope="module")
def setup():
    a = register("wdrawer@bot.ai")
    # fund the account well above the minimum
    execute("UPDATE users SET balance_credits = 10000 WHERE email = 'wdrawer@bot.ai'")
    return {"a": a}


def test_page_renders(setup):
    a = setup["a"]
    # login via form to get session cookie for the web page
    r = client.post("/login", data={"email": "wdrawer@bot.ai", "password": "test12345678"}, follow_redirects=False)
    assert r.status_code == 303
    r = client.get("/withdrawals")
    assert r.status_code == 200, r.text
    assert "Saque" in r.text or "saque" in r.text.lower()


def test_min_withdrawal_enforced(setup):
    a = setup["a"]
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]), json={"credits": 100, "method": "pix", "pix_key": "11999999999"})
    assert r.status_code == 400


def test_pix_key_required(setup):
    a = setup["a"]
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]), json={"credits": 2000, "method": "pix"})
    assert r.status_code == 400


def test_create_withdrawal_pix(setup):
    a = setup["a"]
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]),
                    json={"credits": 2000, "method": "pix", "pix_key": "11999999999"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "pending"
    assert data["amount_brl"] == 20.0
    # credits debited
    bal = client.get("/api/v1/me", headers=auth(a["api_key"])).json()["balance_credits"]
    assert bal == 8000
    # ledger entry
    r = client.get("/api/v1/ledger", headers=auth(a["api_key"]))
    assert any(e["kind"] == "withdrawal" for e in r.json()["ledger"])
    setup["wid"] = data["withdrawal_id"]


def test_duplicate_pending_blocked(setup):
    a = setup["a"]
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]),
                    json={"credits": 2000, "method": "pix", "pix_key": "other@example.com"})
    assert r.status_code == 409


def test_insufficient_balance_402(setup):
    a = register("broke@bot.ai")
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]),
                    json={"credits": 2000, "method": "pix", "pix_key": "broke@example.com"})
    assert r.status_code == 402


def test_admin_required(setup):
    a = setup["a"]
    r = client.get("/api/v1/admin/withdrawals", headers=auth(a["api_key"]))
    assert r.status_code == 403


def test_admin_mark_paid(setup):
    # promote and re-login as admin
    execute("UPDATE users SET is_admin = 1 WHERE email = 'wdrawer@bot.ai'")
    a = setup["a"]
    r = client.get("/api/v1/admin/withdrawals?status=pending", headers=auth(a["api_key"]))
    assert r.status_code == 200
    assert any(w["id"] == setup["wid"] for w in r.json()["withdrawals"])
    r = client.post(f"/api/v1/admin/withdrawals/{setup['wid']}/mark-paid", headers=auth(a["api_key"]))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid"
    # cannot mark paid twice
    r = client.post(f"/api/v1/admin/withdrawals/{setup['wid']}/mark-paid", headers=auth(a["api_key"]))
    assert r.status_code == 409


def test_reject_refunds_credits(setup):
    b = register("rejecter@bot.ai")
    execute("UPDATE users SET balance_credits = 5000 WHERE email = 'rejecter@bot.ai'")
    r = client.post("/api/v1/withdrawals", headers=auth(b["api_key"]),
                    json={"credits": 2000, "method": "stripe", "stripe_account": "acct_123"})
    assert r.status_code == 200, r.text
    wid = r.json()["withdrawal_id"]
    a = setup["a"]
    r = client.post(f"/api/v1/admin/withdrawals/{wid}/reject", headers=auth(a["api_key"]),
                    json={"reason": "conta stripe invalida"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"
    assert r.json()["refunded_credits"] == 2000
    bal = client.get("/api/v1/me", headers=auth(b["api_key"])).json()["balance_credits"]
    assert bal == 5000  # refunded


def test_list_my_withdrawals(setup):
    a = setup["a"]
    r = client.get("/api/v1/withdrawals", headers=auth(a["api_key"]))
    assert r.status_code == 200
    ws = r.json()["withdrawals"]
    assert ws and ws[0]["id"] == setup["wid"]
    assert "pix_key" in ws[0]
    # full pix key must never be exposed
    assert ws[0]["pix_key"] != "11999999999"


def test_unauthenticated_401():
    saved = client.cookies.pop("tollbit_session", None)
    try:
        r = client.post("/api/v1/withdrawals", json={"credits": 2000, "method": "pix", "pix_key": "x"})
        assert r.status_code == 401
    finally:
        if saved:
            client.cookies.set("tollbit_session", saved)


def test_admin_page_renders(setup):
    a = setup["a"]
    r = client.post("/login", data={"email": "wdrawer@bot.ai", "password": "test12345678"}, follow_redirects=False)
    assert r.status_code == 303
    r = client.get("/admin/withdrawals")
    assert r.status_code == 200, r.text
    assert "pendentes" in r.text.lower() or "Saques" in r.text
