"""Tollbit - main FastAPI application (part 1: setup, auth, web pages)."""
import os, re, json, time, uuid, secrets, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from typing import Optional, Any, Dict, List

from app import db as database
from app.db import db, execute, query, one, now
from app import security
from app import billing
from app import mcp
from app import tools_builtin
from app import i18n
from app import currency
from app import withdrawals
from app import net
from app import ratelimit
from app import auth
from app import metrics
from app import payments
from app import config
from app.auth import SESSION_COOKIE, SESSION_TTL_SECONDS
from app.config import (TOPUP_PACKS, STRIPE_MODE, PLATFORM_FEE_PCT, REFERRAL_SHARE_PCT,
                        SIGNUP_BONUS_CREDITS, DEMO_PAYMENTS, MIN_WITHDRAW_CREDITS, EARNINGS_HOLD_DAYS)

log = logging.getLogger("tollbit")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")
SITE_URL = os.environ.get("TOLLBIT_SITE_URL", "https://tollbit.online").rstrip("/")
CONTACT_EMAIL = os.environ.get("TOLLBIT_CONTACT_EMAIL", "contato@tollbit.online")
def payments_enabled():
    """Top-ups are open with a real Stripe checkout, or instant demo credits in development."""
    return payments.stripe_enabled() or DEMO_PAYMENTS

@asynccontextmanager
async def lifespan(app):
    from app import schema as _schema
    log.warning("Tollbit starting - database at %s (this path MUST be on a persistent volume)", database.DB_PATH)
    if payments.stripe_enabled():
        log.warning("Stripe checkout enabled (%s key)", "TEST" if config.STRIPE_SECRET_KEY.startswith(("sk_test_", "rk_test_")) else "LIVE")
    elif not DEMO_PAYMENTS:
        log.warning("No payment provider configured: top-ups are disabled (set STRIPE_SECRET_KEY and "
                    "STRIPE_WEBHOOK_SECRET, or TOLLBIT_DEMO_PAYMENTS=1 for local testing only)")
    _schema.init_schema()
    withdrawals.init_withdrawals_db()
    with db() as c:
        tools_builtin.seed_builtins(c)
    currency.start_fx_refresher()
    yield

app = FastAPI(title="Tollbit API", version="1.1.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json",
              description="Pay-per-call tools for AI agents. 1 credit = R$ 0.01. Authenticate with `Authorization: Bearer tb_live_...`.")
app.include_router(withdrawals.router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATE_DIR)
# global helpers available to every template (locale/currency/t come from render())
templates.env.globals["lang_options"] = i18n.lang_options()
templates.env.globals["currency_options"] = currency.currency_options()
templates.env.globals["econ"] = {
    "signup_bonus": SIGNUP_BONUS_CREDITS, "fee_pct": PLATFORM_FEE_PCT, "publisher_pct": 100 - PLATFORM_FEE_PCT,
    "referral_pct": REFERRAL_SHARE_PCT, "min_withdraw": MIN_WITHDRAW_CREDITS, "hold_days": EARNINGS_HOLD_DAYS,
}
templates.env.globals["site_url"] = SITE_URL
templates.env.globals["contact_email"] = CONTACT_EMAIL
templates.env.filters["num"] = lambda n: f"{int(n or 0):,}".replace(",", ".")

# Content-Security-Policy for HTML pages. Inline scripts/handlers are used by
# the templates; everything else must come from this origin.
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'; object-src 'none'")
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def security_middleware(request, call_next):
    """CSRF guard + security headers.

    Browser requests authenticated by the session cookie must come from this
    site (Origin/Referer check). API-key requests carry no cookie and are not
    affected. SameSite=Lax cookies are the first line; this is the second."""
    if (request.method in UNSAFE_METHODS and request.cookies.get(SESSION_COOKIE)
            and not request.headers.get("authorization")):
        origin = request.headers.get("origin") or request.headers.get("referer") or ""
        from urllib.parse import urlparse
        if origin and urlparse(origin).netloc != request.url.netloc:
            return JSONResponse({"detail": "cross-site request blocked"}, status_code=403)
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    if request.url.scheme == "https":
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if not request.url.path.startswith("/api/docs") and h.get("content-type", "").startswith("text/html"):
        h.setdefault("Content-Security-Policy", CSP)
    if request.url.path.startswith(("/api/", "/mcp", "/dashboard", "/withdrawals", "/admin")):
        h.setdefault("Cache-Control", "no-store")
    return resp


@app.middleware("http")
async def i18n_middleware(request, call_next):
    """Resolve UI locale + currency once per request and expose them via
    request.state so every template/route can render translated prices."""
    session_user = get_session_user(request)
    request.state.locale = i18n.get_locale(request, session_user)
    request.state.currency = currency.detect_currency(request)
    response = await call_next(request)
    metrics.track_visit(request, response)
    return response

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(os.path.join(STATIC_DIR, "favicon.svg"), media_type="image/svg+xml")

@app.get("/healthz", include_in_schema=False)
def healthz():
    database.scalar("SELECT 1")
    return {"ok": True}

