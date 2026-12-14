"""Economics: the single source of truth for every number shown on the site,
in the API, in llms.txt and in the docs. Change values here, nowhere else.

Unit of account: 1 credit = R$ 0.01 (one centavo). Withdrawals pay exactly
that; other currencies are display-only conversions (app/currency.py).
"""
import os

CREDIT_VALUE_BRL_CENTS = 1          # 1 credit == 1 centavo
SIGNUP_BONUS_CREDITS = 100          # R$ 1.00 of promotional credit (spendable, never withdrawable)
PLATFORM_FEE_PCT = 20               # fee on publisher-tool calls (rounded down: publishers get >= 80%)
REFERRAL_SHARE_PCT = 10             # referrer earns 10% of what referrals spend with paid credits
PUBLISHER_SHARE_PCT = 100 - PLATFORM_FEE_PCT

# Packs are sold at face value (1 credit = R$ 0.01); bigger packs add
# promotional bonus credits, which behave like the signup bonus: spendable on
# calls, but they never generate publisher/referral earnings and never become
# withdrawable money.
TOPUP_PACKS = [
    {"credits": 1000,  "bonus": 0,    "price_cents": 1000},    # R$ 10
    {"credits": 5000,  "bonus": 250,  "price_cents": 5000},    # R$ 50  (+5%)
    {"credits": 10000, "bonus": 1000, "price_cents": 10000},   # R$ 100 (+10%)
    {"credits": 50000, "bonus": 7500, "price_cents": 50000},   # R$ 500 (+15%)
]
assert all(p["price_cents"] == p["credits"] * CREDIT_VALUE_BRL_CENTS for p in TOPUP_PACKS)

MIN_WITHDRAW_CREDITS = 2000         # R$ 20.00
# Earnings only become withdrawable after this many days, which leaves time to
# review abuse and to absorb card chargebacks once real payments go live.
EARNINGS_HOLD_DAYS = int(os.environ.get("TOLLBIT_EARNINGS_HOLD_DAYS", "7"))

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
# Signing secret of the Stripe webhook endpoint (whsec_...). Required with the
# secret key: credits are only added when a signed webhook confirms the payment.
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
STRIPE_MODE = "live" if (STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET) else "demo"

# Demo payments add credits instantly without charging anyone. They must never
# be on in production, so they are opt-in: set TOLLBIT_DEMO_PAYMENTS=1 only for
# local development / tests.
DEMO_PAYMENTS = os.environ.get("TOLLBIT_DEMO_PAYMENTS", "").strip().lower() in ("1", "true", "yes")

# Ledger kinds that represent money a user actually earned (and may withdraw).
EARNING_KINDS = ("publisher_earn", "referral_earn")


def brl(credits):
    """Credits -> BRL amount (float), for display and payouts."""
    return credits * CREDIT_VALUE_BRL_CENTS / 100.0
