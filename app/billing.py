import json, uuid
from app import db as _db
from app.db import db, execute, query, one, scalar, now
from app.config import (SIGNUP_BONUS_CREDITS, PLATFORM_FEE_PCT, REFERRAL_SHARE_PCT,
                        PUBLISHER_SHARE_PCT, TOPUP_PACKS, STRIPE_SECRET_KEY, STRIPE_MODE,
                        EARNING_KINDS)

# ---------- ledger ----------
def add_credits(user_id, delta, kind, note=None):
    """Move credits in/out of a user's balance and record it in the ledger.
    `total_earned_credits` only grows for real earnings (publisher/referral),
    never for top-ups, bonuses or refunds."""
    with db() as c:
        c.execute("UPDATE users SET balance_credits = balance_credits + ? WHERE id = ?", (delta, user_id))
        if delta > 0 and kind in EARNING_KINDS:
            c.execute("UPDATE users SET total_earned_credits = total_earned_credits + ? WHERE id = ?", (delta, user_id))
        c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                  (user_id, delta, kind, note, now()))


def withdrawable_credits(user_id):
    """Credits a user may cash out: what they earned (publisher + referral)
    minus what they already withdrew (pending or paid), capped by balance.
    Bonus and topped-up credits are spendable on calls but not withdrawable."""
    marks = ",".join("?" * len(EARNING_KINDS))
    earned = scalar(f"SELECT COALESCE(SUM(delta), 0) FROM ledger WHERE user_id = ? AND kind IN ({marks})",
                    (user_id, *EARNING_KINDS), default=0)
    withdrawn = scalar("SELECT COALESCE(SUM(credits), 0) FROM withdrawals WHERE user_id = ? AND status IN ('pending','paid')",
                       (user_id,), default=0)
    balance = scalar("SELECT balance_credits FROM users WHERE id = ?", (user_id,), default=0)
    return max(0, min(balance, earned - withdrawn))

def grant_signup_bonus(user_id):
    if SIGNUP_BONUS_CREDITS > 0:
        add_credits(user_id, SIGNUP_BONUS_CREDITS, "signup_bonus", "Welcome bonus")

# ---------- call billing ----------
def charge_for_call(user, tool):
    """Charge a user for calling a tool. Returns (ok, cost, fee, error).

    The debit is a single conditional UPDATE, so concurrent calls can never
    push a balance below zero."""
    price = int(tool["price_credits"])
    fee = 0
    if tool["kind"] == "publisher":
        fee = (price * PLATFORM_FEE_PCT) // 100
        owner_earn = price - fee
    else:
        owner_earn = 0  # builtin tools: full price is platform revenue
    with db() as c:
        cur = c.execute("UPDATE users SET balance_credits = balance_credits - ?, total_spent_credits = total_spent_credits + ? "
                        "WHERE id = ? AND balance_credits >= ?", (price, price, user["id"], price))
        if cur.rowcount == 0:
            return False, price, 0, "insufficient_credits"
        c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                  (user["id"], -price, "charge", f"call:{tool['slug']}", now()))
        # snowball engine 1: referral share (10% of the spend, forever)
        ref_row = c.execute("SELECT referred_by FROM users WHERE id = ?", (user["id"],)).fetchone()
        if ref_row and ref_row["referred_by"] and ref_row["referred_by"] != user["id"]:
            share = (price * REFERRAL_SHARE_PCT) // 100
            if share > 0:
                add_credits(ref_row["referred_by"], share, "referral_earn", f"{REFERRAL_SHARE_PCT}% of call by user #{user['id']}")
        # snowball engine 2: publisher earns on marketplace tools (not on their own calls)
        if tool["kind"] == "publisher" and tool["owner_id"] and owner_earn > 0 and tool["owner_id"] != user["id"]:
            add_credits(tool["owner_id"], owner_earn, "publisher_earn", f"tool:{tool['slug']} call")
        c.execute("UPDATE tools SET call_count = call_count + 1, revenue_credits = revenue_credits + ? WHERE id = ?",
                  (price, tool["id"]))
    return True, price, fee, None


def refund_call(user_id, tool, cost):
    """Undo a failed call: refund the caller and claw back what the call paid
    out to the publisher and the referrer, so failed calls move no money."""
    with db() as c:
        add_credits(user_id, cost, "refund", f"failed call:{tool['slug']}")
        c.execute("UPDATE users SET total_spent_credits = MAX(0, total_spent_credits - ?) WHERE id = ?", (cost, user_id))
        c.execute("UPDATE tools SET revenue_credits = MAX(0, revenue_credits - ?) WHERE id = ?", (cost, tool["id"]))
        ref_row = c.execute("SELECT referred_by FROM users WHERE id = ?", (user_id,)).fetchone()
        if ref_row and ref_row["referred_by"] and ref_row["referred_by"] != user_id:
            share = (cost * REFERRAL_SHARE_PCT) // 100
            if share > 0:
                _claw_back(c, ref_row["referred_by"], share, "referral_earn", f"refund: failed call by user #{user_id}")
        if tool["kind"] == "publisher" and tool["owner_id"] and tool["owner_id"] != user_id:
            owner_earn = cost - (cost * PLATFORM_FEE_PCT) // 100
            if owner_earn > 0:
                _claw_back(c, tool["owner_id"], owner_earn, "publisher_earn", f"refund: failed call to tool:{tool['slug']}")


def _claw_back(c, user_id, amount, kind, note):
    # recorded with the same earning kind (negative delta) so withdrawable_credits stays exact
    c.execute("UPDATE users SET balance_credits = balance_credits - ?, "
              "total_earned_credits = MAX(0, total_earned_credits - ?) WHERE id = ?", (amount, amount, user_id))
    c.execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
              (user_id, -amount, kind, note, now()))

def log_call(request_id, user_id, tool_id, ok, cost, fee, latency_ms, params, error=None):
    execute("INSERT INTO calls (request_id, user_id, tool_id, ok, cost_credits, fee_credits, latency_ms, params_json, error, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (request_id, user_id, tool_id, int(ok), cost, fee, latency_ms, json.dumps(params or {}), error, now()))

# ---------- topups ----------
def create_topup(user_id, pack):
    tid = execute("INSERT INTO topups (user_id, credits, amount_cents, provider, status, created_at) VALUES (?,?,?,?,?,?)",
                  (user_id, pack["credits"], pack["price_cents"], "demo" if STRIPE_MODE == "demo" else "stripe", "pending", now()))
    return tid

def confirm_topup(tid, provider="demo"):
    with db() as c:
        cur = c.execute("UPDATE topups SET status = 'paid', provider = ? WHERE id = ? AND status = 'pending'", (provider, tid))
        if cur.rowcount == 0:
            return False  # unknown or already confirmed: never credit twice
        t = dict(c.execute("SELECT * FROM topups WHERE id = ?", (tid,)).fetchone())
        add_credits(t["user_id"], t["credits"], "topup", f"pack {t['credits']} credits (R$ {t['amount_cents']/100:.2f})")
    return True

def platform_stats():
    total_calls = query("SELECT COUNT(*) AS n, SUM(cost_credits) AS credits, SUM(fee_credits) AS fees FROM calls")[0]
    topups = one("SELECT COUNT(*) AS n, SUM(amount_cents) AS cents FROM topups WHERE status = 'paid'")
    users = scalar("SELECT COUNT(*) FROM users", default=0)
    return {"total_calls": total_calls["n"] or 0, "call_credits": total_calls["credits"] or 0,
            "platform_fees": total_calls["fees"] or 0, "paid_topups": topups["n"] or 0,
            "revenue_cents": topups["cents"] or 0, "users": users}
