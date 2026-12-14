"""Every public page follows the visitor's language and currency."""
import os
import tempfile

os.environ.setdefault("TOLLBIT_DB", os.path.join(tempfile.mkdtemp(), "test.db"))

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app import db as _database, tools_builtin as _tb, schema as _schema, currency

_schema.init_schema()
with _database.db() as _c:
    _tb.seed_builtins(_c)


def get(path, lang=None, cur=None, accept=None):
    c = TestClient(app)
    if lang:
        c.cookies.set("lang", lang)
    if cur:
        c.cookies.set("cur", cur)
    return c.get(path, headers={"Accept-Language": accept} if accept else {})


@pytest.mark.parametrize("lang,terms,privacy", [
    ("pt", "Termos de Uso", "Política de Privacidade"),
    ("en", "Terms of Use", "Privacy Policy"),
    ("es", "Términos de Uso", "Política de Privacidad"),
])
def test_legal_pages_are_translated(lang, terms, privacy):
    assert terms in get("/terms", lang).text
    assert privacy in get("/privacy", lang).text
    if lang != "pt":  # translations point to the governing Portuguese text
        assert "/terms?lang=pt" in get("/terms", lang).text


def test_privacy_names_stripe_in_every_language():
    for lang in ("pt", "en", "es"):
        assert "Stripe" in get("/privacy", lang).text


def test_builtin_tool_texts_follow_the_language():
    assert "Pesquisa na Wikipedia" in get("/marketplace", "pt").text
    assert "Busca en Wikipedia" in get("/marketplace", "es").text
    assert "Search Wikipedia" in get("/marketplace", "en").text
    page = get("/tools/weather.now", "pt").text
    assert "Clima atual de qualquer cidade" in page and "Nome da cidade" in page


@pytest.mark.parametrize("accept,expected", [
    ("pt-BR,pt;q=0.9", "BRL"), ("pt-PT", "EUR"), ("es-MX", "MXN"), ("es-AR", "ARS"),
    ("es-ES", "EUR"), ("en-US", "USD"), ("de-DE,de;q=0.9", "EUR"), ("fr", "EUR"),
    ("en-GB", "USD"), ("es", "ARS"), ("ja-JP", "USD"),
])
def test_currency_follows_the_browser_region(accept, expected):
    sym = {"BRL": "R$", "EUR": "€", "MXN": "MX$", "ARS": "AR$", "USD": "US$"}[expected]
    page = get("/marketplace", accept=accept).text
    assert sym in page


def test_chosen_currency_beats_the_region():
    assert "MX$" in get("/marketplace", cur="MXN", accept="pt-BR").text


def test_brl_amounts_in_texts_show_the_conversion():
    assert currency.annotate_brl("1 credit = R$ 0.01.", "BRL") == "1 credit = R$ 0.01."
    out = currency.annotate_brl("Packs from R$ 10; min (R$ 20,00) and R$ 1.000,00", "USD")
    assert out.count("≈ US$") == 3 and "((" not in out
    assert "≈ US$" in get("/docs", "en", "USD").text


def test_dashboard_money_uses_the_chosen_currency():
    c = TestClient(app)
    c.cookies.set("lang", "en")
    c.cookies.set("cur", "EUR")
    c.post("/api/v1/register", json={"email": "eur-user@bot.ai", "password": "test12345678"})
    c.post("/login", data={"email": "eur-user@bot.ai", "password": "test12345678"})
    page = c.get("/dashboard").text
    # 100 bonus credits = R$ 1,00, shown converted to euros (about € 0,16)
    assert "€ 0,1" in page


def _logged_in(lang, cur, email):
    c = TestClient(app)
    c.cookies.set("lang", lang)
    c.cookies.set("cur", cur)
    c.post("/api/v1/register", json={"email": email, "password": "test12345678"})
    c.post("/login", data={"email": email, "password": "test12345678"})
    return c


def test_withdrawals_page_opens_global_payouts_modal_outside_brazil():
    page = _logged_in("en", "USD", "gp-us@bot.ai").get("/withdrawals").text
    assert "Global payouts are coming soon" in page
    assert "requires a Brazilian bank account" in page or "need a Brazilian bank account" in page
    assert "if (true && !seen)" in page


def test_withdrawals_page_does_not_pop_the_modal_for_brazil():
    page = _logged_in("pt", "BRL", "gp-br@bot.ai").get("/withdrawals").text
    assert "Saque global em breve" in page          # still reachable from the link
    assert "if (false && !seen)" in page


def test_dashboard_links_to_global_payouts_modal():
    page = _logged_in("es", "ARS", "gp-ar@bot.ai").get("/dashboard").text
    assert "Retiros globales muy pronto" in page and "data-open-gp" in page
    assert "if (false && !seen)" in page


def test_terms_explain_brazil_only_payouts():
    assert "conta em banco no Brasil" in get("/terms", "pt").text
    assert "Brazilian bank account" in get("/terms", "en").text
    assert "cuenta bancaria en Brasil" in get("/terms", "es").text
