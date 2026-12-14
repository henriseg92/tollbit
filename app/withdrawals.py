"""Tollbit withdrawals: publishers and referrers cash out what they earned.

Economics (app/config.py): 1 credit = R$ 0.01, minimum MIN_WITHDRAW_CREDITS.
Only earnings older than EARNINGS_HOLD_DAYS are withdrawable; signup bonus,
pack bonus and topped-up credits can only be spent on calls.

Methods: Pix (Brazilian bank accounts) and PayPal (everyone else; sent in
USD at the day's rate). Both are paid manually by the admin.

Flow (manual): the user requests -> credits are debited atomically ->
withdrawal 'pending' -> the admin pays it from the bank app ->
POST /api/v1/admin/withdrawals/{id}/mark-paid. A rejection refunds the credits.
"""
import re
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional

from app import auth
from app import billing
from app import currency
from app.config import MIN_WITHDRAW_CREDITS, brl
from app.db import db, execute, query, one, now

router = APIRouter()

# Pix key formats: CPF, CNPJ, e-mail, phone (+55...), random key (EVP/UUID)
_PIX_PATTERNS = (
    re.compile(r"^\d{11}$"),                                   # CPF (digits only)
    re.compile(r"^\d{14}$"),                                   # CNPJ (digits only)
    re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$"),           # e-mail
    re.compile(r"^\+55[1-9]{2}(9\d{8}|[2-5]\d{7})$"),            # phone (mobile or landline)
    re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"),  # random key
)


def normalize_pix_key(raw):
    """Return the Pix key in canonical form, or None when it is not valid."""
    key = (raw or "").strip()
    if "@" in key:
        key = key.lower()
    elif re.fullmatch(r"[0-9a-fA-F-]{36}", key):
        key = key.lower()
    else:
        digits = re.sub(r"[^\d+]", "", key)
        if digits.startswith("+"):
            key = digits
        elif len(digits) in (10, 11) and not _valid_cpf(digits):
            key = "+55" + digits      # formatted phone without +55
        else:
            key = digits
    if len(key) > 77 or not any(p.match(key) for p in _PIX_PATTERNS):
        return None
    if re.fullmatch(r"\d{11}", key) and not _valid_cpf(key):
        return None
    return key


def _valid_cpf(d):
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if (s * 10 % 11) % 10 != int(d[n]):
            return False
    return True


