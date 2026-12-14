import json, time, hashlib, re, html
from datetime import datetime, timezone
import httpx

from app import net

BUILTIN_TOOLS = {}
HASH_ALGOS = ("md5", "sha1", "sha256", "sha512")
_WIKI_LANG = re.compile(r"^[a-z]{2,3}(-[a-z]{2,8})?$")

def builtin(slug, name, description, price, params):
    def deco(fn):
        BUILTIN_TOOLS[slug] = {"slug": slug, "name": name, "description": description,
                               "price_credits": price, "params": params, "fn": fn}
        return fn
    return deco

def _err(msg):
    return False, None, msg

# 1) time.now - current UTC time
@builtin("time.now", "Time Now", "Current UTC datetime, unix timestamp and ISO week.", 1, [])
def t_time(params):
    d = datetime.now(timezone.utc)
    return True, {"utc": d.isoformat(), "unix": int(d.timestamp()),
                  "iso_week": f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"}, None

# 2) text.stats - text analytics
@builtin("text.stats", "Text Stats", "Word/char/line counts, sha256, base64 and reading time for a text.", 2,
          [{"name": "text", "type": "string", "required": True, "desc": "Input text", "example": "Hello, agents!"}])
def t_text_stats(params):
    text = str(params.get("text", ""))
    words = len(re.findall(r"\S+", text))
    lines = len(text.splitlines())
    return True, {"chars": len(text), "words": words, "lines": lines,
                  "sha256": hashlib.sha256(text.encode()).hexdigest(),
                  "base64_len": len(__import__("base64").b64encode(text.encode())),
                  "reading_seconds": int(words / 200 * 60)}, None

# 3) hash.text - hashing utilities
@builtin("hash.text", "Hash Text", "MD5/SHA1/SHA256/SHA512 hashes of a text.", 1,
          [{"name": "text", "type": "string", "required": True, "desc": "Input text", "example": "Hello, agents!"},
           {"name": "algo", "type": "string", "required": False, "desc": "md5|sha1|sha256|sha512", "default": "sha256"}])
def t_hash(params):
    text = str(params.get("text", ""))
    algo = str(params.get("algo") or "sha256").lower()
    if algo not in HASH_ALGOS:
        return _err("algo must be one of: " + ", ".join(HASH_ALGOS))
    h = hashlib.new(algo, text.encode()).hexdigest()
    return True, {"algo": algo, "hash": h}, None

# 4) url.fetch - fetch a web page
@builtin("url.fetch", "URL Fetch", "Fetch any URL: status, title, meta description, word count and first 2000 chars.", 4,
          [{"name": "url", "type": "string", "required": True, "desc": "Absolute http(s) URL", "example": "https://example.com"}])
def t_url_fetch(params):
    url = str(params.get("url", "")).strip()
    if not url.startswith(("http://", "https://")):
        return _err("url must start with http:// or https://")
    try:
        r, raw, final_url = net.safe_request(
            "GET", url, timeout=15, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (compatible; TollbitBot/1.0)"})
        ctype = r.headers.get("content-type", "")
        title, desc, body = "", "", ""
        if "html" in ctype or "text" in ctype:
            text = raw.decode(r.encoding or "utf-8", errors="replace")
            body = text
            if "html" in ctype:
                body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
                m = re.search(r"<title[^>]*>(.*?)</title>", body, flags=re.S | re.I)
                title = html.unescape(m.group(1)).strip() if m else ""
                m = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', body, flags=re.I)
                desc = html.unescape(m.group(1)).strip() if m else ""
                body = re.sub(r"<[^>]+>", " ", body)
            body = re.sub(r"\s+", " ", body).strip()
        return True, {"status": r.status_code, "final_url": final_url, "content_type": ctype,
                      "title": title, "description": desc, "bytes": len(raw),
                      "word_count": len(re.findall(r"\S+", body)), "excerpt": body[:2000]}, None
    except net.BlockedURL as e:
        return _err(str(e))
    except httpx.TimeoutException:
        return _err("timeout fetching url")
    except Exception as e:
        return _err(f"fetch error: {type(e).__name__}")

# 5) wiki.search - Wikipedia search + summary (great grounding tool)
@builtin("wiki.search", "Wikipedia Search", "Search Wikipedia and get a summary of the top result. Ideal for agent grounding.", 5,
          [{"name": "query", "type": "string", "required": True, "desc": "Search query", "example": "Alan Turing"},
           {"name": "lang", "type": "string", "required": False, "desc": "Language code (pt, en...)", "default": "pt"}])
def t_wiki(params):
    q = str(params.get("query", "")).strip()
    lang = str(params.get("lang") or "pt").strip().lower()
    if not q:
        return _err("query is required")
    if not _WIKI_LANG.match(lang):
        return _err("invalid lang (use a Wikipedia language code such as pt, en, es)")
    try:
        s = httpx.get("https://" + lang + ".wikipedia.org/w/api.php",
                      params={"action": "query", "list": "search", "srsearch": q, "srlimit": 5, "format": "json"},
                      timeout=15).json()
        hits = s.get("query", {}).get("search", [])
        if not hits:
            return True, {"query": q, "results": []}, None
        top = hits[0]["title"]
        p = httpx.get("https://" + lang + ".wikipedia.org/w/api.php",
                      params={"action": "query", "titles": top, "prop": "extracts", "exintro": True,
                              "explaintext": True, "format": "json"}, timeout=15).json()
        pages = p.get("query", {}).get("pages", {})
        extract = next(iter(pages.values()), {}).get("extract", "")
        return True, {"query": q, "top_result": top,
                      "summary": extract[:1500],
                      "results": [{"title": h["title"], "snippet": re.sub(r"<[^>]+>", "", h.get("snippet", ""))} for h in hits]}, None
    except Exception as e:
        return _err(f"wiki error: {type(e).__name__}")

# 6) currency.convert - exchange rates
@builtin("currency.convert", "Currency Convert", "Convert amounts between currencies using live FX rates (free, no API key).", 5,
          [{"name": "amount", "type": "number", "required": True, "desc": "Amount to convert", "example": 100},
           {"name": "from", "type": "string", "required": True, "desc": "Source currency code (USD, BRL...)", "example": "USD"},
           {"name": "to", "type": "string", "required": True, "desc": "Target currency code", "example": "BRL"}])
def t_currency(params):
    try:
        amount = float(params.get("amount", 0))
        frm = str(params.get("from", "")).upper(); to = str(params.get("to", "")).upper()
        rates = httpx.get("https://open.er-api.com/v6/latest/USD", timeout=15).json()
        if rates.get("result") != "success":
            return _err("rates unavailable")
        r = rates["rates"]
        if frm not in r or to not in r:
            return _err(f"unknown currency: {frm} or {to}")
        converted = amount / r[frm] * r[to]
        return True, {"amount": amount, "from": frm, "to": to, "converted": round(converted, 4),
                      "rate": round(r[to] / r[frm], 6), "updated": rates.get("time_last_update_utc")}, None
    except Exception as e:
        return _err(f"currency error: {type(e).__name__}")

# 7) weather.now - current weather (open-meteo, free)
@builtin("weather.now", "Weather Now", "Current weather for any city (free open-meteo API, no key).", 5,
          [{"name": "city", "type": "string", "required": True, "desc": "City name", "example": "São Paulo"},
           {"name": "units", "type": "string", "required": False, "desc": "metric|imperial", "default": "metric"}])
def t_weather(params):
    city = str(params.get("city", "")).strip()
    units = params.get("units", "metric")
    if not city:
        return _err("city is required")
    try:
        geo = httpx.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1, "language": "pt"}, timeout=15).json()
        loc = (geo.get("results") or [None])[0]
        if not loc:
            return _err(f"city not found: {city}")
        w = httpx.get("https://api.open-meteo.com/v1/forecast",
                      params={"latitude": loc["latitude"], "longitude": loc["longitude"], "current_weather": True,
                              "temperature_unit": "fahrenheit" if units == "imperial" else "celsius",
                              "timezone": "auto"}, timeout=15).json()["current_weather"]
        return True, {"city": loc.get("name"), "country": loc.get("country"),
                      "temperature": w["temperature"], "wind_speed_kmh": w["windspeed"],
                      "weather_code": w["weathercode"], "observed_at": w["time"]}, None
    except Exception as e:
        return _err(f"weather error: {type(e).__name__}")

