"""Tollbit - main FastAPI application (part 1: setup, auth, web pages)."""
import os, json, time, uuid, secrets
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
from app.config import TOPUP_PACKS, STRIPE_MODE, PLATFORM_FEE_PCT, REFERRAL_SHARE_PCT, SIGNUP_BONUS_CREDITS

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")
SESSION_COOKIE = "tollbit_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30

@asynccontextmanager
async def lifespan(app):
    from app import schema as _schema
    _schema.init_schema()
    withdrawals.init_withdrawals_db()
    with db() as c:
        tools_builtin.seed_builtins(c)
    currency.start_fx_refresher()
    yield

app = FastAPI(title="Tollbit", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(withdrawals.router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATE_DIR)
# global helpers available to every template (locale/currency/t come from render())
templates.env.globals["lang_options"] = i18n.lang_options()
templates.env.globals["currency_options"] = currency.currency_options()


@app.middleware("http")
async def i18n_middleware(request, call_next):
    """Resolve UI locale + currency once per request and expose them via
    request.state so every template/route can render translated prices."""
    session_user = get_session_user(request)
    request.state.locale = i18n.get_locale(request, session_user)
    request.state.currency = currency.detect_currency(request)
    return await call_next(request)

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    svg = "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>\u26a1</text></svg>"
    return Response(content=svg, media_type="image/svg+xml")

def create_session(user_id):
    token = secrets.token_urlsafe(32)
    expires = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + SESSION_TTL_SECONDS))
    execute("INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?,?,?,?)", (token, user_id, expires, now()))
    return token

