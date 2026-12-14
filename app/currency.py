"""Currency layer: local-currency price display on top of the USD-credit model.

Model: 1 credit = US$ 0.01 (USD base). `rate_per_credit` is how many local
currency units one credit is worth (0.01 USD × fx_to_usd). Values below are
market FX of 2026-12-11 (AwesomeAPI); BRL follows the commercial dollar
(dólar comercial). PLACEHOLDERS: update by hand, or plug in a live FX source
(BCB PTAX API) later.

`fx_to_usd` = how many local units per 1 USD (used to convert the BRL-priced
top-up packs, whose price_cents are stored in BRL cents).

detect_currency mirrors the locale resolution: cookie `cur` > ?cur= >
locale default (pt→BRL, es→ARS) > USD — the displayed currency always
reflects the visitor's location.

FX rates are kept fresh by a background refresher (see start_fx_refresher):
live rates are fetched periodically and applied in place; if the fetch ever
fails, the static values in CURRENCIES below keep working as a fallback.
"""
import json
import logging
import os
import threading
import time
import urllib.request

log = logging.getLogger("tollbit.currency")

CUR_COOKIE = "cur"

CURRENCIES = {
    # symbol, rate_per_credit (local units per 1 credit), fx_to_usd (local per USD)
    "USD": {"symbol": "$",    "rate_per_credit": 0.01,    "fx_to_usd": 1.0},
    "BRL": {"symbol": "R$",   "rate_per_credit": 0.05745, "fx_to_usd": 5.745},
    "EUR": {"symbol": "€",    "rate_per_credit": 0.00928, "fx_to_usd": 0.9275},
    "ARS": {"symbol": "AR$",  "rate_per_credit": 16.336,  "fx_to_usd": 1633.6},
    "MXN": {"symbol": "MX$",  "rate_per_credit": 0.197,   "fx_to_usd": 19.7},
}

# locale -> default currency (pt-BR visitors see BRL, es-* see ARS, etc.)
_LOCALE_DEFAULT = {"pt": "BRL", "es": "ARS"}


def _norm(code):
    code = str(code or "").strip().upper()
    return code if code in CURRENCIES else None


def _fmt(value, code):
    """Format a float with the right decimal separator for the currency."""
    txt = f"{value:,.2f}"
    if code in ("BRL", "ARS"):  # pt-br / es-ar style: comma as decimal separator
        txt = txt.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{CURRENCIES[code]['symbol']} {txt}"


def format_price(credits, currency="USD"):
    """Price of `credits` credits in the given currency."""
    code = _norm(currency) or "USD"
    return _fmt(credits * CURRENCIES[code]["rate_per_credit"], code)


def format_price_from_brl(cents_brl, currency="USD"):
    """Convert a BRL-cent amount (top-up packs / revenue stats) to `currency`."""
    code = _norm(currency) or "USD"
    usd_cents = cents_brl / CURRENCIES["BRL"]["fx_to_usd"]
    local_units = (usd_cents / 100.0) * CURRENCIES[code]["fx_to_usd"]
    return _fmt(local_units, code)


def detect_currency(request):
    """Resolve display currency: cookie `cur` > ?cur= > locale default > USD.

    `request.state.locale` must already be set (i18n middleware runs first).
    """
    code = _norm(request.cookies.get(CUR_COOKIE))
    if code:
        return code
    try:
        code = _norm(request.query_params.get("cur"))
    except Exception:
        code = None
    if code:
        return code
    locale = getattr(request.state, "locale", "en")
    return _LOCALE_DEFAULT.get(locale, "USD")


def currency_options():
    """[(code, label), ...] for the currency selector."""
    labels = {"USD": "USD $", "BRL": "BRL R$", "EUR": "EUR €", "ARS": "ARS", "MXN": "MXN"}
    return [(c, labels.get(c, c)) for c in CURRENCIES]


# ---------------------------------------------------------------------------
# Dynamic FX rates (stdlib only — no new dependencies)
# ---------------------------------------------------------------------------
# Source: AwesomeAPI (free, no key). Swap via TOLLBIT_FX_URL to any endpoint
# returning {"USDBRL": {"bid": ...}, "EURUSD": {...}, "ARSUSD": {...}, "MXNUSD": {...}}.
FX_URL = os.environ.get(
    "TOLLBIT_FX_URL",
    "https://economia.awesomeapi.com.br/json/last/USD-BRL,EUR-USD,ARS-USD,MXN-USD",
)
FX_TTL = int(os.environ.get("TOLLBIT_FX_TTL", str(6 * 3600)))   # refresh interval
FX_RETRY_SECONDS = 300                                          # retry after a failure

_fx_ts = 0.0           # epoch of the last successful refresh (0 = never)
_fx_last_ok = None     # outcome of the last attempt (True/False/None)
_fx_lock = threading.Lock()
_fx_started = False


def refresh_rates(force=False):
    """Fetch live FX rates and update CURRENCIES in place.

    Returns True on success. On failure the static placeholder values are
    kept, so price rendering never breaks. With force=False this is a no-op
    while the cached rates are fresher than FX_TTL.
    """
    global _fx_ts, _fx_last_ok
    if not force and (time.time() - _fx_ts) < FX_TTL:
        return True
    try:
        req = urllib.request.Request(FX_URL, headers={"User-Agent": "Tollbit/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        def _bid(key):
            return float(data[key]["bid"])

        # fx_to_usd = local units per 1 USD; rate_per_credit = 0.01 USD × fx
        new_fx = {
            "BRL": _bid("USDBRL"),
            "EUR": 1.0 / _bid("EURUSD"),
            "ARS": 1.0 / _bid("ARSUSD"),
            "MXN": 1.0 / _bid("MXNUSD"),
        }
        for code, fx in new_fx.items():
            CURRENCIES[code]["fx_to_usd"] = round(fx, 6)
            CURRENCIES[code]["rate_per_credit"] = round(0.01 * fx, 7)
        _fx_ts = time.time()
        _fx_last_ok = True
        log.info(
            "FX rates refreshed: BRL=%.4f EUR=%.4f ARS=%.1f MXN=%.2f per USD",
            new_fx["BRL"], new_fx["EUR"], new_fx["ARS"], new_fx["MXN"],
        )
        return True
    except Exception as e:
        _fx_last_ok = False
        log.warning("FX refresh failed (%s) — keeping static placeholder rates", e)
        return False


def rates_status():
    """Human-readable FX source status (useful for debugging/admin)."""
    if _fx_ts:
        age = int(time.time() - _fx_ts)
        return f"live rates fetched {age}s ago"
    return "static placeholder rates (no live FX fetched yet)"


def _fx_worker():
    while True:
        if (time.time() - _fx_ts) >= FX_TTL:
            refresh_rates(force=True)
        time.sleep(FX_TTL if _fx_last_ok else FX_RETRY_SECONDS)


def start_fx_refresher():
    """Start the background FX refresher. Idempotent; call once at app startup."""
    global _fx_started
    with _fx_lock:
        if _fx_started:
            return
        _fx_started = True
    threading.Thread(target=_fx_worker, name="tollbit-fx", daemon=True).start()