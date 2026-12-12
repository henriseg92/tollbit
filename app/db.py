import os, sqlite3, time, threading
from contextlib import contextmanager

DB_PATH = os.environ.get("TOLLBIT_DB", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "tollbit.db"))
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

_local = threading.local()

def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def _conn():
    """Thread-local shared connection so nested `with db()` blocks are safe."""
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=30000")
        _local.conn = c
    return c

@contextmanager
def db():
    c = _conn()
    depth = getattr(_local, "depth", 0)
    _local.depth = depth + 1
    try:
        yield c
        if _local.depth == 1:
            c.commit()
    except Exception:
        if _local.depth == 1:
            c.rollback()
        raise
    finally:
        _local.depth -= 1

def query(sql, params=()):
    with db() as c:
        return c.execute(sql, params).fetchall()

def one(sql, params=()):
    rows = query(sql, params)
    return dict(rows[0]) if rows else None

def execute(sql, params=()):
    with db() as c:
        return c.execute(sql, params).lastrowid

def scalar(sql, params=(), default=None):
    with db() as c:
        row = c.execute(sql, params).fetchone()
    return row[0] if row else default
