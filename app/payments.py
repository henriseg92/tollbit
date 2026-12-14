"""Stripe Checkout for credit packs.

Flow:
1. POST /api/v1/billing/topup creates a pending top-up and a Stripe Checkout
   Session (hosted payment page) and returns its `checkout_url`.
2. The buyer pays on Stripe.
3. Stripe calls POST /api/v1/billing/stripe/webhook. We verify the signature,
   check that the session, amount and currency match the pending top-up, and
   only then credit the account (billing.confirm_topup is idempotent, so a
   webhook delivered twice never credits twice).

Credits are NEVER added from the success redirect: the browser can be faked,
the signed webhook cannot.

Stripe is called over plain HTTPS with httpx (no SDK dependency).
"""
import hashlib
import hmac
import json
import logging
import time

import httpx

from app import config
from app.config import TOPUP_PACKS
from app.db import one, execute

log = logging.getLogger("tollbit.payments")

STRIPE_API = "https://api.stripe.com/v1"
SIGNATURE_TOLERANCE_S = 300   # reject webhooks signed more than 5 minutes ago (replay protection)


class PaymentError(Exception):
    pass


def stripe_enabled():
    """Real checkout needs both keys: without the webhook secret nothing could
    ever be confirmed, so buyers would pay and never get credits."""
    return bool(config.STRIPE_SECRET_KEY and config.STRIPE_WEBHOOK_SECRET)


def pack_bonus(credits):
    for p in TOPUP_PACKS:
        if p["credits"] == credits:
            return p["bonus"]
    return 0


def create_checkout(topup_id, user, pack, site_url):
    """Create a Stripe Checkout Session for a pending top-up. Returns (session_id, url)."""
    total = pack["credits"] + pack["bonus"]
    form = {
        "mode": "payment",
        "client_reference_id": str(topup_id),
        "customer_email": user["email"],
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": "brl",
        "line_items[0][price_data][unit_amount]": str(pack["price_cents"]),
        "line_items[0][price_data][product_data][name]": f"Tollbit: {total:,} créditos".replace(",", "."),
        "metadata[topup_id]": str(topup_id),
        "metadata[user_id]": str(user["id"]),
        "success_url": f"{site_url}/dashboard?topup=success",
        "cancel_url": f"{site_url}/dashboard?topup=cancel",
    }
    try:
        r = httpx.post(f"{STRIPE_API}/checkout/sessions", data=form,
                       auth=(config.STRIPE_SECRET_KEY, ""),
                       headers={"Idempotency-Key": f"tollbit-topup-{topup_id}"}, timeout=20)
    except httpx.HTTPError as e:
        raise PaymentError(f"could not reach Stripe: {e.__class__.__name__}") from e
    if r.status_code >= 400:
        msg = (r.json().get("error") or {}).get("message", "") if r.headers.get("content-type", "").startswith("application/json") else ""
        log.error("Stripe checkout failed for top-up %s: %s %s", topup_id, r.status_code, msg)
        raise PaymentError("payment provider rejected the checkout")
    data = r.json()
    execute("UPDATE topups SET external_id = ? WHERE id = ?", (data["id"], topup_id))
    return data["id"], data["url"]


def verify_signature(payload: bytes, header: str, secret: str, now=None):
    """Check a Stripe-Signature header (t=...,v1=...). Raises PaymentError if invalid."""
    if not header or not secret:
        raise PaymentError("missing signature")
    parts = {}
    for item in header.split(","):
        k, _, v = item.strip().partition("=")
        parts.setdefault(k, []).append(v)
    try:
        ts = int(parts.get("t", [""])[0])
    except ValueError:
        raise PaymentError("bad signature timestamp")
    if abs((now or time.time()) - ts) > SIGNATURE_TOLERANCE_S:
        raise PaymentError("signature too old")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", [])):
        raise PaymentError("signature mismatch")


def handle_event(event, confirm):
    """Apply a verified Stripe event. `confirm(topup_id, provider, bonus)` credits
    the account. Returns a short status string (for logs and tests)."""
    etype = event.get("type")
    if etype not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        if etype in ("charge.dispute.created", "charge.refunded"):
            log.warning("Stripe %s: review manually in the Stripe dashboard (%s)", etype,
                        (event.get("data") or {}).get("object", {}).get("id"))
        return "ignored"
    session = (event.get("data") or {}).get("object") or {}
    if session.get("payment_status") != "paid":
        return "not_paid_yet"   # e.g. boleto/Pix pending: async_payment_succeeded comes later
    try:
        tid = int(session.get("client_reference_id") or (session.get("metadata") or {}).get("topup_id"))
    except (TypeError, ValueError):
        log.error("Stripe session %s has no top-up reference", session.get("id"))
        return "unknown_topup"
    t = one("SELECT * FROM topups WHERE id = ?", (tid,))
    if not t:
        return "unknown_topup"
    if t["external_id"] and t["external_id"] != session.get("id"):
        log.error("Stripe session %s does not match top-up %s", session.get("id"), tid)
        return "session_mismatch"
    if session.get("amount_total") != t["amount_cents"] or (session.get("currency") or "").lower() != "brl":
        log.error("Stripe amount mismatch on top-up %s: got %s %s, expected %s brl", tid,
                  session.get("amount_total"), session.get("currency"), t["amount_cents"])
        return "amount_mismatch"
    if not t["external_id"]:
        execute("UPDATE topups SET external_id = ? WHERE id = ?", (session.get("id"), tid))
    return "credited" if confirm(tid, provider="stripe", bonus=pack_bonus(t["credits"])) else "already_credited"


def parse_event(payload: bytes):
    try:
        return json.loads(payload)
    except ValueError as e:
        raise PaymentError("invalid JSON") from e
