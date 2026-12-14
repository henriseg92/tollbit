from app.db import db, execute, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  name TEXT,
  api_key TEXT UNIQUE,
  referral_code TEXT UNIQUE,
  referred_by INTEGER,
  balance_credits INTEGER NOT NULL DEFAULT 0,
  total_spent_credits INTEGER NOT NULL DEFAULT 0,
  total_earned_credits INTEGER NOT NULL DEFAULT 0,
  is_admin INTEGER NOT NULL DEFAULT 0,
  stripe_customer_id TEXT,
  locale TEXT DEFAULT 'en',
  currency TEXT DEFAULT 'USD',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tools (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  description TEXT,
  category TEXT DEFAULT 'general',
  price_credits INTEGER NOT NULL DEFAULT 0,
  kind TEXT NOT NULL DEFAULT 'builtin',
  owner_id INTEGER,
  endpoint_url TEXT,
  endpoint_method TEXT DEFAULT 'POST',
  body_template TEXT,
  headers_json TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  call_count INTEGER NOT NULL DEFAULT 0,
  revenue_credits INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id TEXT NOT NULL,
  user_id INTEGER NOT NULL,
  tool_id INTEGER NOT NULL,
  ok INTEGER NOT NULL,
  cost_credits INTEGER NOT NULL,
  fee_credits INTEGER NOT NULL DEFAULT 0,
  latency_ms INTEGER,
  params_json TEXT,
  error TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  delta INTEGER NOT NULL,
  kind TEXT NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topups (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  credits INTEGER NOT NULL,
  amount_cents INTEGER NOT NULL,
  provider TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  external_id TEXT,
  created_at TEXT NOT NULL
);
"""

def init_schema():
    with db() as c:
        c.executescript(SCHEMA)
        _migrate_i18n_columns(c)


def _migrate_i18n_columns(conn):
    """Idempotent migration: add locale/currency columns to existing databases.
    Wrapped in try/except so an existing data/tollbit.db never breaks startup."""
    for col, ddl in (
        ("locale", "ALTER TABLE users ADD COLUMN locale TEXT DEFAULT 'en'"),
        ("currency", "ALTER TABLE users ADD COLUMN currency TEXT DEFAULT 'USD'"),
    ):
        try:
            conn.execute(ddl)
        except Exception:
            # column already exists (or table missing) — safe to ignore
            pass