SCHEMA = """
CREATE TABLE IF NOT EXISTS withdrawals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  credits INTEGER NOT NULL,
  amount_cents INTEGER NOT NULL,
  method TEXT NOT NULL DEFAULT 'pix',
  pix_key TEXT,
  paypal_email TEXT,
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

METHODS = ("pix", "paypal")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def normalize_paypal_email(raw):
    v = (raw or "").strip().lower()
    return v if len(v) <= 254 and _EMAIL.match(v) else None


def init_withdrawals_db():
    with db() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(withdrawals)")}
        if "paypal_email" not in cols:      # databases created before PayPal payouts
            c.execute("ALTER TABLE withdrawals ADD COLUMN paypal_email TEXT")

# ---------- auth helpers ----------
def _user(request):
    u = auth.current_user(request)
    if not u:
        raise HTTPException(401, "missing or invalid API key / session")
    return u


def require_admin(request):
    u = _user(request)
    if not auth.is_admin(u):
        raise HTTPException(403, "admin only")
    return u


def _amount_cents(credits):
    return int(round(brl(credits) * 100))


def _serialize(w):
    w = dict(w)
    # never leak full keys to non-owners in listings
    for field in ("pix_key", "paypal_email"):
        k = w.get(field)
        if k:
            w[field] = k[:3] + "***" + k[-2:] if len(k) > 5 else "***"
    return w

# ---------- publisher-side API ----------
class WithdrawIn(BaseModel):
    credits: int
    method: str = "pix"          # "pix" (Brazilian bank accounts) or "paypal" (international)
    pix_key: Optional[str] = None
    paypal_email: Optional[str] = None

@router.post("/api/v1/withdrawals")
def create_withdrawal(request: Request, body: WithdrawIn):
    user = _user(request)
    method = (body.method or "pix").strip().lower()
    if method not in METHODS:
        raise HTTPException(400, "method must be 'pix' (Brazilian bank accounts) or 'paypal' (international)")
    credits = int(body.credits)
    if credits < MIN_WITHDRAW_CREDITS:
        raise HTTPException(400, f"minimum withdrawal is {MIN_WITHDRAW_CREDITS} credits (R$ {brl(MIN_WITHDRAW_CREDITS):.2f})")
    pix_key = paypal_email = None
    if method == "pix":
        pix_key = normalize_pix_key(body.pix_key)
        if not pix_key:
            raise HTTPException(400, "invalid pix_key: use a CPF, CNPJ, e-mail, phone (+55...) or random key")
    else:
        paypal_email = normalize_paypal_email(body.paypal_email)
        if not paypal_email:
            raise HTTPException(400, "invalid paypal_email: use the e-mail of your PayPal account")
    stripe_account = None
    pending = one("SELECT id FROM withdrawals WHERE user_id = ? AND status = 'pending'", (user["id"],))
    if pending:
        raise HTTPException(409, f"you already have a pending withdrawal (#{pending['id']}); wait for it to be processed")
    with db() as c:
        # only earned credits (publisher/referral) can be cashed out; bonus and
        # topped-up credits are spendable on calls only
        available = billing.withdrawable_credits(user["id"])
        if credits > available:
            raise HTTPException(402, f"insufficient_withdrawable_credits: you can withdraw up to {available} credits "
                                     "(only earnings from your tools and referrals, after the hold period, are withdrawable)")
        cur = c.execute("UPDATE users SET balance_credits = balance_credits - ? WHERE id = ? AND balance_credits >= ?",
                        (credits, user["id"], credits))
        if cur.rowcount == 0:
            raise HTTPException(402, "insufficient_credits")
        wid = c.execute(
            "INSERT INTO withdrawals (user_id, credits, amount_cents, method, pix_key, paypal_email, stripe_account, status, created_at) "
            "VALUES (?,?,?,?,?,?,?, 'pending', ?)",
            (user["id"], credits, _amount_cents(credits), method, pix_key, paypal_email, stripe_account, now())).lastrowid
        c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                  (user["id"], -credits, "withdrawal", f"withdrawal #{wid} ({method})", now()))
    out = {"withdrawal_id": wid, "status": "pending", "credits": credits,
           "amount_brl": brl(credits), "method": method}
    if method == "paypal":
        out["amount_usd_estimate"] = round(currency.brl_to(brl(credits), "USD"), 2)
        out["note"] = ("PayPal payouts are sent in USD at the day's rate, reviewed and paid manually within "
                       "2 business days; PayPal's own receiving and conversion fees may apply.")
    else:
        out["note"] = "Pix payouts are reviewed and paid manually within 2 business days; the status changes to 'paid' once sent."
    return out

@router.get("/api/v1/withdrawals")
def list_withdrawals(request: Request, limit: int = 50):
    user = _user(request)
    rows = query("SELECT * FROM withdrawals WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user["id"], max(1, min(limit, 500))))
    _, on_hold = billing.earnings_summary(user["id"])
    return {"min_withdrawal_credits": MIN_WITHDRAW_CREDITS,
            "withdrawable_credits": billing.withdrawable_credits(user["id"]),
            "earnings_on_hold_credits": on_hold,
            "withdrawals": [_serialize(r) for r in rows]}

# ---------- admin API ----------
@router.get("/api/v1/admin/withdrawals")
def admin_list(request: Request, status: str = "pending", limit: int = 100):
    require_admin(request)
    if status not in ("all", "pending", "paid", "rejected"):
        raise HTTPException(400, "status must be all, pending, paid or rejected")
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