def set_session_cookie(request, resp, token):
    resp.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TTL_SECONDS, httponly=True, samesite="lax",
                    secure=request.url.scheme == "https")

def safe_back_url(request):
    """Where to send the user back to: the Referer, but only if it is on this site."""
    from urllib.parse import urlparse
    ref = urlparse(request.headers.get("referer") or "")
    if ref.netloc and ref.netloc == request.url.netloc and ref.path.startswith("/"):
        return ref.path + (("?" + ref.query) if ref.query else "")
    return "/"

is_admin = auth.is_admin
create_session = auth.create_session
get_session_user = auth.session_user
get_bearer_user = auth.bearer_user
current_user = auth.current_user

def tool_by_slug(slug):
    return one("SELECT * FROM tools WHERE slug = ? AND active = 1", (slug,))

def render(request, name, **ctx):
    locale = getattr(request.state, "locale", "en")
    cur = getattr(request.state, "currency", "USD")
    ctx.setdefault("locale", locale)
    ctx.setdefault("currency", cur)
    ctx.setdefault("t", lambda key, **kw: currency.annotate_brl(i18n.t(locale, key, **kw), cur))
    ctx.setdefault("fmt_price", lambda credits: currency.format_price(credits, cur))
    ctx.setdefault("fmt_price_brl", lambda cents: currency.format_price_from_brl(cents, cur))
    ctx.setdefault("fmt_brl", lambda credits: currency.format_price(credits, "BRL"))
    ctx.setdefault("fmt_usd", lambda credits: currency.format_price(credits, "USD"))
    ctx.setdefault("tool_desc", lambda tool: tools_builtin.tool_description(tool, locale))
    ctx.setdefault("param_desc", lambda slug, p: tools_builtin.param_description(slug, p, locale))
    ctx.setdefault("base_url", SITE_URL)
    ctx.setdefault("payments_enabled", payments_enabled())
    ctx.setdefault("stripe_checkout", payments.stripe_enabled())
    if ctx.get("user") is not None and "is_admin_user" not in ctx:
        ctx["is_admin_user"] = is_admin(ctx["user"])
    status_code = ctx.pop("status_code", 200)
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def is_html_request(request):
    return not request.url.path.startswith(("/api/", "/mcp", "/.well-known")) and \
        "text/html" in request.headers.get("accept", "text/html")


from starlette.exceptions import HTTPException as StarletteHTTPException

@app.exception_handler(StarletteHTTPException)
async def http_error_page(request: Request, exc: StarletteHTTPException):
    """Browsers get a proper page (or the login screen); API clients keep JSON."""
    if is_html_request(request):
        if exc.status_code == 401:
            return RedirectResponse("/login?next=" + request.url.path, status_code=303)
        if exc.status_code in (403, 404):
            return render(request, "error.html", user=current_user(request), code=exc.status_code,
                          status_code=exc.status_code)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


# ---------- language / currency selectors ----------
@app.get("/lang/{code}")
async def set_lang(request: Request, code: str):
    """Set the `lang` cookie (and persist it for logged-in users), then go back."""
    resolved = i18n.normalize(code) or "en"
    resp = RedirectResponse(safe_back_url(request), status_code=303)
    resp.set_cookie(i18n.LANG_COOKIE, resolved, max_age=60 * 60 * 24 * 365, samesite="lax")
    user = get_session_user(request)
    if user:
        execute("UPDATE users SET locale = ? WHERE id = ?", (resolved, user["id"]))
    return resp


@app.get("/cur/{code}")
async def set_cur(request: Request, code: str):
    """Set the `cur` cookie (and persist it for logged-in users), then go back."""
    resolved = currency._norm(code) or "USD"
    resp = RedirectResponse(safe_back_url(request), status_code=303)
    resp.set_cookie(currency.CUR_COOKIE, resolved, max_age=60 * 60 * 24 * 365, samesite="lax")
    user = get_session_user(request)
    if user:
        execute("UPDATE users SET currency = ? WHERE id = ?", (resolved, user["id"]))
    return resp

def x402_response(user, tool):
    price = int(tool["price_credits"])
    balance = database.scalar("SELECT balance_credits FROM users WHERE id = ?", (user["id"],), default=0)
    return JSONResponse(
        status_code=402,
        content={
            "error": "payment_required",
            "message": f"This tool costs {price} credits (R$ {config.brl(price):.2f}). Your balance: {balance} credits.",
            "x402": {
                "version": "1",
                "amount_credits": price,
                "credit_value": "1 credit = BRL 0.01",
                "currency": "BRL-CREDIT",
                "pay_to": "/api/v1/billing/topup",
                "payments_available": payments_enabled(),
                "instructions": ("POST /api/v1/billing/topup with a pack_index. With live payments the answer has a "
                                 "checkout_url: a human pays there, then call the tool again."
                                 if payments_enabled() else "Top-ups are not open yet; call the tool again once credits are added."),
                "topup_packs": public_packs(),
            },
        },
    )


