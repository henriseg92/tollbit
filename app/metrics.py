"""Privacy-friendly funnel metrics for the admin page.

Records a few product events (visit, signup, payment_required, MCP
handshakes) with an optional *source* label: the utm_source of the link or
the referring site's host name. No IP address, user agent, path or query
string is stored, and visits are not tied to accounts. Recording is
best-effort: a failure here must never break a request.
"""
import logging
import re
from urllib.parse import urlsplit

from app.db import execute, query, scalar, now

log = logging.getLogger("tollbit.metrics")

VISIT_COOKIE = "tb_v"      # set once per day: counts a visit, not every page view
SOURCE_COOKIE = "tb_src"   # first external source, used to attribute a later signup
SOURCE_TTL = 60 * 60 * 24 * 30
VISIT_TTL = 60 * 60 * 24
RETENTION_DAYS = 400

OWN_HOSTS = ("tollbit.online",)
VISIT_PATHS = ("/", "/marketplace", "/docs", "/signup", "/tools/")
_BOT_RE = re.compile(r"bot|crawl|spider|slurp|preview|monitor|curl|wget|python|httpx|go-http|headless", re.I)
_SAFE = re.compile(r"[^a-z0-9._-]")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  source TEXT,
  user_id INTEGER,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_kind_time ON events(kind, created_at);
