"""Tollbit withdrawals — publishers/agents cash out their credits.

Economics: 1 credit = R$ 0.01 (CREDITS_PER_BRL=100 in app/config.py).
Minimum withdrawal: 2000 credits = R$ 20.

v1 flow (Pix manual):
  user requests -> credits debited atomically -> withdrawal 'pending'
  -> admin transfers via their bank app -> POST /admin/withdrawals/{id}/mark-paid
  -> if rejected, credits are refunded automatically.

Automation hooks: `PIX_GATEWAY` / STRIPE_CONNECT env placeholders below —
when a gateway is plugged in, the admin actions become gateway calls.
"""
import os
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional

from app import security
from app import billing
from app.db import db, execute, query, one, now

router = APIRouter()

SESSION_COOKIE = "tollbit_session"  # keep in sync with app.main.SESSION_COOKIE
MIN_WITHDRAW_CREDITS = 2000          # R$ 20,00 (1 credit = R$ 0.01)

# Future automation: set these and the admin mark-paid/reject endpoints can be
# wired to a real gateway instead of manual transfer.
PIX_GATEWAY = os.environ.get("TOLLBIT_PIX_GATEWAY", "")

SCHEMA = """
CREATE TABLE IF NOT EXISTS withdrawals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  credits INTEGER NOT NULL,
  amount_cents INTEGER NOT NULL,
  method TEXT NOT NULL DEFAULT 'pix',
  pix_key TEXT,
  stripe_account TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  admin_note TEXT,
  external_id TEXT,
  created_at TEXT NOT NULL,
  processed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_withdrawals_user ON withdrawals(user_id);
CREATE INDEX IF NOT EXISTS idx_withdrawals_status ON withdrawals(status);
"""

def init_withdrawals_db():
    with db() as c:
        c.executescript(SCHEMA)

# ---------- auth helpers (mirror app.main behavior without circular import) ----------
def _get_user(request):
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        key = auth[7:].strip()
        if key.startswith(security.API_PREFIX):
            return one("SELECT * FROM users WHERE api_key = ?", (key,))
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        row = one("SELECT * FROM sessions WHERE token = ?", (token,))
        if row and row["expires_at"] >= now():
            return one("SELECT * FROM users WHERE id = ?", (row["user_id"],))
    return None

def _user(request):
    u = _get_user(request)
    if not u:
        raise HTTPException(401, "missing or invalid API key / session")
    return u

def _admin(u):
    if u["is_admin"]:
        return True
    emails = [e.strip() for e in os.environ.get("TOLLBIT_ADMIN_EMAILS", "").split(",") if e.strip()]
    return u["email"] in emails

def require_admin(request):
    u = _user(request)
    if not _admin(u):
        raise HTTPException(403, "admin only")
    return u

def _amount_cents(credits):
    return credits  # CREDITS_PER_BRL = 100 -> 1 credit == 1 centavo

def _serialize(w):
    w = dict(w)
    # never leak full keys to non-owners in listings
    if w.get("pix_key"):
        k = w["pix_key"]
        w["pix_key"] = k[:3] + "***" + k[-2:] if len(k) > 5 else "***"
    return w

# ---------- publisher-side API ----------
class WithdrawIn(BaseModel):
    credits: int
    method: str = "pix"          # pix | stripe
    pix_key: Optional[str] = None
    stripe_account: Optional[str] = None