def public_packs():
    return [{"pack_index": i, "credits": p["credits"], "bonus_credits": p["bonus"],
             "price_brl": p["price_cents"] / 100} for i, p in enumerate(TOPUP_PACKS)]


# ---------- publisher tool proxy (with SSRF guard, see app/net.py) ----------
import httpx
from urllib.parse import urlencode

ALLOWED_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# headers a publisher may not set on the proxied request
FORBIDDEN_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "cookie"}

def run_publisher_call(tool, params):
    url = tool["endpoint_url"]
    method = (tool["endpoint_method"] or "POST").upper()
    if method not in ALLOWED_METHODS:
        return False, None, "invalid endpoint method"
    headers = {"User-Agent": "Tollbit/1.0", "Accept": "application/json"}
    try:
        extra = json.loads(tool["headers_json"] or "{}")
        headers.update({str(k): str(v) for k, v in extra.items() if str(k).lower() not in FORBIDDEN_HEADERS})
    except Exception:
        pass
    body = None
    tpl = tool["body_template"] or ""
    if tpl:
        if method == "GET":
            return False, None, "GET with body_template not supported; use POST"
        filled = tpl
        for k, v in (params or {}).items():
            # JSON-escape the value so params can never break out of the template
            filled = filled.replace("{{" + k + "}}", json.dumps(str(v))[1:-1])
        try:
            payload = json.loads(filled) if filled.strip().startswith("{") else {"input": filled}
        except ValueError:
            return False, None, "body_template did not produce valid JSON"
        body = json.dumps(payload)
        headers["Content-Type"] = "application/json"
    else:
        if method == "GET" and params:
            url = url + ("&" if "?" in url else "?") + urlencode(params)
        else:
            body = json.dumps(params or {})
            headers["Content-Type"] = "application/json"
    t0 = time.time()
    try:
        r, raw, _ = net.safe_request(method, url, headers=headers, content=body, timeout=30)
        latency = int((time.time() - t0) * 1000)
        if r.status_code >= 400:
            return False, None, f"endpoint returned HTTP {r.status_code}"
        try:
            data = json.loads(raw)
        except ValueError:
            data = raw.decode("utf-8", errors="replace")[:2000]
        return True, {"status": r.status_code, "data": data, "latency_ms": latency}, None
    except net.BlockedURL as e:
        return False, None, f"endpoint not allowed: {e}"
    except Exception as e:
        return False, None, f"endpoint error: {type(e).__name__}"


# ---------- central call engine ----------
def execute_call(user, tool, params):
    """Bill + execute one tool call for an authenticated user.
    Returns (status, payload) where status is 'ok' | 'payment_required' | 'error'."""
    slug = tool["slug"]
    tool = tool_by_slug(slug)
    if not tool:
        return "error", {"error": "tool_not_found", "message": f"tool '{slug}' not found or inactive"}
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return "error", {"tool": slug, "cost_credits": 0, "error": "params must be a JSON object"}
    price = int(tool["price_credits"])
    request_id = str(uuid.uuid4())
    bonus_used = 0
    if price > 0:
        ok, cost, fee, bonus_used, err = billing.charge_for_call(user, tool)
        if not ok:
            balance = database.scalar("SELECT balance_credits FROM users WHERE id = ?", (user["id"],), default=0)
            metrics.record("payment_required", slug, user["id"])
            return "payment_required", {"error": "insufficient_credits", "needed_credits": price, "balance": balance}
    else:
        cost, fee = 0, 0
        execute("UPDATE tools SET call_count = call_count + 1 WHERE id = ?", (tool["id"],))
    try:
        if tool["kind"] == "publisher":
            run_ok, result, run_err = run_publisher_call(tool, params)
        else:
            run_ok, result, run_err = tools_builtin.execute_tool(tool["slug"], params)
    except Exception as e:  # defensive: a crash must still refund the caller
        log.exception("tool %s crashed", slug)
        run_ok, result, run_err = False, None, f"internal error: {type(e).__name__}"
    if not run_ok and cost > 0:
        billing.refund_call(user["id"], tool, cost, bonus_used)
        cost, fee = 0, 0
    billing.log_call(request_id, user["id"], tool["id"], run_ok, cost, fee,
                     int(result.get("latency_ms", 0)) if isinstance(result, dict) else 0,
                     params, run_err)
    if run_ok:
        return "ok", {"request_id": request_id, "tool": tool["slug"], "cost_credits": cost, "result": result}
    return "error", {"request_id": request_id, "tool": tool["slug"], "cost_credits": 0,
                     "error": run_err or "execution_failed"}


# ---------- web pages ----------
@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    user = current_user(request)
    stats = billing.platform_stats()
    return render(request, "landing.html", user=user, stats=stats, packs=TOPUP_PACKS)

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if current_user(request):
        return RedirectResponse("/dashboard", status_code=303)
    return render(request, "login.html", user=None, next=safe_next(request.query_params.get("next")))


def safe_next(path):
    """Only same-site absolute paths are allowed as post-login destinations."""
    path = str(path or "")
    return path if re.fullmatch(r"/[A-Za-z0-9/_.-]{0,100}", path) and not path.startswith("//") else "/dashboard"

