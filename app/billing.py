"""Money engine: ledger, call charges, refunds, top-ups and withdrawable balance.

Rules (all numbers live in app/config.py):
- users.balance_credits is the total spendable balance; users.bonus_credits is
  the promotional part of it (signup bonus, pack bonus). Calls spend bonus
  first. Bonus credits never generate publisher or referral earnings, so fake
  accounts cannot turn free credits into withdrawable money.
- Publisher earnings and referral shares are computed on the *paid* part of a
  call only, rounded down. A failed call refunds the caller and claws back
  every payout it generated.
- Only earnings older than EARNINGS_HOLD_DAYS can be withdrawn.
"""
import json, time
from app.db import db, execute, query, one, scalar, now
from app.config import (SIGNUP_BONUS_CREDITS, PLATFORM_FEE_PCT, REFERRAL_SHARE_PCT,
                        STRIPE_MODE, EARNING_KINDS, EARNINGS_HOLD_DAYS, brl)


# ---------- ledger ----------
def add_credits(user_id, delta, kind, note=None, bonus=False):
    """Move credits in/out of a user's balance and record it in the ledger.
    `bonus=True` marks positive credits as promotional (non-earning).
    `total_earned_credits` only grows for real earnings (publisher/referral)."""
    with db() as c:
        c.execute("UPDATE users SET balance_credits = balance_credits + ? WHERE id = ?", (delta, user_id))
        if bonus and delta > 0:
            c.execute("UPDATE users SET bonus_credits = bonus_credits + ? WHERE id = ?", (delta, user_id))
        if delta > 0 and kind in EARNING_KINDS:
            c.execute("UPDATE users SET total_earned_credits = total_earned_credits + ? WHERE id = ?", (delta, user_id))
        c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                  (user_id, delta, kind, note, now()))


def _hold_cutoff():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - EARNINGS_HOLD_DAYS * 86400))


def earnings_summary(user_id):
    """(matured, on_hold): earnings already withdrawable vs. still in the hold
    period. Claw-backs (negative rows) always count immediately."""
    marks = ",".join("?" * len(EARNING_KINDS))
    cutoff = _hold_cutoff()
    matured = scalar(f"SELECT COALESCE(SUM(delta), 0) FROM ledger WHERE user_id = ? AND kind IN ({marks}) "
                     "AND (delta < 0 OR created_at <= ?)", (user_id, *EARNING_KINDS, cutoff), default=0)
    on_hold = scalar(f"SELECT COALESCE(SUM(delta), 0) FROM ledger WHERE user_id = ? AND kind IN ({marks}) "
                     "AND delta > 0 AND created_at > ?", (user_id, *EARNING_KINDS, cutoff), default=0)
    return matured, on_hold


def withdrawable_credits(user_id):
    """Credits a user may cash out: matured earnings minus what was already
    withdrawn (pending or paid), capped by the non-bonus balance."""
    matured, _ = earnings_summary(user_id)
    withdrawn = scalar("SELECT COALESCE(SUM(credits), 0) FROM withdrawals WHERE user_id = ? AND status IN ('pending','paid')",
                       (user_id,), default=0)
    row = one("SELECT balance_credits, bonus_credits FROM users WHERE id = ?", (user_id,)) or {}
    paid_balance = (row.get("balance_credits") or 0) - (row.get("bonus_credits") or 0)
    return max(0, min(paid_balance, matured - withdrawn))


def grant_signup_bonus(user_id):
    if SIGNUP_BONUS_CREDITS > 0:
        add_credits(user_id, SIGNUP_BONUS_CREDITS, "signup_bonus", "Welcome bonus", bonus=True)


def split_payouts(tool, paid_part, caller_id, referred_by):
    """Who earns what from the paid part of a call. Returns (fee, owner_earn, referral)."""
    fee = owner_earn = referral = 0
    if tool["kind"] == "publisher":
        fee = (paid_part * PLATFORM_FEE_PCT) // 100
        if tool["owner_id"] and tool["owner_id"] != caller_id:
            owner_earn = paid_part - fee
    if referred_by and referred_by != caller_id:
        referral = (paid_part * REFERRAL_SHARE_PCT) // 100
    return fee, owner_earn, referral


