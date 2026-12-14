# AGENTS.md — guide for AI coding agents working on Tollbit

Tollbit is a pay-per-call SaaS for AI agents: a marketplace where agents buy tool
calls with micro-credits and publishers sell their HTTP endpoints as paid tools.

This file tells code agents how the repo is laid out, how to run it locally, and
where the important pieces of the system live. Read it before making changes.

## Run it locally

Requirements: Python 3.12+ (works with 3.14).

```bash
pip install -r requirements-dev.txt
TOLLBIT_DEMO_PAYMENTS=1 python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 — the landing page, `/docs` (human docs), and
`/api/docs` (Swagger UI) should load. The SQLite database is created
automatically on first boot (see `app/schema.py`), seeded with built-in tools by
`app/tools_builtin.py`.

Tests: `pytest tests/` (see `tests/test_api.py`; `tests/conftest.py` enables demo
payments and disables rate limiting). CI runs them before every deploy.

## Stack

- Python 3.12 + FastAPI + Uvicorn
- SQLite (plain SQL, no ORM) via `app/db.py` helpers (`db()`, `execute`, `query`, `one`, `now`)
- Jinja2 templates in `templates/`, static assets in `static/`
- `httpx` for outbound publisher-tool calls

## Where things live

| Concern        | File / location                                  |
| -------------- | ------------------------------------------------ |
| HTTP routes    | `app/main.py` — all web pages + `/api/v1/*` API  |
| Config/packs   | `app/config.py` — credit value, fee %, top-up packs, Stripe mode |
| Payments       | `app/payments.py` — Stripe Checkout sessions + signed webhook (`POST /api/v1/billing/stripe/webhook`). Credits are only added by a verified webhook, never by the success redirect |
| Database       | `app/schema.py` (DDL), `app/db.py` (connection helpers) |
| Billing/ledger | `app/billing.py` — charges, refunds, top-ups, signup bonus, referral earnings |
| Outbound HTTP  | `app/net.py` — SSRF-safe requests (public hosts only, size cap) |
| Rate limiting  | `app/ratelimit.py` — in-memory limits for login / sign-up |
| Auth           | `app/security.py` — password hashing, key/token digests, API key generation (`tb_live_` prefix), referral codes. `app/auth.py` — hashed API-key lookup, sessions, admin check, key rotation |
| Withdrawals    | `app/withdrawals.py` — Pix payouts, Pix key validation, admin queue |
| i18n           | `app/i18n.py` + `app/i18n_extra.py` — en/pt/es strings (keep keys in parity); `app/currency.py` — display currencies |
| MCP server     | `app/mcp.py` — JSON-RPC 2.0 handler for `POST /mcp` |
| Built-in tools | `app/tools_builtin.py` — `time.now`, `text.stats`, `hash.text`, `url.fetch`, `wiki.search`, `currency.convert`, `weather.now` |
| Discovery      | `static/llms.txt`, `static/llms-full.txt`, `static/robots.txt`, `static/sitemap.xml` |

## Key domain concepts

- **Credits**: 1 credit = R$ 0.01. Tool prices are in credits. Signup grants a
  100-credit bonus (`SIGNUP_BONUS_CREDITS`). Bonus credits live in
  `users.bonus_credits`, are spent first and never generate publisher or
  referral earnings. Packs are sold at face value (`TOPUP_PACKS`).
- **Call flow** (`execute_call` in `app/main.py`): look up tool → charge credits
  (`billing.charge_for_call`) → execute (builtin or publisher proxy) → log the
  call → refund automatically on failure. Insufficient balance returns HTTP 402
  with an x402-style payment payload.
- **Tool kinds**: `builtin` (implemented in `app/tools_builtin.py`) and
  `publisher` (user-published HTTP endpoints). Every outbound request made on a
  user's behalf (publisher proxy, `url.fetch`) must go through
  `app/net.py:safe_request`, which blocks non-public hosts on every redirect hop.
- **Money rules**: charges are a single conditional UPDATE (no negative
  balances); a failed call refunds the caller *and* claws back the publisher
  and referral payouts (`billing.refund_call`). Only earned credits
  (`EARNING_KINDS`) older than `EARNINGS_HOLD_DAYS` are withdrawable
  (`billing.withdrawable_credits`). Top-ups
  are disabled unless a payment provider is configured or
  `TOLLBIT_DEMO_PAYMENTS=1`.
- **Fees**: publisher-tool calls pay a `PLATFORM_FEE_PCT` (20%) platform fee;
  referrers earn `REFERRAL_SHARE_PCT` (10%) of their referrals' spend.
- **Auth**: API-first. `Authorization: Bearer tb_live_...` wins over session
  cookies in `auth.current_user()`. Keys and session tokens are stored only as
  SHA-256 digests; never store or log a raw key. Cookie-authenticated unsafe
  requests must come from the same Origin (CSRF guard in `app/main.py`).

## Repo conventions

- No ORM migrations — schema changes go in `app/schema.py` (idempotent DDL).
- Keep new endpoints under `/api/v1/...` for machine consumption; HTML pages are
  Jinja2-rendered via `render(request, template, **ctx)`.
- Do not commit `data/` (SQLite DBs) or `.venv/` — both are gitignored.
- Text in user-facing repo files is English; UI strings come from the i18n dictionaries (en/pt/es).

## Machine-readable entry points

Agents and crawlers should prefer:

1. `GET /llms.txt` — concise platform map
2. `GET /llms-full.txt` — full guide with curl examples
3. `GET /.well-known/mcp/server-card.json` — MCP discovery card
4. `GET /api/openapi.json` — full OpenAPI schema