@app.post("/login")
async def login(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()[:254]
    password = str(form.get("password", ""))
    nxt = safe_next(form.get("next"))
    locale = getattr(request.state, "locale", "en")
    # per-IP and per-account limits: stops brute force and credential stuffing
    if not (ratelimit.allow("login", ratelimit.client_ip(request), 10, 60)
            and ratelimit.allow("login-email", email, 10, 900)):
        return render(request, "login.html", user=None, next=nxt, error=i18n.t(locale, "err.too_many"), status_code=429)
    user = one("SELECT * FROM users WHERE email = ?", (email,))
    if not user or not security.verify_password(password, user["password_hash"]):
        return render(request, "login.html", user=None, next=nxt, error=i18n.t(locale, "err.login_invalid"), status_code=400)
    token = create_session(user["id"])
    resp = RedirectResponse(nxt, status_code=303)
    set_session_cookie(request, resp, token)
    return resp

@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request, ref: str = ""):
    if current_user(request):
        return RedirectResponse("/dashboard", status_code=303)
    return render(request, "signup.html", user=None, ref=re.sub(r"[^A-Za-z0-9]", "", ref)[:16].upper())

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")

def create_user(email, password, name, referrer, locale="en"):
    """Insert a user + signup bonus atomically.
    Returns (id, api_key) - the key is shown once - or (None, None) if the email exists."""
    import sqlite3
    key = security.new_api_key()
    try:
        with db() as c:
            uid = c.execute("INSERT INTO users (email, password_hash, name, api_key_hash, api_key_hint, referral_code, "
                            "referred_by, balance_credits, locale, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (email, security.hash_password(password), (name or None) and name[:100],
                             security.digest(key), security.key_hint(key), security.new_referral_code(),
                             referrer["id"] if referrer else None, 0, locale, now())).lastrowid
            billing.grant_signup_bonus(uid)
        return uid, key
    except sqlite3.IntegrityError:
        return None, None


def valid_signup(email, password):
    return bool(EMAIL_RE.match(email)) and 8 <= len(password) <= security.MAX_PASSWORD_LEN

@app.post("/signup")
async def signup(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()
    password = str(form.get("password", ""))
    name = str(form.get("name", "")).strip()[:100] or None
    ref_code = re.sub(r"[^A-Z0-9]", "", str(form.get("referral_code", "")).upper())[:16]
    locale = getattr(request.state, "locale", "en")
    if not valid_signup(email, password):
        return render(request, "signup.html", user=None, error=i18n.t(locale, "err.signup_invalid"), ref=ref_code, status_code=400)
    if not form.get("accept_terms"):
        return render(request, "signup.html", user=None, error=i18n.t(locale, "err.accept_terms"), ref=ref_code, status_code=400)
    if not ratelimit.allow("signup", ratelimit.client_ip(request), 5, 3600):
        return render(request, "signup.html", user=None, error=i18n.t(locale, "err.too_many"), ref=ref_code, status_code=429)
    referrer = one("SELECT id FROM users WHERE referral_code = ?", (ref_code,)) if ref_code else None
    uid, _key = create_user(email, password, name, referrer, locale)
    if uid is None:
        return render(request, "signup.html", user=None, error=i18n.t(locale, "err.signup_exists"), ref=ref_code, status_code=409)
    metrics.record("signup_web", metrics.request_source(request), uid)
    token = create_session(uid)
    resp = RedirectResponse("/dashboard?welcome=1", status_code=303)
    set_session_cookie(request, resp, token)
    return resp

@app.post("/logout")
@app.get("/logout")
def logout(request: Request):
    auth.delete_session(request.cookies.get(SESSION_COOKIE))
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp

def require_page_user(request):
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    return user

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    user = require_page_user(request)
    usage = query("SELECT substr(created_at,1,10) AS day, COUNT(*) AS calls, SUM(cost_credits) AS credits FROM calls WHERE user_id = ? GROUP BY day ORDER BY day DESC LIMIT 14", (user["id"],))
    ledger = query("SELECT * FROM ledger WHERE user_id = ? ORDER BY id DESC LIMIT 25", (user["id"],))
    referred = [{"email": mask_email(r["email"]), "total_spent_credits": r["total_spent_credits"], "created_at": r["created_at"]}
                for r in query("SELECT email, total_spent_credits, created_at FROM users WHERE referred_by = ? ORDER BY id DESC LIMIT 20", (user["id"],))]
    my_tools = query("SELECT * FROM tools WHERE owner_id = ? ORDER BY id DESC", (user["id"],))
    referral_earned = database.scalar("SELECT COALESCE(SUM(delta), 0) FROM ledger WHERE user_id = ? AND kind = 'referral_earn'",
                                      (user["id"],), default=0)
    return render(request, "dashboard.html", user=user, usage=list(usage), ledger=list(ledger),
                  referred=list(referred), my_tools=list(my_tools), packs=TOPUP_PACKS,
                  referral_earned=referral_earned, withdrawable=billing.withdrawable_credits(user["id"]),
                  welcome=request.query_params.get("welcome") == "1",
                  topup_status=request.query_params.get("topup") if request.query_params.get("topup") in ("success", "cancel") else None)

@app.get("/marketplace", response_class=HTMLResponse)
def marketplace(request: Request):
    user = current_user(request)
    tools = query("SELECT slug, name, description, kind, price_credits, call_count FROM tools "
                  "WHERE active = 1 ORDER BY kind ASC, call_count DESC, slug")
    return render(request, "marketplace.html", user=user, tools=list(tools))

@app.get("/tools/{slug}", response_class=HTMLResponse)
def tool_page(request: Request, slug: str):
    user = current_user(request)
    tool = tool_by_slug(slug)
    if not tool:
        raise HTTPException(status_code=404, detail="tool not found")
    params = (tools_builtin.BUILTIN_TOOLS.get(slug) or {}).get("params") or []
    example = {p["name"]: p.get("example", "") for p in params if isinstance(p, dict) and p.get("required")}
    return render(request, "tool.html", user=user, tool=tool, params=params,
                  example_params=json.dumps(example, ensure_ascii=False))


# ---------- API: agent-facing ----------
class RegisterIn(BaseModel):
    email: str
    password: str
    name: Optional[str] = None
    referral_code: Optional[str] = None

@app.post("/api/v1/register")
def api_register(request: Request, body: RegisterIn):
    email = body.email.strip().lower()[:254]
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "invalid email")
    if not 8 <= len(body.password) <= security.MAX_PASSWORD_LEN:
        raise HTTPException(400, f"password must have 8 to {security.MAX_PASSWORD_LEN} characters")
    if not ratelimit.allow("signup", ratelimit.client_ip(request), 5, 3600):
        raise HTTPException(429, "too many registrations from this network, try again later")
    ref_code = re.sub(r"[^A-Z0-9]", "", (body.referral_code or "").upper())[:16]
    referrer = one("SELECT id FROM users WHERE referral_code = ?", (ref_code,)) if ref_code else None
    uid, key = create_user(email, body.password, (body.name or "").strip()[:100] or None, referrer)
    if uid is None:
        raise HTTPException(409, "email already registered")
    metrics.record("signup_api", metrics.request_source(request) or "api", uid)
    user = one("SELECT * FROM users WHERE id = ?", (uid,))
    return {"api_key": key,
            "api_key_note": "Store this key now: it is shown only once. Rotate it with POST /api/v1/keys/rotate.",
            "referral_code": user["referral_code"],
            "balance_credits": user["balance_credits"], "bonus_credits": user["bonus_credits"],
            "credit_value": "1 credit = BRL 0.01",
            "docs": f"{SITE_URL}/llms.txt", "mcp_endpoint": f"{SITE_URL}/mcp"}

