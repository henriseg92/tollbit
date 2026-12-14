import os

# 1 credit = R$ 0.01 (one centavo)
CREDITS_PER_BRL = 100
SIGNUP_BONUS_CREDITS = 100          # free credits on signup (spendable, never withdrawable)
PLATFORM_FEE_PCT = 20               # fee on publisher-tool calls
REFERRAL_SHARE_PCT = 10             # referrer earns 10% of referred spend (snowball)
PUBLISHER_SHARE_PCT = 100 - PLATFORM_FEE_PCT
TOPUP_PACKS = [
    {"credits": 100,  "price_cents": 1000},   # R$ 10,00
    {"credits": 500,  "price_cents": 4500},   # R$ 45,00
    {"credits": 1000, "price_cents": 8000},   # R$ 80,00
    {"credits": 5000, "price_cents": 35000},  # R$ 350,00
]
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_MODE = "live" if STRIPE_SECRET_KEY else "demo"

# Demo payments add credits instantly without charging anyone. They must never
# be on in production (credits can be cashed out via withdrawals), so they are
# opt-in: set TOLLBIT_DEMO_PAYMENTS=1 only for local development / tests.
DEMO_PAYMENTS = os.environ.get("TOLLBIT_DEMO_PAYMENTS", "").strip().lower() in ("1", "true", "yes")

# Ledger kinds that represent money a user actually earned (and may withdraw).
EARNING_KINDS = ("publisher_earn", "referral_earn")
