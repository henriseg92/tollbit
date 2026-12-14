import os
import tempfile

os.environ["TOLLBIT_DB"] = os.path.join(tempfile.mkdtemp(), "test_withdrawals.db")

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import one, execute
from app import db as _database, tools_builtin as _tb, schema as _schema, withdrawals as _wd, billing as _billing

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


def fund_with_earnings(email, credits):
    """Give a user withdrawable credits (earned as a publisher)."""
    uid = one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    _billing.add_credits(uid, credits, "publisher_earn", "test earnings")


@pytest.fixture(scope="module")
def setup():
    a = register("wdrawer@bot.ai")
    # fund the account well above the minimum, with withdrawable (earned) credits
    execute("UPDATE users SET balance_credits = 0, bonus_credits = 0 WHERE email = 'wdrawer@bot.ai'")
    fund_with_earnings("wdrawer@bot.ai", 10000)
    return {"a": a}


def test_page_renders(setup):
    a = setup["a"]
    # login via form to get session cookie for the web page
    r = client.post("/login", data={"email": "wdrawer@bot.ai", "password": "test12345678"}, follow_redirects=False)
    assert r.status_code == 303
    r = client.get("/withdrawals")
    assert r.status_code == 200, r.text
    assert "Pix" in r.text


def test_min_withdrawal_enforced(setup):
    a = setup["a"]
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]), json={"credits": 100, "method": "pix", "pix_key": "+5511999999999"})
    assert r.status_code == 400


def test_pix_key_required(setup):
    a = setup["a"]
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]), json={"credits": 2000, "method": "pix"})
    assert r.status_code == 400


def test_create_withdrawal_pix(setup):
    a = setup["a"]
    r = client.post("/api/v1/withdrawals", headers=auth(a["api_key"]),
                    json={"credits": 2000, "method": "pix", "pix_key": "+5511999999999"})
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
    execute("UPDATE users SET balance_credits = 0, bonus_credits = 0 WHERE email = 'rejecter@bot.ai'")
    fund_with_earnings("rejecter@bot.ai", 5000)
    r = client.post("/api/v1/withdrawals", headers=auth(b["api_key"]),
                    json={"credits": 2000, "method": "pix", "pix_key": "52998224725"})
    assert r.status_code == 200, r.text
    wid = r.json()["withdrawal_id"]
    a = setup["a"]
    r = client.post(f"/api/v1/admin/withdrawals/{wid}/reject", headers=auth(a["api_key"]),
                    json={"reason": "chave pix invalida"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"
    assert r.json()["refunded_credits"] == 2000
    bal = client.get("/api/v1/me", headers=auth(b["api_key"])).json()["balance_credits"]
    assert bal == 5000  # refunded
    w = one("SELECT admin_note FROM withdrawals WHERE id = ?", (wid,))
    assert w["admin_note"] == "chave pix invalida"
    # refunded credits are withdrawable again
    assert _billing.withdrawable_credits(one("SELECT id FROM users WHERE email='rejecter@bot.ai'")["id"]) == 5000


def test_bonus_and_topup_credits_are_not_withdrawable(setup):
    c = register("farmer@bot.ai")
    execute("UPDATE users SET balance_credits = 50000 WHERE email = 'farmer@bot.ai'")
    r = client.post("/api/v1/withdrawals", headers=auth(c["api_key"]),
                    json={"credits": 2000, "method": "pix", "pix_key": "farmer@example.com"})
    assert r.status_code == 402
    assert "withdrawable" in r.json()["detail"]


def test_list_my_withdrawals(setup):
    a = setup["a"]
    r = client.get("/api/v1/withdrawals", headers=auth(a["api_key"]))
    assert r.status_code == 200
    ws = r.json()["withdrawals"]
    assert ws and ws[0]["id"] == setup["wid"]
    assert "pix_key" in ws[0]
    # full pix key must never be exposed
    assert ws[0]["pix_key"] != "+5511999999999"


def test_unauthenticated_401():
    saved = client.cookies.pop("tollbit_session", None)
    try:
        r = client.post("/api/v1/withdrawals", json={"credits": 2000, "method": "pix", "pix_key": "+5511999999999"})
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


# ---------- PayPal (international) payouts ----------
def _earner(email, credits=5000):
    u = register(email)
    execute("UPDATE users SET balance_credits = 0, bonus_credits = 0 WHERE email = ?", (email,))
    fund_with_earnings(email, credits)
    return u


def test_paypal_withdrawal_is_created_with_usd_estimate():
    u = _earner("paypal-ok@bot.ai")
    r = client.post("/api/v1/withdrawals", headers=auth(u["api_key"]),
                    json={"credits": 2000, "method": "paypal", "paypal_email": " Pub@Example.COM "})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["method"] == "paypal" and data["amount_usd_estimate"] > 0
    row = one("SELECT * FROM withdrawals WHERE id = ?", (data["withdrawal_id"],))
    assert row["paypal_email"] == "pub@example.com" and row["pix_key"] is None
    listed = client.get("/api/v1/withdrawals", headers=auth(u["api_key"])).json()["withdrawals"][0]
    assert listed["paypal_email"] != "pub@example.com" and "***" in listed["paypal_email"]  # masked


def test_paypal_withdrawal_needs_a_valid_email():
    u = _earner("paypal-bad@bot.ai")
    for bad in (None, "", "not-an-email", "a@b"):
        r = client.post("/api/v1/withdrawals", headers=auth(u["api_key"]),
                        json={"credits": 2000, "method": "paypal", "paypal_email": bad})
        assert r.status_code == 400, bad


def test_unknown_payout_method_is_refused():
    u = _earner("payout-wire@bot.ai")
    r = client.post("/api/v1/withdrawals", headers=auth(u["api_key"]),
                    json={"credits": 2000, "method": "wire", "paypal_email": "x@example.com"})
    assert r.status_code == 400 and "paypal" in r.json()["detail"]


def test_admin_queue_shows_paypal_destination_and_usd():
    u = _earner("paypal-admin@bot.ai")
    client.post("/api/v1/withdrawals", headers=auth(u["api_key"]),
                json={"credits": 2000, "method": "paypal", "paypal_email": "queue@example.com"})
    execute("UPDATE users SET is_admin = 1 WHERE email = 'paypal-admin@bot.ai'")
    c = TestClient(app)
    c.post("/login", data={"email": "paypal-admin@bot.ai", "password": "test12345678"})
    page = c.get("/admin/withdrawals").text
    assert "queue@example.com" in page and "≈ US$" in page


def test_old_database_gets_paypal_column():
    with _database.db() as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(withdrawals)")}
    assert "paypal_email" in cols
    _wd.init_withdrawals_db()  # running it again is harmless