def get_session_user(request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    row = one("SELECT * FROM sessions WHERE token = ?", (token,))
    if not row:
        return None
    if row["expires_at"] < now():
        execute("DELETE FROM sessions WHERE token = ?", (token,))
        return None
    return one("SELECT * FROM users WHERE id = ?", (row["user_id"],))

def get_bearer_user(request):
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        key = auth[7:].strip()
        if key.startswith(security.API_PREFIX):
            return one("SELECT * FROM users WHERE api_key = ?", (key,))
    return None

def current_user(request):
    # API key wins when both are present (API-first behavior)
    return get_bearer_user(request) or get_session_user(request)

def tool_by_slug(slug):
    return one("SELECT * FROM tools WHERE slug = ? AND active = 1", (slug,))

def render(request, name, **ctx):
    locale = getattr(request.state, "locale", "en")
    cur = getattr(request.state, "currency", "USD")
    ctx.setdefault("locale", locale)
    ctx.setdefault("currency", cur)
    ctx.setdefault("t", lambda key, **kw: i18n.t(locale, key, **kw))
    ctx.setdefault("fmt_price", lambda credits: currency.format_price(credits, cur))
    ctx.setdefault("fmt_price_brl", lambda cents: currency.format_price_from_brl(cents, cur))
    return templates.TemplateResponse(request, name, ctx)


# ---------- language / currency selectors ----------
@app.get("/lang/{code}")
async def set_lang(request: Request, code: str):
    """Set the `lang` cookie (and persist it for logged-in users), then go back."""
    resolved = i18n.normalize(code) or "en"
    target = request.headers.get("referer") or "/"
    if not target.startswith("http"):
        target = "/"
    resp = RedirectResponse(target, status_code=303)
    resp.set_cookie(i18n.LANG_COOKIE, resolved, max_age=60 * 60 * 24 * 365, samesite="lax")
    user = get_session_user(request)
    if user:
        execute("UPDATE users SET locale = ? WHERE id = ?", (resolved, user["id"]))
    return resp


@app.get("/cur/{code}")
async def set_cur(request: Request, code: str):
    """Set the `cur` cookie (and persist it for logged-in users), then go back."""
    resolved = currency._norm(code) or "USD"
    target = request.headers.get("referer") or "/"
    if not target.startswith("http"):
        target = "/"
    resp = RedirectResponse(target, status_code=303)
    resp.set_cookie(currency.CUR_COOKIE, resolved, max_age=60 * 60 * 24 * 365, samesite="lax")
    user = get_session_user(request)
    if user:
        execute("UPDATE users SET currency = ? WHERE id = ?", (resolved, user["id"]))
    return resp

def x402_response(user, tool):
    price = int(tool["price_credits"])
    return JSONResponse(
        status_code=402,
        content={
            "error": "payment_required",
            "message": f"This tool costs {price} credits. Your balance: {user['balance_credits']}.",
            "x402": {
                "version": "1",
                "amount_credits": price,
                "currency": "BRL-CREDIT",
                "pay_to": "/api/v1/billing/topup",
                "instructions": "POST /api/v1/billing/topup with a pack, then call the tool again.",
                "topup_packs": TOPUP_PACKS,
            },
        },
    )


# ---------- publisher tool proxy (with SSRF guard) ----------
import ipaddress, socket
from urllib.parse import urlparse
import httpx

def _is_private(host):
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return True
    return False

def run_publisher_call(tool, params):
    url = tool["endpoint_url"]
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, None, "invalid endpoint url"
    if _is_private(parsed.hostname):
        return False, None, "endpoint not allowed (private/loopback host blocked)"
    method = (tool["endpoint_method"] or "POST").upper()
    headers = {"User-Agent": "Tollbit/1.0", "Accept": "application/json"}
    try:
        headers.update(json.loads(tool["headers_json"] or "{}"))
    except Exception:
        pass
    body = None
    tpl = tool["body_template"] or ""
    if tpl:
        filled = tpl
        for k, v in (params or {}).items():
            filled = filled.replace("{{" + k + "}}", str(v))
        if method == "GET":
            return False, None, "GET with body_template not supported; use POST"
        body = json.dumps(json.loads(filled) if filled.strip().startswith("{") else {"input": filled})
        headers["Content-Type"] = "application/json"
    else:
        if method == "GET" and params:
            from urllib.parse import urlencode
            url = url + ("?" if "?" in url else "&") + urlencode(params)
        else:
            body = json.dumps(params or {})
            headers["Content-Type"] = "application/json"
    t0 = time.time()
    try:
        r = httpx.request(method, url, headers=headers, content=body, timeout=30, follow_redirects=False)
        latency = int((time.time() - t0) * 1000)
        try:
            data = r.json()
        except Exception:
            data = r.text[:2000]
        if r.status_code >= 400:
            return False, None, f"endpoint returned HTTP {r.status_code}"
        return True, {"status": r.status_code, "data": data, "latency_ms": latency}, None
    except Exception as e:
        return False, None, f"endpoint error: {type(e).__name__}"


# ---------- central call engine ----------
def execute_call(user, tool, params):
    """Bill + execute one tool call for an authenticated user.
    Returns (status, payload) where status is 'ok' | 'payment_required' | 'error'."""
    tool = tool_by_slug(tool["slug"])
    if not tool:
        return "error", {"error": "tool_not_found", "message": f"tool '{tool['slug']}' not found or inactive"}
    price = int(tool["price_credits"])
    request_id = str(uuid.uuid4())
    if price > 0:
        ok, cost, fee, err = billing.charge_for_call(user, tool)
        if not ok:
            return "payment_required", {"error": "insufficient_credits", "needed_credits": price,
                                          "balance": user["balance_credits"],
                                          "topup": TOPUP_PACKS[0]}
    else:
        ok, cost, fee, err = True, 0, 0, None
        with db() as c:
            execute("UPDATE tools SET call_count = call_count + 1 WHERE id = ?", (tool["id"],))
    if tool["kind"] == "publisher":
        run_ok, result, run_err = run_publisher_call(tool, params)
    else:
        run_ok, result, run_err = tools_builtin.execute_tool(tool["slug"], params)
    billing.log_call(request_id, user["id"], tool["id"], run_ok, cost, fee,
                     int(result.get("latency_ms", 0)) if isinstance(result, dict) else 0,
                     params, run_err)
    if not run_ok and cost > 0:
        billing.add_credits(user["id"], cost, "refund", f"failed call:{tool['slug']}")
        cost = 0
    if run_ok:
        return "ok", {"request_id": request_id, "tool": tool["slug"], "cost_credits": cost, "result": result}
    return "error", {"request_id": request_id, "tool": tool["slug"], "cost_credits": 0,
                     "error": run_err or "execution_failed"}


# ---------- web pages ----------
@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    user = current_user(request)
    stats = billing.platform_stats()
    return render(request, "landing.html", user=user, stats=stats, packs=TOPUP_PACKS,
                  base_url=str(request.base_url).rstrip("/"), stripe_mode=STRIPE_MODE)

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return render(request, "login.html", user=None)

@app.post("/login")
async def login(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()
    password = str(form.get("password", ""))
    user = one("SELECT * FROM users WHERE email = ?", (email,))
    if not user or not security.verify_password(password, user["password_hash"]):
        locale = getattr(request.state, "locale", "en")
        return render(request, "login.html", user=None, error=i18n.t(locale, "err.login_invalid"))
    token = create_session(user["id"])
    resp = RedirectResponse("/dashboard", status_code=303)
    resp.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TTL_SECONDS, httponly=True, samesite="lax")
    return resp

@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request, ref: str = ""):
    return render(request, "signup.html", user=None, ref=ref)