def seed_builtins(conn):
    """Insert or refresh the built-in tools so names, descriptions and prices
    in the database always match the code."""
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for slug, t in BUILTIN_TOOLS.items():
        exists = conn.execute("SELECT id FROM tools WHERE slug = ?", (slug,)).fetchone()
        if exists:
            conn.execute("UPDATE tools SET name = ?, description = ?, price_credits = ?, kind = 'builtin', "
                         "category = 'builtin', active = 1 WHERE slug = ?",
                         (t["name"], t["description"], t["price_credits"], slug))
        else:
            conn.execute("INSERT INTO tools (slug, name, description, category, price_credits, kind, active, created_at) VALUES (?,?,?,?,?,?,?,?)",
                         (slug, t["name"], t["description"], "builtin", t["price_credits"], "builtin", 1, ts))

def execute_tool(slug, params):
    t = BUILTIN_TOOLS.get(slug)
    if not t:
        return False, None, f"unknown builtin tool: {slug}"
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _err("params must be a JSON object")
    try:
        return t["fn"](params)
    except Exception as e:  # never let a tool bug turn into a 500 without refund
        return _err(f"tool error: {type(e).__name__}")


# ---------- translations of the built-in tools' texts (en is the source) ----------
TOOL_I18N = {
    "pt": {
        "time.now": ("Data e hora atuais em UTC, timestamp unix e semana ISO.", {}),
        "text.stats": ("Contagem de palavras, caracteres e linhas, sha256, base64 e tempo de leitura de um texto.",
                       {"text": "Texto de entrada"}),
        "hash.text": ("Hashes MD5, SHA1, SHA256 e SHA512 de um texto.", {"text": "Texto de entrada"}),
        "url.fetch": ("Busca qualquer URL: status, título, meta description, contagem de palavras e os primeiros 2000 caracteres.",
                      {"url": "URL absoluta http(s)"}),
        "wiki.search": ("Pesquisa na Wikipedia e traz o resumo do melhor resultado. Ótimo para dar contexto a agentes.",
                        {"query": "Termo de busca", "lang": "Código do idioma (pt, en...)"}),
        "currency.convert": ("Converte valores entre moedas com cotações atualizadas.",
                             {"amount": "Valor a converter", "from": "Moeda de origem (USD, BRL...)", "to": "Moeda de destino"}),
        "weather.now": ("Clima atual de qualquer cidade.", {"city": "Nome da cidade"}),
    },
    "es": {
        "time.now": ("Fecha y hora actuales en UTC, timestamp unix y semana ISO.", {}),
        "text.stats": ("Conteo de palabras, caracteres y líneas, sha256, base64 y tiempo de lectura de un texto.",
                       {"text": "Texto de entrada"}),
        "hash.text": ("Hashes MD5, SHA1, SHA256 y SHA512 de un texto.", {"text": "Texto de entrada"}),
        "url.fetch": ("Obtiene cualquier URL: estado, título, meta description, conteo de palabras y los primeros 2000 caracteres.",
                      {"url": "URL absoluta http(s)"}),
        "wiki.search": ("Busca en Wikipedia y devuelve el resumen del mejor resultado. Ideal para dar contexto a agentes.",
                        {"query": "Término de búsqueda", "lang": "Código de idioma (pt, en...)"}),
        "currency.convert": ("Convierte montos entre monedas con cotizaciones actualizadas.",
                             {"amount": "Monto a convertir", "from": "Moneda de origen (USD, BRL...)", "to": "Moneda de destino"}),
        "weather.now": ("Clima actual de cualquier ciudad.", {"city": "Nombre de la ciudad"}),
    },
}


def tool_description(tool, locale):
    """Description of a tool row in `locale`; publisher tools keep their own text."""
    entry = TOOL_I18N.get(locale, {}).get(tool["slug"]) if tool["kind"] == "builtin" else None
    return entry[0] if entry else (tool["description"] or tool["name"])


def param_description(slug, param, locale):
    entry = TOOL_I18N.get(locale, {}).get(slug)
    return (entry[1].get(param["name"]) if entry else None) or param.get("desc", "")
