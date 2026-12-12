import json, uuid
from app import db as _db
from app.db import db, execute, query, one, scalar, now
from app.config import (SIGNUP_BONUS_CREDITS, PLATFORM_FEE_PCT, REFERRAL_SHARE_PCT,
                        PUBLISHER_SHARE_PCT, TOPUP_PACKS, STRIPE_SECRET_KEY, STRIPE_MODE)

# ---------- ledger ----------
def add_credits(user_id, delta, kind, note=None):
    with db() as c:
        c.execute("UPDATE users SET balance_credits = balance_credits + ? WHERE id = ?", (delta, user_id))
        if delta > 0:
            c.execute("UPDATE users SET total_earned_credits = total_earned_credits + ? WHERE id = ?", (delta, user_id))
        execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                (user_id, delta, kind, note, now()))

def grant_signup_bonus(user_id):
    if SIGNUP_BONUS_CREDITS > 0:
        add_credits(user_id, SIGNUP_BONUS_CREDITS, "signup_bonus", "Welcome bonus")

# ---------- call billing ----------
def charge_for_call(user, tool):
    """Charge a user for calling a tool. Returns (ok, cost, fee, error)."""
    price = int(tool["price_credits"])
    user = one("SELECT * FROM users WHERE id = ?", (user["id"],))
    if user["balance_credits"] < price:
        return False, price, 0, "insufficient_credits"
    fee = 0
    if tool["kind"] == "publisher":
        fee = (price * PLATFORM_FEE_PCT) // 100
        owner_earn = price - fee
    else:
        owner_earn = price  # builtin tools: full price is platform revenue
    with db() as c:
        c.execute("UPDATE users SET balance_credits = balance_credits - ?, total_spent_credits = total_spent_credits + ? WHERE id = ?",
                  (price, price, user["id"]))
        execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                (user["id"], -price, "charge", f"call:{tool['slug']}", now()))
        # snowball engine 1: referral share (10% of the spend, forever)
        ref_row = one("SELECT referred_by FROM users WHERE id = ?", (user["id"],))
        if ref_row and ref_row["referred_by"]:
            share = (price * REFERRAL_SHARE_PCT) // 100
            if share > 0:
                c.execute("UPDATE users SET balance_credits = balance_credits + ? WHERE id = ?", (share, ref_row["referred_by"]))
                execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                        (ref_row["referred_by"], share, "referral_earn", f"10% of call by user #{user['id']}", now()))
        # snowball engine 2: publisher earns on marketplace tools
        if tool["kind"] == "publisher" and tool["owner_id"]:
            c.execute("UPDATE users SET balance_credits = balance_credits + ? WHERE id = ?", (owner_earn, tool["owner_id"]))
            execute("INSERT INTO ledger (user_id, delta, kind, note, created_at) VALUES (?,?,?,?,?)",
                    (tool["owner_id"], owner_earn, "publisher_earn", f"tool:{tool['slug']} call", now()))
        execute("UPDATE tools SET call_count = call_count + 1, revenue_credits = revenue_credits + ? WHERE id = ?",
                (price, tool["id"]))
    return True, price, fee, None

def log_call(request_id, user_id, tool_id, ok, cost, fee, latency_ms, params, error=None):
    execute("INSERT INTO calls (request_id, user_id, tool_id, ok, cost_credits, fee_credits, latency_ms, params_json, error, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (request_id, user_id, tool_id, int(ok), cost, fee, latency_ms, json.dumps(params or {}), error, now()))

# ---------- topups ----------
def create_topup(user_id, pack):
    tid = execute("INSERT INTO topups (user_id, credits, amount_cents, provider, status, created_at) VALUES (?,?,?,?,?,?)",
                  (user_id, pack["credits"], pack["price_cents"], "demo" if STRIPE_MODE == "demo" else "stripe", "pending", now()))
    return tid

def confirm_topup(tid, provider="demo"):
    t = one("SELECT * FROM topups WHERE id = ?", (tid,))
    if not t or t["status"] != "pending":
        return False
    with db() as c:
        c.execute("UPDATE topups SET status = 'paid', provider = ? WHERE id = ?", (provider, tid))
    add_credits(t["user_id"], t["credits"], "topup", f"pack {t['credits']} credits (R$ {t['amount_cents']/100:.2f})")
    return True

def platform_stats():
    total_calls = query("SELECT COUNT(*) AS n, SUM(cost_credits) AS credits, SUM(fee_credits) AS fees FROM calls")[0]
    topups = one("SELECT COUNT(*) AS n, SUM(amount_cents) AS cents FROM topups WHERE status = 'paid'")
    users = scalar("SELECT COUNT(*) FROM users", default=0)
    return {"total_calls": total_calls["n"] or 0, "call_credits": total_calls["credits"] or 0,
            "platform_fees": total_calls["fees"] or 0, "paid_topups": topups["n"] or 0,
            "revenue_cents": topups["cents"] or 0, "users": users}