@app.post("/signup")
async def signup(request: Request):
    form = await request.form()
    email = str(form.get("email", "")).strip().lower()
    password = str(form.get("password", ""))
    name = str(form.get("name", "")).strip() or None
    ref_code = str(form.get("referral_code", "")).strip().upper()
    locale = getattr(request.state, "locale", "en")
    if not email or not password or len(password) < 8:
        return render(request, "signup.html", user=None, error=i18n.t(locale, "err.signup_invalid"), ref=ref_code)
    if one("SELECT id FROM users WHERE email = ?", (email,)):
        return render(request, "signup.html", user=None, error=i18n.t(locale, "err.signup_exists"), ref=ref_code)
    referrer = one("SELECT id FROM users WHERE referral_code = ?", (ref_code,)) if ref_code else None
    pw = security.hash_password(password)
    key = security.new_api_key()
    code = security.new_referral_code()
    uid = execute("INSERT INTO users (email, password_hash, name, api_key, referral_code, referred_by, balance_credits, created_at) VALUES (?,?,?,?,?,?,?,?)",
                  (email, pw, name, key, code, referrer["id"] if referrer else None, 0, now()))
    billing.grant_signup_bonus(uid)
    token = create_session(uid)
    resp = RedirectResponse("/dashboard?welcome=1", status_code=303)
    resp.set_cookie(SESSION_COOKIE, token, max_age=SESSION_TTL_SECONDS, httponly=True, samesite="lax")
    return resp

