"""Currency layer: local-currency price *display* on top of BRL credits.

Model (see app/config.py): 1 credit = R$ 0.01. Every other currency is only a
display conversion through USD cross rates; nothing is ever charged or paid
out in them.

`fx_to_usd` = local units per 1 USD. The values below are a static fallback;
a background refresher keeps them current (start_fx_refresher).

detect_currency: cookie `cur` > ?cur= > locale default (pt->BRL, es->ARS) > USD.
"""
import re
import json
import logging
import os
import threading
import time
import urllib.request

log = logging.getLogger("tollbit.currency")

CUR_COOKIE = "cur"

CURRENCIES = {
    # symbol, fx_to_usd (local units per 1 USD) - static fallback values
    "USD": {"symbol": "US$", "fx_to_usd": 1.0},
    "BRL": {"symbol": "R$",  "fx_to_usd": 5.745},
    "EUR": {"symbol": "€",   "fx_to_usd": 0.9275},
    "ARS": {"symbol": "AR$", "fx_to_usd": 1633.6},
    "MXN": {"symbol": "MX$", "fx_to_usd": 19.7},
}
_DECIMAL_COMMA = ("BRL", "ARS", "EUR")

# locale -> default currency (pt-BR visitors see BRL, es-* see ARS, etc.)
_LOCALE_DEFAULT = {"pt": "BRL", "es": "ARS"}


def _norm(code):
    code = str(code or "").strip().upper()
    return code if code in CURRENCIES else None


def _fmt(value, code):
    """Format an amount; sub-cent amounts keep 4 decimals so tiny per-call
    prices never show up as 0.00."""
    decimals = 2 if value == 0 or abs(value) >= 0.1 else 4
    txt = f"{value:,.{decimals}f}"
    if decimals > 2:
        txt = txt.rstrip("0")
        if len(txt.split(".")[1]) < 2:
            txt += "0" * (2 - len(txt.split(".")[1]))
    if code in _DECIMAL_COMMA:
        txt = txt.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{CURRENCIES[code]['symbol']} {txt}"


def brl_to(amount_brl, code):
    """Convert a BRL amount to `code` via USD cross rates."""
    if code == "BRL":
        return amount_brl
    return amount_brl / CURRENCIES["BRL"]["fx_to_usd"] * CURRENCIES[code]["fx_to_usd"]


def format_price(credits, currency="USD"):
    """Price of `credits` credits (1 credit = R$ 0.01) in the given currency."""
    code = _norm(currency) or "USD"
    return _fmt(brl_to(credits / 100.0, code), code)


_BRL_AMOUNT = re.compile(r"R\$ ?(\d[\d.,]*\d|\d)")


def _parse_brl(txt):
    """'0.01' / '0,01' / '10' / '1.000,00' / '1,000.00' -> float."""
    last = max(txt.rfind("."), txt.rfind(","))
    if last < 0:
        return float(txt)
    if len(txt) - last - 1 == 3:          # '1.000' -> thousands separator only
        return float(re.sub(r"[.,]", "", txt))
    whole, frac = re.sub(r"[.,]", "", txt[:last]), txt[last + 1:]
    return float(f"{whole}.{frac}")


def annotate_brl(text, currency="USD"):
    """Add the converted value after every 'R$ x' in a sentence when the
    visitor uses another currency: 'R$ 10' -> 'R$ 10 ≈ US$ 1.74'."""
    code = _norm(currency) or "USD"
    if code == "BRL" or "R$" not in text:
        return text

    def repl(m):
        try:
            value = _parse_brl(m.group(1))
        except ValueError:
            return m.group(0)
        return f"{m.group(0)} ≈ {_fmt(brl_to(value, code), code)}"
    return _BRL_AMOUNT.sub(repl, text)


def format_price_from_brl(cents_brl, currency="USD"):
    """Convert a BRL-cent amount (packs, revenue) to `currency` for display."""
    code = _norm(currency) or "USD"
    return _fmt(brl_to(cents_brl / 100.0, code), code)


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
    code = _from_accept_language(request.headers.get("accept-language", ""))
    if code:
        return code
    locale = getattr(request.state, "locale", "en")
    return _LOCALE_DEFAULT.get(locale, "USD")


# country (region subtag of Accept-Language) -> currency
_EURO = ("AT", "BE", "CY", "DE", "EE", "ES", "FI", "FR", "GR", "HR", "IE", "IT", "LT", "LU", "LV",
         "MT", "NL", "PT", "SI", "SK")
_REGION = {"BR": "BRL", "AR": "ARS", "MX": "MXN", "US": "USD", **{c: "EUR" for c in _EURO}}
# languages spoken mostly in the euro area, when the browser sends no region
_LANG_EUR = ("de", "fr", "it", "nl", "fi", "el", "et", "lv", "lt", "sk", "sl", "mt", "ga")


def _from_accept_language(header):
    """Currency from the browser's preferred languages: 'es-MX' -> MXN,
    'pt-PT' -> EUR, 'de' -> EUR. The first tag that maps wins; None if none."""
    for part in str(header or "").split(",")[:6]:
        tag = part.split(";")[0].strip().replace("_", "-")
        if not tag:
            continue
        bits = tag.split("-")
        lang, region = bits[0].lower(), (bits[1].upper() if len(bits) > 1 and len(bits[1]) == 2 else "")
        if region in _REGION:
            return _REGION[region]
        if region:
            return None if lang in ("en", "pt", "es") else ("EUR" if lang in _LANG_EUR else None)
        if lang in _LANG_EUR:
            return "EUR"
        if lang in ("en", "pt", "es"):
            return None
    return None


def currency_options():
    """[(code, label), ...] for the currency selector."""
    labels = {"USD": "USD US$", "BRL": "BRL R$", "EUR": "EUR €", "ARS": "ARS", "MXN": "MXN"}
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

        new_fx = {
            "BRL": _bid("USDBRL"),
            "EUR": 1.0 / _bid("EURUSD"),
            "ARS": 1.0 / _bid("ARSUSD"),
            "MXN": 1.0 / _bid("MXNUSD"),
        }
        for code, fx in new_fx.items():
            CURRENCIES[code]["fx_to_usd"] = round(fx, 6)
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