def api_user(request):
    user = current_user(request)
    if not user:
        raise HTTPException(401, "missing or invalid API key (Authorization: Bearer tb_live_...)")
    return user

@app.get("/api/v1/me")
def api_me(request: Request):
    user = api_user(request)
    stats = one("SELECT COUNT(*) AS calls, SUM(cost_credits) AS spent FROM calls WHERE user_id = ?", (user["id"],))
    return {"email": user["email"], "api_key_hint": user["api_key_hint"], "referral_code": user["referral_code"],
            "balance_credits": user["balance_credits"], "bonus_credits": user["bonus_credits"],
            "withdrawable_credits": billing.withdrawable_credits(user["id"]),
            "total_spent_credits": user["total_spent_credits"], "total_earned_credits": user["total_earned_credits"],
            "calls": stats["calls"] or 0, "spent_credits": stats["spent"] or 0}


@app.post("/api/v1/keys/rotate")
def api_rotate_key(request: Request):
    """Issue a new API key; the previous one stops working immediately."""
    user = api_user(request)
    if not ratelimit.allow("rotate", str(user["id"]), 10, 3600):
        raise HTTPException(429, "too many key rotations, try again later")
    key = auth.rotate_api_key(user["id"])
    return {"api_key": key, "api_key_hint": security.key_hint(key),
            "note": "Store this key now: it is shown only once. The previous key no longer works."}

@app.get("/api/v1/tools")
def api_tools(request: Request):
    api_user(request)
    tools = query("SELECT slug, name, description, category, price_credits, kind, call_count FROM tools WHERE active = 1 ORDER BY kind DESC, slug")
    return {"tools": [dict(t) for t in tools], "credit_value": "1 credit = BRL 0.01",
            "note": f"call via POST /api/v1/tools/{{slug}}/call with {{'params': {{...}}}}; "
                    f"publisher tools carry a {PLATFORM_FEE_PCT}% platform fee"}

class CallIn(BaseModel):
    params: Optional[Dict[str, Any]] = None

@app.post("/api/v1/tools/{slug}/call")
def api_call(request: Request, slug: str, body: CallIn = None):
    user = api_user(request)
    tool = tool_by_slug(slug)
    if not tool:
        raise HTTPException(404, "tool not found")
    status, payload = execute_call(user, tool, body.params if body else None)
    if status == "payment_required":
        return x402_response(user, tool)
    if status == "error":
        return JSONResponse(payload, status_code=422)
    return payload


SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")

class PublishIn(BaseModel):
    slug: str
    name: str
    description: Optional[str] = None
    category: Optional[str] = "general"
    price_credits: int = 5
    endpoint_url: str
    endpoint_method: Optional[str] = "POST"
    body_template: Optional[str] = None
    headers: Optional[Dict[str, str]] = None

@app.post("/api/v1/tools")
def api_publish(request: Request, body: PublishIn):
    user = api_user(request)
    slug = body.slug.strip().lower().replace(" ", "-")
    if not SLUG_RE.match(slug):
        raise HTTPException(400, "invalid slug (use 3-64 chars: a-z, 0-9, '-', '_', '.')")
    if slug in tools_builtin.BUILTIN_TOOLS or one("SELECT id FROM tools WHERE slug = ?", (slug,)):
        raise HTTPException(409, "slug already taken")
    if body.price_credits < 1 or body.price_credits > 10000:
        raise HTTPException(400, "price_credits must be 1..10000")
    if not body.name.strip() or len(body.name) > 100 or len(body.description or "") > 2000:
        raise HTTPException(400, "name is required (max 100 chars); description max 2000 chars")
    if len(body.body_template or "") > 10000 or len(json.dumps(body.headers or {})) > 4000:
        raise HTTPException(400, "body_template max 10000 chars; headers max 4000 chars")
    if (body.category or "").strip() and not re.fullmatch(r"[a-z0-9-]{1,32}", body.category.strip()):
        raise HTTPException(400, "category: 1-32 chars, a-z 0-9 and '-'")
    if not ratelimit.allow("publish", str(user["id"]), 20, 86400):
        raise HTTPException(429, "too many tools published today, try again tomorrow")
    method = (body.endpoint_method or "POST").upper()
    if method not in ALLOWED_METHODS:
        raise HTTPException(400, "endpoint_method must be one of " + ", ".join(ALLOWED_METHODS))
    try:
        net.check_url(body.endpoint_url.strip())
    except net.BlockedURL as e:
        raise HTTPException(400, f"endpoint_url: {e}")
    tid = execute("INSERT INTO tools (slug, name, description, category, price_credits, kind, owner_id, endpoint_url, endpoint_method, body_template, headers_json, active, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?)",
                  (slug, body.name.strip(), body.description or "", body.category or "general",
                   body.price_credits, "publisher", user["id"], body.endpoint_url.strip(),
                   method, body.body_template or "",
                   json.dumps(body.headers or {}), now()))
    fee = (body.price_credits * PLATFORM_FEE_PCT) // 100
    return {"published": True, "tool_id": tid, "slug": slug, "url": f"{SITE_URL}/tools/{slug}",
            "economics": f"each call paid with purchased credits earns you {body.price_credits - fee} credits "
                         f"(R$ {config.brl(body.price_credits - fee):.2f}); the platform keeps {fee}. "
                         "Calls paid with bonus credits and your own calls do not generate earnings."}

class TopupIn(BaseModel):
    pack_index: int = 0

@app.post("/api/v1/billing/topup")
def api_topup(request: Request, body: TopupIn = None):
    """Buy a credit pack. With Stripe: returns a `checkout_url` (hosted payment
    page); credits are added when Stripe confirms the payment. In demo mode
    (development only) credits are added instantly."""
    user = api_user(request)
    idx = body.pack_index if body else 0
    if not (0 <= idx < len(TOPUP_PACKS)):
        raise HTTPException(400, "invalid pack_index")
    pack = TOPUP_PACKS[idx]
    if payments.stripe_enabled():
        tid = billing.create_topup(user["id"], pack, provider="stripe")
        try:
            _, url = payments.create_checkout(tid, user, pack, SITE_URL)
        except payments.PaymentError:
            execute("UPDATE topups SET status = 'failed' WHERE id = ?", (tid,))
            raise HTTPException(502, "payment provider unavailable, try again in a few minutes")
        return {"provider": "stripe", "topup_id": tid, "checkout_url": url,
                "credits": pack["credits"], "bonus_credits": pack["bonus"], "price_brl": pack["price_cents"] / 100,
                "status_url": f"/api/v1/billing/status/{tid}",
                "note": "open checkout_url to pay; credits are added as soon as the payment is confirmed."}
    if not DEMO_PAYMENTS:
        # no checkout configured: refuse instead of creating orphan top-ups
        raise HTTPException(503, "payments are not available yet")
    tid = billing.create_topup(user["id"], pack, provider="demo")
    billing.confirm_topup(tid, provider="demo", bonus=pack["bonus"])
    return {"provider": "demo", "topup_id": tid, "credits": pack["credits"], "bonus_credits": pack["bonus"],
            "balance_credits": one("SELECT balance_credits FROM users WHERE id = ?", (user["id"],))["balance_credits"],
            "note": "demo mode: credits added instantly, nothing was charged."}