# ---------- call billing ----------
def charge_for_call(user, tool):
    """Charge a user for calling a tool. Returns (ok, cost, fee, bonus_used, error).

    The debit is one conditional UPDATE (taken first, so it also locks the
    row for this transaction): concurrent calls can never go below zero."""
    price = int(tool["price_credits"])
    with db() as c:
        cur = c.execute("UPDATE users SET balance_credits = balance_credits - ?, total_spent_credits = total_spent_credits + ? "
                        "WHERE id = ? AND balance_credits >= ?", (price, price, user["id"], price))
        if cur.rowcount == 0:
            return False, price, 0, 0, "insufficient_credits"
        row = c.execute("SELECT bonus_credits, referred_by FROM users WHERE id = ?", (user["id"],)).fetchone()
        bonus_used = min(row["bonus_credits"], price)
        if bonus_used:
            c.execute("UPDATE users SET bonus_credits = bonus_credits - ? WHERE id = ?", (bonus_used, user["id"]))
        paid_part = price - bonus_used
        c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                  (user["id"], -price, "charge",
                   f"call:{tool['slug']}" + (f" ({bonus_used} bonus)" if bonus_used else ""), now()))
        fee, owner_earn, referral = split_payouts(tool, paid_part, user["id"], row["referred_by"])
        if referral > 0:
            add_credits(row["referred_by"], referral, "referral_earn", f"{REFERRAL_SHARE_PCT}% of a call by a referral")
        if owner_earn > 0:
            add_credits(tool["owner_id"], owner_earn, "publisher_earn", f"tool:{tool['slug']} call")
        c.execute("UPDATE tools SET call_count = call_count + 1, revenue_credits = revenue_credits + ? WHERE id = ?",
                  (price, tool["id"]))
    return True, price, fee, bonus_used, None


def refund_call(user_id, tool, cost, bonus_used=0):
    """Undo a failed call: refund the caller (bonus goes back to the bonus
    bucket) and claw back the publisher and referral payouts."""
    paid_part = cost - bonus_used
    with db() as c:
        add_credits(user_id, cost, "refund", f"failed call:{tool['slug']}")
        if bonus_used:
            c.execute("UPDATE users SET bonus_credits = bonus_credits + ? WHERE id = ?", (bonus_used, user_id))
        c.execute("UPDATE users SET total_spent_credits = MAX(0, total_spent_credits - ?) WHERE id = ?", (cost, user_id))
        c.execute("UPDATE tools SET revenue_credits = MAX(0, revenue_credits - ?), call_count = MAX(0, call_count - 1) "
                  "WHERE id = ?", (cost, tool["id"]))
        ref_row = c.execute("SELECT referred_by FROM users WHERE id = ?", (user_id,)).fetchone()
        _, owner_earn, referral = split_payouts(tool, paid_part, user_id, ref_row["referred_by"] if ref_row else None)
        if referral > 0:
            _claw_back(c, ref_row["referred_by"], referral, "referral_earn", "refund: failed call by a referral")
        if owner_earn > 0:
            _claw_back(c, tool["owner_id"], owner_earn, "publisher_earn", f"refund: failed call to tool:{tool['slug']}")


def _claw_back(c, user_id, amount, kind, note):
    # same earning kind with a negative delta, so withdrawable_credits stays exact
    c.execute("UPDATE users SET balance_credits = balance_credits - ?, "
              "total_earned_credits = MAX(0, total_earned_credits - ?) WHERE id = ?", (amount, amount, user_id))
    c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
              (user_id, -amount, kind, note, now()))


def log_call(request_id, user_id, tool_id, ok, cost, fee, latency_ms, params, error=None):
    # only parameter *names* are stored: values may contain the caller's private data
    keys = sorted(str(k)[:64] for k in (params or {}).keys())[:50]
    execute("INSERT INTO calls (request_id, user_id, tool_id, ok, cost_credits, fee_credits, latency_ms, params_json, error, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (request_id, user_id, tool_id, int(ok), cost, fee, latency_ms, json.dumps(keys), error, now()))


# ---------- top-ups ----------
def create_topup(user_id, pack, provider=None):
    return execute("INSERT INTO topups (user_id, credits, amount_cents, provider, status, created_at) VALUES (?,?,?,?,?,?)",
                   (user_id, pack["credits"], pack["price_cents"], provider or ("demo" if STRIPE_MODE == "demo" else "stripe"),
                    "pending", now()))


def confirm_topup(tid, provider="demo", bonus=0):
    with db() as c:
        cur = c.execute("UPDATE topups SET status = 'paid', provider = ? WHERE id = ? AND status = 'pending'", (provider, tid))
        if cur.rowcount == 0:
            return False  # unknown or already confirmed: never credit twice
        t = dict(c.execute("SELECT * FROM topups WHERE id = ?", (tid,)).fetchone())
        add_credits(t["user_id"], t["credits"], "topup", f"pack {t['credits']} credits (R$ {t['amount_cents']/100:.2f})")
        if bonus > 0:
            add_credits(t["user_id"], bonus, "topup_bonus", f"pack bonus for top-up #{tid}", bonus=True)
    return True


def platform_stats():
    calls = one("SELECT COUNT(*) AS n, SUM(cost_credits) AS credits, SUM(fee_credits) AS fees FROM calls WHERE ok = 1") or {}
    topups = one("SELECT COUNT(*) AS n, SUM(amount_cents) AS cents FROM topups WHERE status = 'paid'") or {}
    users = scalar("SELECT COUNT(*) FROM users", default=0)
    tools = scalar("SELECT COUNT(*) FROM tools WHERE active = 1", default=0)
    return {"total_calls": calls.get("n") or 0, "call_credits": calls.get("credits") or 0,
            "platform_fees": calls.get("fees") or 0, "paid_topups": topups.get("n") or 0,
            "revenue_cents": topups.get("cents") or 0, "users": users, "tools": tools}
