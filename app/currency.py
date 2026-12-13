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
"""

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