@app.post("/api/v1/billing/stripe/webhook", include_in_schema=False)
async def stripe_webhook(request: Request):
    """Stripe -> Tollbit payment confirmations. Signature-checked; idempotent."""
    if not payments.stripe_enabled():
        raise HTTPException(404, "not found")
    payload = await request.body()
    try:
        payments.verify_signature(payload, request.headers.get("stripe-signature", ""), config.STRIPE_WEBHOOK_SECRET)
        event = payments.parse_event(payload)
    except payments.PaymentError as e:
        log.warning("Rejected Stripe webhook: %s", e)
        raise HTTPException(400, "invalid webhook")
    result = payments.handle_event(event, billing.confirm_topup)
    log.info("Stripe %s %s -> %s", event.get("type"), event.get("id"), result)
    return {"received": True, "result": result}


@app.get("/api/v1/billing/packs")
def api_packs():
    """Public list of credit packs (1 credit = R$ 0.01)."""
    return {"credit_value": "1 credit = BRL 0.01", "payments_available": payments_enabled(), "packs": public_packs()}

@app.get("/api/v1/billing/status/{tid}")
def api_topup_status(request: Request, tid: int):
    user = api_user(request)
    row = one("SELECT status, credits FROM topups WHERE id = ? AND user_id = ?", (tid, user["id"]))
    if not row:
        raise HTTPException(404, "topup not found")
    return dict(row)