"""


def clean_source(value):
    """Lower-case label of at most 60 safe characters, or None."""
    if not value:
        return None
    v = _SAFE.sub("", str(value).strip().lower())[:60]
    return v or None


def _host(url):
    try:
        h = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return None
    return h[4:] if h.startswith("www.") else h


def request_source(request):
    """Where this visitor came from: ?utm_source=..., else an external referrer
    host, else the source remembered in the cookie, else None."""
    utm = clean_source(request.query_params.get("utm_source") or request.query_params.get("ref_src"))
    if utm:
        return utm
    host = _host(request.headers.get("referer", ""))
    if host and not any(host == h or host.endswith("." + h) for h in OWN_HOSTS):
        return clean_source(host)
    return clean_source(request.cookies.get(SOURCE_COOKIE))


def is_bot(request):
    return bool(_BOT_RE.search(request.headers.get("user-agent", "")))


def record(kind, source=None, user_id=None):
    try:
        execute("INSERT INTO events (kind, source, user_id, created_at) VALUES (?,?,?,?)",
                (kind, clean_source(source), user_id, now()))
    except Exception:  # metrics must never break the request
        log.exception("could not record event %s", kind)


def track_visit(request, response):
    """Count one visit per browser per day on public pages and remember the
    first external source for 30 days."""
    if request.method != "GET" or is_bot(request):
        return
    path = request.url.path
    if not (path in VISIT_PATHS or path.startswith("/tools/")):
        return
    if not response.headers.get("content-type", "").startswith("text/html"):
        return
    source = request_source(request)
    if source and not request.cookies.get(SOURCE_COOKIE):
        response.set_cookie(SOURCE_COOKIE, source, max_age=SOURCE_TTL, httponly=True, samesite="lax",
                            secure=request.url.scheme == "https")
    if request.cookies.get(VISIT_COOKIE):
        return
    record("visit", source or "direct")
    response.set_cookie(VISIT_COOKIE, "1", max_age=VISIT_TTL, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")


def init_schema(conn):
    conn.executescript(SCHEMA)
    conn.execute("DELETE FROM events WHERE created_at < strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)",
                 (f"-{RETENTION_DAYS} days",))


# ---------- reports for /admin ----------
def _since(days):
    return f"strftime('%Y-%m-%dT%H:%M:%SZ', 'now', '-{int(days)} days')"


def funnel(days):
    """Counts for the last `days` days, from visit to paid top-up."""
    s = _since(days)
    ev = lambda kind, distinct=False: scalar(
        f"SELECT COUNT({'DISTINCT user_id' if distinct else '*'}) FROM events WHERE kind = ? AND created_at >= {s}",
        (kind,), default=0) or 0
    signups = scalar(f"SELECT COUNT(*) FROM users WHERE created_at >= {s}", default=0) or 0
    activated = scalar(
        f"SELECT COUNT(*) FROM users u WHERE u.created_at >= {s} AND EXISTS "
        "(SELECT 1 FROM calls c WHERE c.user_id = u.id AND c.ok = 1)", default=0) or 0
    callers = scalar(f"SELECT COUNT(DISTINCT user_id) FROM calls WHERE ok = 1 AND created_at >= {s}", default=0) or 0
    calls = scalar(f"SELECT COUNT(*) FROM calls WHERE ok = 1 AND created_at >= {s}", default=0) or 0
    checkouts = scalar(f"SELECT COUNT(*) FROM topups WHERE created_at >= {s}", default=0) or 0
    paid = scalar(f"SELECT COUNT(*) FROM topups WHERE status = 'paid' AND created_at >= {s}", default=0) or 0
    revenue = scalar(f"SELECT COALESCE(SUM(amount_cents), 0) FROM topups WHERE status = 'paid' AND created_at >= {s}",
                     default=0) or 0
    buyers = scalar(f"SELECT COUNT(DISTINCT user_id) FROM topups WHERE status = 'paid' AND created_at >= {s}",
                    default=0) or 0
    return {"days": days, "visits": ev("visit"), "signups": signups, "activated": activated,
            "callers": callers, "calls": calls, "paywall_users": ev("payment_required", distinct=True),
            "paywall_hits": ev("payment_required"), "checkouts": checkouts, "paid": paid,
            "buyers": buyers, "revenue_cents": revenue,
            "mcp_handshakes": ev("mcp_initialize"), "mcp_unauthorized": ev("mcp_unauthorized")}


def daily(days=14):
    """One row per day (newest first) with the main counters."""
    s = _since(days)
    rows = {}

    def add(sql, col):
        for r in query(sql):
            rows.setdefault(r["day"], {})[col] = r["n"]

    add(f"SELECT substr(created_at,1,10) day, COUNT(*) n FROM events WHERE kind='visit' AND created_at >= {s} GROUP BY day", "visits")
    add(f"SELECT substr(created_at,1,10) day, COUNT(*) n FROM users WHERE created_at >= {s} GROUP BY day", "signups")
    add(f"SELECT substr(created_at,1,10) day, COUNT(*) n FROM calls WHERE ok = 1 AND created_at >= {s} GROUP BY day", "calls")
    add(f"SELECT substr(created_at,1,10) day, COUNT(*) n FROM events WHERE kind='payment_required' AND created_at >= {s} GROUP BY day", "paywall")
    add(f"SELECT substr(created_at,1,10) day, COUNT(*) n FROM topups WHERE status='paid' AND created_at >= {s} GROUP BY day", "paid")
    add(f"SELECT substr(created_at,1,10) day, SUM(amount_cents) n FROM topups WHERE status='paid' AND created_at >= {s} GROUP BY day", "revenue_cents")
    return [{"day": d, **{k: v.get(k, 0) for k in ("visits", "signups", "calls", "paywall", "paid", "revenue_cents")}}
            for d, v in sorted(rows.items(), reverse=True)]


def sources(days=30, limit=15):
    """Visits and signups per source (directory, site, utm_source)."""
    s = _since(days)
    return [dict(r) for r in query(
        f"SELECT COALESCE(source, 'direct') AS source, "
        f"SUM(kind = 'visit') AS visits, SUM(kind IN ('signup_web', 'signup_api')) AS signups "
        f"FROM events WHERE created_at >= {s} AND kind IN ('visit', 'signup_web', 'signup_api') "
        f"GROUP BY 1 ORDER BY signups DESC, visits DESC LIMIT {int(limit)}")]


def mcp_clients(days=30, limit=10):
    """Which MCP clients (Claude, Cursor...) completed the handshake."""
    s = _since(days)
    return [dict(r) for r in query(
        f"SELECT COALESCE(source, 'unknown') AS client, COUNT(*) AS n FROM events "
        f"WHERE kind = 'mcp_initialize' AND created_at >= {s} GROUP BY 1 ORDER BY n DESC LIMIT {int(limit)}")]