@router.post("/api/v1/withdrawals")
def create_withdrawal(request: Request, body: WithdrawIn):
    user = _user(request)
    method = body.method.strip().lower()
    if method not in ("pix", "stripe"):
        raise HTTPException(400, "method must be 'pix' or 'stripe'")
    credits = int(body.credits)
    if credits < MIN_WITHDRAW_CREDITS:
        raise HTTPException(400, f"minimum withdrawal is {MIN_WITHDRAW_CREDITS} credits (R$ {MIN_WITHDRAW_CREDITS/100:.2f})")
    pix_key = (body.pix_key or "").strip()[:140] or None
    stripe_account = (body.stripe_account or "").strip()[:140] or None
    if method == "pix" and not pix_key:
        raise HTTPException(400, "pix_key is required for method=pix")
    if method == "stripe" and not stripe_account:
        raise HTTPException(400, "stripe_account is required for method=stripe")
    pending = one("SELECT id FROM withdrawals WHERE user_id = ? AND status = 'pending'", (user["id"],))
    if pending:
        raise HTTPException(409, f"you already have a pending withdrawal (#{pending['id']}); wait for it to be processed")
    with db() as c:
        # only earned credits (publisher/referral) can be cashed out; bonus and
        # topped-up credits are spendable on calls only
        available = billing.withdrawable_credits(user["id"])
        if credits > available:
            raise HTTPException(402, f"insufficient_withdrawable_credits: you can withdraw up to {available} credits "
                                     "(only credits earned from your tools and referrals are withdrawable)")
        cur = c.execute("UPDATE users SET balance_credits = balance_credits - ? WHERE id = ? AND balance_credits >= ?",
                        (credits, user["id"], credits))
        if cur.rowcount == 0:
            raise HTTPException(402, "insufficient_credits")
        wid = c.execute(
            "INSERT INTO withdrawals (user_id, credits, amount_cents, method, pix_key, stripe_account, status, created_at) "
            "VALUES (?,?,?,?,?,?, 'pending', ?)",
            (user["id"], credits, _amount_cents(credits), method, pix_key, stripe_account, now())).lastrowid
        c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                  (user["id"], -credits, "withdrawal", f"withdrawal #{wid} ({method})", now()))
    return {"withdrawal_id": wid, "status": "pending", "credits": credits,
            "amount_brl": credits / 100.0, "method": method,
            "note": "Pix payouts are processed manually by the platform within 48h; you will receive the transfer and this will be marked paid."}

@router.get("/api/v1/withdrawals")
def list_withdrawals(request: Request, limit: int = 50):
    user = _user(request)
    rows = query("SELECT * FROM withdrawals WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user["id"], max(1, min(limit, 500))))
    return {"min_withdrawal_credits": MIN_WITHDRAW_CREDITS,
            "withdrawable_credits": billing.withdrawable_credits(user["id"]),
            "withdrawals": [_serialize(r) for r in rows]}

# ---------- admin API ----------
@router.get("/api/v1/admin/withdrawals")
def admin_list(request: Request, status: str = "pending", limit: int = 100):
    require_admin(request)
    if status != "all":
        rows = query("SELECT w.*, u.email FROM withdrawals w JOIN users u ON u.id = w.user_id "
                     "WHERE w.status = ? ORDER BY w.id ASC LIMIT ?", (status, max(1, min(limit, 500))))
    else:
        rows = query("SELECT w.*, u.email FROM withdrawals w JOIN users u ON u.id = w.user_id "
                     "ORDER BY w.id DESC LIMIT ?", (max(1, min(limit, 500)),))
    return {"withdrawals": [dict(r) for r in rows]}

@router.post("/api/v1/admin/withdrawals/{wid}/mark-paid")
def admin_mark_paid(request: Request, wid: int, external_id: Optional[str] = None):
    require_admin(request)
    w = one("SELECT * FROM withdrawals WHERE id = ?", (wid,))
    if not w:
        raise HTTPException(404, "withdrawal not found")
    with db() as c:
        cur = c.execute("UPDATE withdrawals SET status = 'paid', processed_at = ?, external_id = ? WHERE id = ? AND status = 'pending'",
                        (now(), (external_id or "").strip()[:200] or None, wid))
        if cur.rowcount == 0:
            raise HTTPException(409, f"withdrawal is already '{w['status']}'")
        c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                  (w["user_id"], 0, "withdrawal_paid", f"withdrawal #{wid} paid via {w['method']}", now()))
    return {"withdrawal_id": wid, "status": "paid"}

@router.post("/api/v1/admin/withdrawals/{wid}/reject")
async def admin_reject(request: Request, wid: int, reason: Optional[str] = None):
    require_admin(request)
    if reason is None:
        # the admin page sends {"reason": "..."} as JSON
        try:
            data = await request.json()
            reason = data.get("reason") if isinstance(data, dict) else (data if isinstance(data, str) else None)
        except Exception:
            reason = None
    reason = (reason or "").strip()[:500]
    w = one("SELECT * FROM withdrawals WHERE id = ?", (wid,))
    if not w:
        raise HTTPException(404, "withdrawal not found")
    with db() as c:
        cur = c.execute("UPDATE withdrawals SET status = 'rejected', admin_note = ?, processed_at = ? WHERE id = ? AND status = 'pending'",
                        (reason, now(), wid))
        if cur.rowcount == 0:
            raise HTTPException(409, f"withdrawal is already '{w['status']}'")
        billing.add_credits(w["user_id"], w["credits"], "withdrawal_refund", f"withdrawal #{wid} rejected: {reason or 'no reason given'}")
    return {"withdrawal_id": wid, "status": "rejected", "refunded_credits": w["credits"]}