@app.get("/api/v1/ledger")
def api_ledger(request: Request, limit: int = 50):
    user = api_user(request)
    rows = query("SELECT delta, kind, note, created_at FROM ledger WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user["id"], max(1, min(limit, 500))))
    return {"balance_credits": user["balance_credits"], "ledger": [dict(r) for r in rows]}

@app.get("/api/v1/usage")
def api_usage(request: Request, days: int = 30):
    user = api_user(request)
    rows = query("SELECT substr(created_at,1,10) AS day, COUNT(*) AS calls, SUM(cost_credits) AS credits, SUM(ok) AS ok_calls FROM calls WHERE user_id = ? GROUP BY day ORDER BY day DESC LIMIT ?", (user["id"], max(1, min(days, 365))))
    return {"usage": [dict(r) for r in rows]}

@app.get("/api/v1/referrals")
def api_referrals(request: Request):
    user = api_user(request)
    rows = query("SELECT email, created_at FROM users WHERE referred_by = ? ORDER BY id DESC LIMIT 500", (user["id"],))
    earned = database.scalar("SELECT COALESCE(SUM(delta), 0) FROM ledger WHERE user_id = ? AND kind = 'referral_earn'", (user["id"],), default=0)
    return {"referral_code": user["referral_code"],
            "share_pct": REFERRAL_SHARE_PCT,
            "signup_url": f"/signup?ref={user['referral_code']}",
            "earned_credits": earned,
            # other users' balances/spend are private: only a masked email is shared
            "referrals": [{"email": mask_email(r["email"]), "created_at": r["created_at"]} for r in rows]}

def mask_email(email):
    name, _, domain = (email or "").partition("@")
    return (name[:2] + "***@" + domain) if domain else "***"


# ---------- MCP (JSON-RPC) ----------
@app.post("/mcp")
async def mcp_endpoint(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request (batches are not supported)"}}, status_code=400)
    method = str(body.get("method") or "")
    user = auth.bearer_user(request)
    # discovery is public so MCP directories and clients can list the tools;
    # only tools/call (which spends credits) needs an API key
    if not user and method not in mcp.PUBLIC_METHODS and not method.startswith("notifications/"):
        metrics.record("mcp_unauthorized")
        return JSONResponse({"jsonrpc": "2.0", "id": body.get("id"), "error": {
            "code": -32001,
            "message": "unauthorized: tools/call needs Authorization: Bearer tb_live_... "
                       "(free key with 100 bonus credits: POST https://tollbit.online/api/v1/register)"}},
            status_code=401)
    if method == "initialize":
        info = (body.get("params") or {}).get("clientInfo") if isinstance(body.get("params"), dict) else None
        metrics.record("mcp_initialize", (info or {}).get("name") if isinstance(info, dict) else None,
                       user["id"] if user else None)
    if "id" not in body:
        # JSON-RPC notification (e.g. notifications/initialized): no response body
        return Response(status_code=202)
    # tools run outside any DB transaction (they may take seconds); billing commits on its own
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(mcp.handle_mcp, None, user, body)

# ---------- machine-readable discovery ----------
def _discovery_file(name, media_type):
    path = os.path.join(STATIC_DIR, name)
    if not os.path.exists(path):
        raise HTTPException(404, f"{name} not found")
    return FileResponse(path, media_type=media_type)

@app.get("/llms.txt", response_class=HTMLResponse)
def llms_txt(request: Request):
    return _discovery_file("llms.txt", "text/plain; charset=utf-8")

@app.get("/llms-full.txt", response_class=HTMLResponse)
def llms_full_txt(request: Request):
    return _discovery_file("llms-full.txt", "text/plain; charset=utf-8")

@app.get("/robots.txt", response_class=HTMLResponse)
def robots_txt(request: Request):
    return _discovery_file("robots.txt", "text/plain; charset=utf-8")

@app.get("/sitemap.xml", response_class=HTMLResponse)
def sitemap_xml(request: Request):
    return _discovery_file("sitemap.xml", "application/xml; charset=utf-8")

@app.get("/.well-known/mcp/server-card.json")
def mcp_server_card():
    return JSONResponse({
        "$schema": "https://static.modelcontextprotocol.io/schemas/server-card.schema.json",
        "name": "tollbit",
        "description": f"Tollbit - pay-per-call marketplace for AI agent tools. Agents call tools (weather, time, hash, URL fetch, currency, Wikipedia, custom HTTP endpoints) and pay in micro-credits; publishers sell their endpoints and earn credits. 1 credit = R$ 0.01, {SIGNUP_BONUS_CREDITS} free credits on signup.",
        "version": "1.2.0",
        "websiteUrl": f"{SITE_URL}",
        "docsUrl": f"{SITE_URL}/docs",
        "remotes": [
            {
                "type": "http",
                "url": f"{SITE_URL}/mcp",
                "name": "tollbit-mcp",
                "authentication": {
                    "required": True,
                    "schemes": [
                        {
                            "type": "http",
                            "auth_method": "bearer",
                            "description": "API key issued at POST /api/v1/register (keys start with tb_live_). Needed for tools/call only: initialize and tools/list are public.",
                        }
                    ],
                },
            }
        ],
        "capabilities": {
            "tools": {"listChanged": True},
        },
        "tools_available": True,
        "contactEmail": CONTACT_EMAIL,
        "metadata": {
            "credit_value_brl": 0.01,
            "signup_bonus_credits": SIGNUP_BONUS_CREDITS,
            "platform_fee_pct": PLATFORM_FEE_PCT,
            "referral_share_pct": REFERRAL_SHARE_PCT,
            "llms_txt": f"{SITE_URL}/llms.txt",
            "llms_full_txt": f"{SITE_URL}/llms-full.txt",
            "openapi": f"{SITE_URL}/api/openapi.json",
        },
    })

@app.get("/docs", response_class=HTMLResponse)
def docs_page(request: Request):
    return render(request, "docs.html", user=current_user(request), packs=TOPUP_PACKS)


@app.get("/terms", response_class=HTMLResponse)
def terms_page(request: Request):
    loc = getattr(request.state, "locale", "pt")
    page = "terms.html" if loc == "pt" else f"terms_{loc}.html"
    return render(request, page, user=current_user(request))

@app.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request):
    loc = getattr(request.state, "locale", "pt")
    page = "privacy.html" if loc == "pt" else f"privacy_{loc}.html"
    return render(request, page, user=current_user(request))

@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    user = require_page_user(request)
    if not is_admin(user):
        raise HTTPException(403, "admin only")
    stats = billing.platform_stats()
    users = query("SELECT id, email, balance_credits, bonus_credits, total_spent_credits, total_earned_credits, "
                  "referred_by, created_at FROM users ORDER BY id DESC LIMIT 100")
    top_tools = query("SELECT slug, name, kind, price_credits, call_count, revenue_credits FROM tools ORDER BY call_count DESC LIMIT 20")
    return render(request, "admin.html", user=user, stats=stats, users=list(users), top_tools=list(top_tools),
                  funnels=[metrics.funnel(7), metrics.funnel(30)], daily=metrics.daily(14),
                  sources=metrics.sources(30), mcp_clients=metrics.mcp_clients(30))

# ---------- web pages: withdrawals ----------
@app.get("/withdrawals", response_class=HTMLResponse)
def withdrawals_page(request: Request):
    user = require_page_user(request)
    rows = query("SELECT * FROM withdrawals WHERE user_id = ? ORDER BY id DESC LIMIT 50", (user["id"],))
    _, on_hold = billing.earnings_summary(user["id"])
    return render(request, "withdrawals.html", user=user, withdrawals=[dict(r) for r in rows],
                  min_credits=MIN_WITHDRAW_CREDITS, on_hold=on_hold,
                  withdrawable=billing.withdrawable_credits(user["id"]))

@app.get("/admin/withdrawals", response_class=HTMLResponse)
def admin_withdrawals_page(request: Request):
    user = require_page_user(request)
    if not is_admin(user):
        raise HTTPException(403, "admin only")
    pending = query("SELECT w.*, u.email FROM withdrawals w JOIN users u ON u.id = w.user_id WHERE w.status = 'pending' ORDER BY w.id ASC")
    done = query("SELECT w.*, u.email FROM withdrawals w JOIN users u ON u.id = w.user_id WHERE w.status != 'pending' ORDER BY w.id DESC LIMIT 50")
    return render(request, "admin_withdrawals.html", user=user, pending=[dict(r) for r in pending],
                  done=[dict(r) for r in done])

# ---------- run ----------
def run():
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), reload=False)

if __name__ == "__main__":
    run()
