from app.db import db, execute, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  name TEXT,
  api_key TEXT UNIQUE,              -- legacy plaintext column, emptied by migration 2
  api_key_hash TEXT,
  api_key_hint TEXT,
  referral_code TEXT UNIQUE,
  referred_by INTEGER,
  balance_credits INTEGER NOT NULL DEFAULT 0,
  bonus_credits INTEGER NOT NULL DEFAULT 0,
  total_spent_credits INTEGER NOT NULL DEFAULT 0,
  total_earned_credits INTEGER NOT NULL DEFAULT 0,
  is_admin INTEGER NOT NULL DEFAULT 0,
  stripe_customer_id TEXT,
  locale TEXT DEFAULT 'en',
  currency TEXT DEFAULT 'USD',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,            -- SHA-256 of the cookie value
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

INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_api_key_hash ON users(api_key_hash);
CREATE INDEX IF NOT EXISTS idx_users_referred_by ON users(referred_by);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_ledger_user ON ledger(user_id, kind);
CREATE INDEX IF NOT EXISTS idx_calls_user ON calls(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tools_owner ON tools(owner_id);
"""


def init_schema():
    with db() as c:
        c.executescript(SCHEMA)
        _migrate_i18n_columns(c)
        _migrate_v2_security_and_bonus(c)
        c.executescript(INDEXES)
        from app import metrics
        metrics.init_schema(c)


def _add_column(conn, ddl):
    try:
        conn.execute(ddl)
        return True
    except Exception:
        return False  # already exists


def _migrate_v2_security_and_bonus(conn):
    """v2: hash API keys and session tokens, split promotional credits.
    Runs once (tracked with PRAGMA user_version)."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    _add_column(conn, "ALTER TABLE users ADD COLUMN api_key_hash TEXT")
    _add_column(conn, "ALTER TABLE users ADD COLUMN api_key_hint TEXT")
    _add_column(conn, "ALTER TABLE users ADD COLUMN bonus_credits INTEGER NOT NULL DEFAULT 0")
    if version >= 2:
        return
    from app import security
    for row in conn.execute("SELECT id, api_key FROM users WHERE api_key IS NOT NULL AND api_key_hash IS NULL").fetchall():
        conn.execute("UPDATE users SET api_key_hash = ?, api_key_hint = ?, api_key = NULL WHERE id = ?",
                     (security.digest(row["api_key"]), security.key_hint(row["api_key"]), row["id"]))
    # old sessions stored the raw token: drop them (everyone logs in again once)
    conn.execute("DELETE FROM sessions")
    # promotional part of existing balances = balance minus what is clearly
    # paid money (top-ups + net earnings not yet withdrawn); errs in the
    # user's favour
    conn.execute("""
        UPDATE users SET bonus_credits = MAX(0, MIN(balance_credits, balance_credits
          - COALESCE((SELECT SUM(credits) FROM topups t WHERE t.user_id = users.id AND t.status = 'paid'), 0)
          - COALESCE((SELECT SUM(delta) FROM ledger l WHERE l.user_id = users.id
                      AND l.kind IN ('publisher_earn', 'referral_earn')), 0)))
    """)
    conn.execute("PRAGMA user_version = 2")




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