@app.get("/logout")
def logout(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        execute("DELETE FROM sessions WHERE token = ?", (token,))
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
    referred = query("SELECT email, balance_credits, total_spent_credits, created_at FROM users WHERE referred_by = ? ORDER BY id DESC LIMIT 20", (user["id"],))
    my_tools = query("SELECT * FROM tools WHERE owner_id = ? ORDER BY id DESC", (user["id"],))
    return render(request, "dashboard.html", user=user, usage=list(usage), ledger=list(ledger),
                  referred=list(referred), my_tools=list(my_tools), packs=TOPUP_PACKS, stripe_mode=STRIPE_MODE,
                  base_url=str(request.base_url).rstrip("/"))

@app.get("/marketplace", response_class=HTMLResponse)
def marketplace(request: Request):
    user = current_user(request)
    tools = query("SELECT * FROM tools WHERE active = 1 ORDER BY kind DESC, call_count DESC")
    return render(request, "marketplace.html", user=user, tools=list(tools))

@app.get("/tools/{slug}", response_class=HTMLResponse)
def tool_page(request: Request, slug: str):
    user = current_user(request)
    tool = tool_by_slug(slug)
    if not tool:
        raise HTTPException(status_code=404, detail="tool not found")
    return render(request, "tool.html", user=user, tool=tool,
                  base_url=str(request.base_url).rstrip("/"))


# ---------- API: agent-facing ----------
class RegisterIn(BaseModel):
    email: str
    password: str
    name: Optional[str] = None
    referral_code: Optional[str] = None

@app.post("/api/v1/register")
def api_register(body: RegisterIn):
    email = body.email.strip().lower()
    if not email or "@" not in email:
        raise HTTPException(400, "invalid email")
    if len(body.password) < 8:
        raise HTTPException(400, "password must have 8+ characters")
    if one("SELECT id FROM users WHERE email = ?", (email,)):
        raise HTTPException(409, "email already registered")
    referrer = one("SELECT id FROM users WHERE referral_code = ?", (body.referral_code.strip().upper(),)) if body.referral_code else None
    uid = execute("INSERT INTO users (email, password_hash, name, api_key, referral_code, referred_by, balance_credits, created_at) VALUES (?,?,?,?,?,?,?,?)",
                  (email, security.hash_password(body.password), body.name, security.new_api_key(),
                   security.new_referral_code(), referrer["id"] if referrer else None, 0, now()))
    billing.grant_signup_bonus(uid)
    user = one("SELECT * FROM users WHERE id = ?", (uid,))
    return {"api_key": user["api_key"], "referral_code": user["referral_code"],
            "balance_credits": user["balance_credits"], "bonus_credits": SIGNUP_BONUS_CREDITS,
            "docs": "/llms.txt", "mcp_endpoint": "/mcp"}

def api_user(request):
    user = current_user(request)
    if not user:
        raise HTTPException(401, "missing or invalid API key (Authorization: Bearer tb_live_...)")
    return user

@app.get("/api/v1/me")
def api_me(request: Request):
    user = api_user(request)
    stats = one("SELECT COUNT(*) AS calls, SUM(cost_credits) AS spent FROM calls WHERE user_id = ?", (user["id"],))
    return {"email": user["email"], "api_key": user["api_key"], "referral_code": user["referral_code"],
            "balance_credits": user["balance_credits"],
            "total_spent_credits": user["total_spent_credits"], "total_earned_credits": user["total_earned_credits"],
            "calls": stats["calls"] or 0, "spent_credits": stats["spent"] or 0}

@app.get("/api/v1/tools")
def api_tools(request: Request):
    api_user(request)
    tools = query("SELECT slug, name, description, category, price_credits, kind, call_count FROM tools WHERE active = 1 ORDER BY kind DESC, slug")
    return {"tools": [dict(t) for t in tools], "note": f"call via POST /api/v1/tools/{{slug}}/call with {{'params': {{...}}}}; publisher tools keep {PLATFORM_FEE_PCT}% platform fee"}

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
    if not slug.isidentifier() and not all(c.isalnum() or c in "-_." for c in slug):
        raise HTTPException(400, "invalid slug")
    if one("SELECT id FROM tools WHERE slug = ?", (slug,)):
        raise HTTPException(409, "slug already taken")
    if body.price_credits < 1 or body.price_credits > 10000:
        raise HTTPException(400, "price_credits must be 1..10000")
    tid = execute("INSERT INTO tools (slug, name, description, category, price_credits, kind, owner_id, endpoint_url, endpoint_method, body_template, headers_json, active, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,1,?)",
                  (slug, body.name.strip(), body.description or "", body.category or "general",
                   body.price_credits, "publisher", user["id"], body.endpoint_url.strip(),
                   (body.endpoint_method or "POST").upper(), body.body_template or "",
                   json.dumps(body.headers or {}), now()))
    return {"published": True, "tool_id": tid, "slug": slug,
            "economics": f"each call: you earn {body.price_credits * (100 - PLATFORM_FEE_PCT) // 100} credits, platform keeps {PLATFORM_FEE_PCT}%"}

class TopupIn(BaseModel):
    pack_index: int = 0

@app.post("/api/v1/billing/topup")
def api_topup(request: Request, body: TopupIn = None):
    user = api_user(request)
    idx = body.pack_index if body else 0
    if not (0 <= idx < len(TOPUP_PACKS)):
        raise HTTPException(400, "invalid pack_index")
    pack = TOPUP_PACKS[idx]
    tid = billing.create_topup(user["id"], pack)
    if STRIPE_MODE == "demo":
        billing.confirm_topup(tid, provider="demo")
        return {"provider": "demo", "topup_id": tid, "credits": pack["credits"],
                "balance_credits": one("SELECT balance_credits FROM users WHERE id = ?", (user["id"],))["balance_credits"],
                "note": "demo mode: credits added instantly. Set STRIPE_SECRET_KEY for real payments."}
    return {"provider": "stripe", "topup_id": tid, "status": "pending",
            "checkout_url": f"/api/v1/billing/checkout/{tid}", "note": "complete checkout, then poll /api/v1/billing/status/{tid}"}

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
    rows = query("SELECT delta, kind, note, created_at FROM ledger WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user["id"], min(limit, 500)))
    return {"balance_credits": user["balance_credits"], "ledger": [dict(r) for r in rows]}

@app.get("/api/v1/usage")
def api_usage(request: Request, days: int = 30):
    user = api_user(request)
    rows = query("SELECT substr(created_at,1,10) AS day, COUNT(*) AS calls, SUM(cost_credits) AS credits, SUM(ok) AS ok_calls FROM calls WHERE user_id = ? GROUP BY day ORDER BY day DESC LIMIT ?", (user["id"], min(days, 365)))
    return {"usage": [dict(r) for r in rows]}

@app.get("/api/v1/referrals")
def api_referrals(request: Request):
    user = api_user(request)
    rows = query("SELECT u.email, u.balance_credits, u.total_spent_credits, u.created_at, (SELECT SUM(delta) FROM ledger WHERE user_id = ? AND kind = 'referral_earn') AS earned FROM users u WHERE u.referred_by = ? ORDER BY u.id DESC", (user["id"], user["id"]))
    return {"referral_code": user["referral_code"],
            "share_pct": REFERRAL_SHARE_PCT,
            "signup_url": f"/signup?ref={user['referral_code']}",
            "referrals": [dict(r) for r in rows]}


# ---------- MCP (JSON-RPC) ----------
@app.post("/mcp")
async def mcp_endpoint(request: Request):
    auth = request.headers.get("authorization", "")
    key = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    user = one("SELECT * FROM users WHERE api_key = ?", (key,)) if key else None
    if not user:
        return JSONResponse({"jsonrpc": "2.0", "error": {"code": -32001, "message": "unauthorized: use Authorization: Bearer tb_live_..."}}, status_code=401)
    body = await request.json()
    with db() as c:
        return mcp.handle_mcp(c, user, body)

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
        "description": "Tollbit - pay-per-call marketplace for AI agent tools. Agents call tools (weather, time, hash, URL fetch, currency, custom HTTP endpoints) and pay in micro-credits; publishers sell their endpoints and earn credits. 1 credit = R$ 0.01, 100 free credits on signup.",
        "version": "1.0.0",
        "websiteUrl": "https://tollbit.online",
        "docsUrl": "https://tollbit.online/docs",
        "remotes": [
            {
                "type": "http",
                "url": "https://tollbit.online/mcp",
                "name": "tollbit-mcp",
                "authentication": {
                    "required": True,
                    "schemes": [
                        {
                            "type": "http",
                            "auth_method": "bearer",
                            "description": "API key issued at POST /api/v1/register; keys start with tb_live_",
                        }
                    ],
                },
            }
        ],
        "capabilities": {
            "tools": {"listChanged": True},
        },
        "tools_available": True,
        "contactEmail": "support@tollbit.online",
        "metadata": {
            "credits_value_brl": 0.01,
            "signup_bonus_credits": SIGNUP_BONUS_CREDITS,
            "platform_fee_pct": PLATFORM_FEE_PCT,
            "referral_share_pct": REFERRAL_SHARE_PCT,
            "llms_txt": "https://tollbit.online/llms.txt",
            "llms_full_txt": "https://tollbit.online/llms-full.txt",
            "openapi": "https://tollbit.online/api/openapi.json",
        },
    })

