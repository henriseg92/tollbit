"""Stripe Checkout: session creation, signed webhooks and crediting rules.

Stripe itself is never called: httpx.post is replaced by a fake."""
import hashlib
import hmac
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app import config, payments
from app.db import one

client = TestClient(app)
SECRET = "whsec_test_secret"


def register():
    email = f"pay-{uuid.uuid4().hex[:8]}@bot.ai"
    r = client.post("/api/v1/register", json={"email": email, "password": "test12345678"})
    assert r.status_code == 200, r.text
    data = r.json()
    data["id"] = one("SELECT id FROM users WHERE email = ?", (email,))["id"]
    return data


def h(key):
    return {"Authorization": f"Bearer {key}"}


def bal(user):
    return one("SELECT balance_credits, bonus_credits FROM users WHERE id = ?", (user["id"],))


class FakeResp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data
        self.headers = {"content-type": "application/json"}

    def json(self):
        return self._data


@pytest.fixture
def stripe(monkeypatch):
    """Turn Stripe on (test keys) and capture checkout-session requests."""
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_fake")
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", SECRET)
    sent = []

    def fake_post(url, data=None, auth=None, headers=None, timeout=None):
        sent.append({"url": url, "data": data, "headers": headers})
        sid = f"cs_test_{uuid.uuid4().hex[:12]}"
        return FakeResp(200, {"id": sid, "url": f"https://checkout.stripe.com/c/pay/{sid}"})

    monkeypatch.setattr(payments.httpx, "post", fake_post)
    return sent


def sign(payload: bytes, secret=SECRET, ts=None):
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def completed_event(topup_id, session_id, amount, currency="brl", status="paid", etype="checkout.session.completed"):
    return {"id": f"evt_{uuid.uuid4().hex[:10]}", "type": etype, "data": {"object": {
        "id": session_id, "client_reference_id": str(topup_id), "payment_status": status,
        "amount_total": amount, "currency": currency, "metadata": {"topup_id": str(topup_id)}}}}


def post_webhook(event, secret=SECRET, ts=None, signature=None):
    payload = json.dumps(event).encode()
    return client.post("/api/v1/billing/stripe/webhook", content=payload,
                       headers={"Stripe-Signature": signature or sign(payload, secret, ts),
                                "Content-Type": "application/json"})


def start_checkout(user, pack_index=1):
    r = client.post("/api/v1/billing/topup", headers=h(user["api_key"]), json={"pack_index": pack_index})
    assert r.status_code == 200, r.text
    data = r.json()
    t = one("SELECT * FROM topups WHERE id = ?", (data["topup_id"],))
    return data, t


# ---------- checkout ----------
def test_topup_returns_stripe_checkout_and_adds_nothing_yet(stripe):
    u = register()
    before = bal(u)
    data, t = start_checkout(u, pack_index=1)            # R$ 50: 5.000 + 250 bonus
    assert data["provider"] == "stripe"
    assert data["checkout_url"].startswith("https://checkout.stripe.com/")
    assert t["status"] == "pending" and t["provider"] == "stripe" and t["external_id"].startswith("cs_test_")
    assert bal(u) == before                               # nothing credited before payment
    form = stripe[0]["data"]
    assert form["line_items[0][price_data][unit_amount]"] == "5000"
    assert form["line_items[0][price_data][currency]"] == "brl"
    assert form["client_reference_id"] == str(t["id"])
    assert stripe[0]["headers"]["Idempotency-Key"] == f"tollbit-topup-{t['id']}"


def test_packs_report_payments_available(stripe):
    assert client.get("/api/v1/billing/packs").json()["payments_available"] is True


def test_stripe_error_marks_topup_failed(stripe, monkeypatch):
    monkeypatch.setattr(payments.httpx, "post", lambda *a, **k: FakeResp(400, {"error": {"message": "bad"}}))
    u = register()
    r = client.post("/api/v1/billing/topup", headers=h(u["api_key"]), json={"pack_index": 0})
    assert r.status_code == 502
    assert one("SELECT status FROM topups WHERE user_id = ? ORDER BY id DESC", (u["id"],))["status"] == "failed"


# ---------- webhook ----------
def test_signed_webhook_credits_pack_and_bonus_once(stripe):
    u = register()
    before = bal(u)
    data, t = start_checkout(u, pack_index=1)
    ev = completed_event(t["id"], t["external_id"], 5000)
    r = post_webhook(ev)
    assert r.status_code == 200 and r.json()["result"] == "credited"
    after = bal(u)
    assert after["balance_credits"] == before["balance_credits"] + 5000 + 250
    assert after["bonus_credits"] == before["bonus_credits"] + 250   # pack bonus is promotional
    assert one("SELECT status FROM topups WHERE id = ?", (t["id"],))["status"] == "paid"
    # Stripe retries deliveries: the same event must never credit twice
    r = post_webhook(ev)
    assert r.json()["result"] == "already_credited"
    assert bal(u) == after


def test_bad_signature_is_rejected(stripe):
    u = register()
    _, t = start_checkout(u)
    before = bal(u)
    assert post_webhook(completed_event(t["id"], t["external_id"], 1000), secret="whsec_wrong").status_code == 400
    assert post_webhook(completed_event(t["id"], t["external_id"], 1000), signature="t=1,v1=abc").status_code == 400
    assert bal(u) == before


def test_old_signature_is_rejected(stripe):
    u = register()
    _, t = start_checkout(u)
    r = post_webhook(completed_event(t["id"], t["external_id"], 1000), ts=int(time.time()) - 3600)
    assert r.status_code == 400


def test_amount_or_currency_mismatch_does_not_credit(stripe):
    u = register()
    _, t = start_checkout(u, pack_index=0)               # R$ 10
    before = bal(u)
    assert post_webhook(completed_event(t["id"], t["external_id"], 1)).json()["result"] == "amount_mismatch"
    assert post_webhook(completed_event(t["id"], t["external_id"], 1000, currency="usd")).json()["result"] == "amount_mismatch"
    assert bal(u) == before


def test_session_mismatch_does_not_credit(stripe):
    u = register()
    _, t = start_checkout(u, pack_index=0)
    before = bal(u)
    assert post_webhook(completed_event(t["id"], "cs_test_other", 1000)).json()["result"] == "session_mismatch"
    assert bal(u) == before


def test_async_payment_waits_for_confirmation(stripe):
    """Pix/boleto: 'completed' arrives unpaid, then 'async_payment_succeeded'."""
    u = register()
    _, t = start_checkout(u, pack_index=0)
    before = bal(u)
    r = post_webhook(completed_event(t["id"], t["external_id"], 1000, status="unpaid"))
    assert r.json()["result"] == "not_paid_yet" and bal(u) == before
    r = post_webhook(completed_event(t["id"], t["external_id"], 1000, etype="checkout.session.async_payment_succeeded"))
    assert r.json()["result"] == "credited"
    assert bal(u)["balance_credits"] == before["balance_credits"] + 1000


def test_webhook_is_off_without_stripe(monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "")
    r = client.post("/api/v1/billing/stripe/webhook", content=b"{}", headers={"Stripe-Signature": "t=1,v1=x"})
    assert r.status_code == 404


def test_secret_key_without_webhook_secret_keeps_stripe_off(monkeypatch):
    monkeypatch.setattr(config, "STRIPE_SECRET_KEY", "sk_test_fake")
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "")
    assert payments.stripe_enabled() is False