@app.get("/docs", response_class=HTMLResponse)
def docs_page(request: Request):
    return render(request, "docs.html", user=current_user(request), packs=TOPUP_PACKS)

@app.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request):
    return render(request, "privacy.html")

@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    user = require_page_user(request)
    emails = os.environ.get("TOLLBIT_ADMIN_EMAILS", "").split(",")
    is_admin = user["is_admin"] or (user["email"] in [e.strip() for e in emails if e.strip()])
    if not is_admin:
        raise HTTPException(403, "admin only")
    stats = billing.platform_stats()
    users = query("SELECT id, email, balance_credits, total_spent_credits, created_at FROM users ORDER BY id DESC LIMIT 100")
    top_tools = query("SELECT slug, name, kind, price_credits, call_count, revenue_credits FROM tools ORDER BY call_count DESC LIMIT 20")
    return render(request, "admin.html", user=user, stats=stats, users=list(users), top_tools=list(top_tools))

# ---------- web pages: withdrawals ----------
@app.get("/withdrawals", response_class=HTMLResponse)
def withdrawals_page(request: Request):
    user = require_page_user(request)
    rows = query("SELECT * FROM withdrawals WHERE user_id = ? ORDER BY id DESC LIMIT 50", (user["id"],))
    return render(request, "withdrawals.html", user=user, withdrawals=[dict(r) for r in rows],
                  min_credits=withdrawals.MIN_WITHDRAW_CREDITS, stripe_mode=STRIPE_MODE)

@app.get("/admin/withdrawals", response_class=HTMLResponse)
def admin_withdrawals_page(request: Request):
    user = require_page_user(request)
    emails = os.environ.get("TOLLBIT_ADMIN_EMAILS", "").split(",")
    is_admin = user["is_admin"] or (user["email"] in [e.strip() for e in emails if e.strip()])
    if not is_admin:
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
