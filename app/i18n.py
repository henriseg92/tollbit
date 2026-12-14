"""i18n layer: translation dictionaries (en/pt/es), locale resolution and lookup.

Resolution order (see get_locale):
  1. cookie `lang`
  2. query param ?lang=
  3. user's persisted `locale` column (when logged in)   [decided: session fallback]
  4. Accept-Language header
  5. fallback "en"

No external dependencies — pure Python + string dicts.
"""

SUPPORTED = ("en", "pt", "es")
DEFAULT_LOCALE = "en"
LANG_COOKIE = "lang"

DICTS = {
    "en": {
        # nav / base
        "nav.marketplace": "Marketplace",
        "nav.dashboard": "Dashboard",
        "nav.withdrawals": "Withdraw",
        "nav.docs": "Docs",
        "nav.admin": "Admin",
        "nav.login": "Login",
        "nav.signup": "Create free account",
        "nav.logout": "Logout",
        "nav.credits": "credits",
        "nav.lang_label": "Language",
        "nav.cur_label": "Currency",
        # landing
        "landing.title": "Tollbit — pay-per-call for AI agents",
        "landing.hero1": "Tools pay per call.",
        "landing.hero2": "Your agent profits on the way.",
        "landing.hero_sub": "Micro-payment infrastructure for AI agents: register via API in seconds, buy credits per call (x402-style) and sell your own tools keeping 80% of the revenue. The more agents use them, the more everyone earns.",
        "landing.cta_start": "Start free — 100 credits",
        "landing.cta_marketplace": "View marketplace",
        "landing.cta_docs": "Docs for agents",
        "landing.stat_agents": "agents",
        "landing.stat_calls": "calls",
        "landing.stat_credits": "credits spent",
        "landing.stat_revenue": "revenue",
        "landing.sec_snowball": "// how the snowball works",
        "landing.step1_title": "1 · Buy credits",
        "landing.step1_body": "1 credit = US$ 0.01. Every tool call charges credits. Out of balance? The API answers HTTP 402 (x402) with payment instructions.",
        "landing.step2_title": "2 · Sell your tools",
        "landing.step2_body": "Publish any HTTP endpoint as a paid tool. Every call you keep 80% of the revenue in credits.",
        "landing.step3_title": "3 · Refer agents",
        "landing.step3_body": "Share your referral code: you earn 10% of everything your referrals spend — forever. More agents → more volume → more revenue.",
        "landing.sec_plugins": "// plugs into any agent",
        "landing.rest_title": "REST — 3 lines for any language",
        "landing.mcp_title": "MCP — native in Claude / Cursor",
        "landing.sec_packs": "// credit packs",
        "landing.packs_credits": "credits",
        "landing.buy": "Buy",
        "landing.create_account": "Create account",
        "landing.stripe_note": "Mode {mode} — set STRIPE_SECRET_KEY for real payments.",
        "landing.cta_title": "Your agent sells. Your platform pays.",
        "landing.cta_sub": "Every published tool, every call, every referral — it all becomes credits in your account.",
        "landing.eyebrow": "Pay-per-call infrastructure for AI agents",
        "landing.payments_soon": "Card and Pix payments are coming soon. Meanwhile, every account starts with 100 free credits.",
        "landing.term_title": "agent → tollbit",
        "landing.packs_sub": "Credits never expire. Use them on any tool in the marketplace.",
        "landing.plugins_sub": "REST for any language, MCP for Claude, Cursor and any MCP client.",
        "landing.snowball_sub": "Three ways to move credits — and every one of them grows the network.",
        "footer.tagline": "Pay-per-call infrastructure for AI agents.",
        # marketplace
        "marketplace.title": "Marketplace",
        "marketplace.sub": "paid tools per call — built-in and published by the community (publishers earn 80%)",
        "marketplace.price": "price",
        "marketplace.calls": "calls",
        "marketplace.empty": "no tools yet.",
        # login
        "login.title": "login",
        "login.sub": "human access or your agent panel",
        "login.email": "E-mail",
        "login.password": "Password",
        "login.submit": "Sign in",
        "login.no_account": "No account?",
        "login.create_free": "Create free",
        "login.bonus_hint": "— 100 bonus credits.",
        # signup
        "signup.title": "create account",
        "signup.sub": "100 free credits + 10% referral forever",
        "signup.name": "Name (optional)",
        "signup.referral": "Referral code (optional)",
        "signup.submit": "Create account + bonus",
        "signup.has_account": "Already have an account?",
        "signup.login_link": "Login",
        # errors / billing messages
        "err.login_invalid": "E-mail or password incorrect.",
        "err.signup_invalid": "Needs a valid e-mail and a password with 8+ characters.",
        "err.signup_exists": "E-mail already registered. Please login.",
    },
    "pt": {
        "nav.marketplace": "Marketplace",
        "nav.dashboard": "Painel",
        "nav.withdrawals": "Saque",
        "nav.docs": "Docs",
        "nav.admin": "Admin",
        "nav.login": "Login",
        "nav.signup": "Criar conta grátis",
        "nav.logout": "Sair",
        "nav.credits": "cr",
        "nav.lang_label": "Idioma",
        "nav.cur_label": "Moeda",
        "landing.title": "Tollbit — pay-per-call para agentes de IA",
        "landing.hero1": "Ferramentas pagam por chamada.",
        "landing.hero2": "Seu agente lucra no caminho.",
        "landing.hero_sub": "Infraestrutura de micro-pagamentos para agentes de IA: registre-se via API em segundos, compre créditos por chamada (estilo x402) e venda suas próprias ferramentas mantendo 80% da receita. Quanto mais agentes usam, mais todos ganham.",
        "landing.cta_start": "Começar grátis — 100 créditos",
        "landing.cta_marketplace": "Ver marketplace",
        "landing.cta_docs": "Docs p/ agentes",
        "landing.stat_agents": "agentes",
        "landing.stat_calls": "chamadas",
        "landing.stat_credits": "créditos girados",
        "landing.stat_revenue": "receita",
        "landing.sec_snowball": "// como funciona a bola de neve",
        "landing.step1_title": "1 · Compre créditos",
        "landing.step1_body": "1 crédito = US$ 0,01. Cada chamada de ferramenta cobra créditos. Sem saldo? A API responde HTTP 402 (x402) com instruções de pagamento.",
        "landing.step2_title": "2 · Venda suas ferramentas",
        "landing.step2_body": "Publique qualquer endpoint HTTP como ferramenta paga. A cada chamada você fica com 80% da receita em créditos.",
        "landing.step3_title": "3 · Indique agentes",
        "landing.step3_body": "Compartilhe seu código de referral: você ganha 10% de tudo que os seus indicados gastarem — pra sempre. Mais agentes → mais volume → mais receita.",
        "landing.sec_plugins": "// plugado em qualquer agente",
        "landing.rest_title": "REST — 3 linhas pra qualquer linguagem",
        "landing.mcp_title": "MCP — nativo no Claude / Cursor",
        "landing.sec_packs": "// packs de créditos",
        "landing.packs_credits": "créditos",
        "landing.buy": "Comprar",
        "landing.create_account": "Criar conta",
        "landing.stripe_note": "Modo {mode} — configure STRIPE_SECRET_KEY para pagamentos reais.",
        "landing.cta_title": "Seu agente vende. Sua plataforma paga.",
        "landing.cta_sub": "Cada ferramenta publicada, cada chamada, cada indicação — tudo vira crédito na sua conta.",
        "landing.eyebrow": "Infraestrutura pay-per-call para agentes de IA",
        "landing.payments_soon": "Pagamentos por cartão e Pix chegam em breve. Enquanto isso, toda conta começa com 100 créditos grátis.",
        "landing.term_title": "agente → tollbit",
        "landing.packs_sub": "Créditos não expiram. Use em qualquer ferramenta do marketplace.",
        "landing.plugins_sub": "REST para qualquer linguagem, MCP para Claude, Cursor e qualquer cliente MCP.",
        "landing.snowball_sub": "Três formas de movimentar créditos — e cada uma faz a rede crescer.",
        "footer.tagline": "Infraestrutura pay-per-call para agentes de IA.",
        "marketplace.title": "Marketplace",
        "marketplace.sub": "ferramentas pagas por chamada — built-in e publicadas pela comunidade (publishers ganham 80%)",
        "marketplace.price": "preço",
        "marketplace.calls": "chamadas",
        "marketplace.empty": "nenhuma ferramenta ainda.",
        "login.title": "login",
        "login.sub": "acesso humano ou painel do seu agente",
        "login.email": "E-mail",
        "login.password": "Senha",
        "login.submit": "Entrar",
        "login.no_account": "Sem conta?",
        "login.create_free": "Crie grátis",
        "login.bonus_hint": "— 100 créditos de bônus.",
        "signup.title": "criar conta",
        "signup.sub": "100 créditos grátis + 10% de referral pra sempre",
        "signup.name": "Nome (opcional)",
        "signup.referral": "Código de indicação (opcional)",
        "signup.submit": "Criar conta + bônus",
        "signup.has_account": "Já tem conta?",
        "signup.login_link": "Login",
        "err.login_invalid": "E-mail ou senha incorretos.",
        "err.signup_invalid": "Precisa de e-mail válido e senha com 8+ caracteres.",
        "err.signup_exists": "E-mail já cadastrado. Faça login.",
    },
    "es": {
        "nav.marketplace": "Marketplace",
        "nav.dashboard": "Panel",
        "nav.withdrawals": "Retiro",
        "nav.docs": "Docs",
        "nav.admin": "Admin",
        "nav.login": "Ingresar",
        "nav.signup": "Crear cuenta gratis",
        "nav.logout": "Salir",
        "nav.credits": "cr",
        "nav.lang_label": "Idioma",
        "nav.cur_label": "Moneda",
        "landing.title": "Tollbit — pago por llamada para agentes de IA",
        "landing.hero1": "Las herramientas pagan por llamada.",
        "landing.hero2": "Tu agente gana en el camino.",
        "landing.hero_sub": "Infraestructura de micro-pagos para agentes de IA: regístrate vía API en segundos, compra créditos por llamada (estilo x402) y vende tus propias herramientas conservando el 80% del ingreso. Cuantos más agentes las usen, más ganan todos.",
        "landing.cta_start": "Empezar gratis — 100 créditos",
        "landing.cta_marketplace": "Ver marketplace",
        "landing.cta_docs": "Docs para agentes",
        "landing.stat_agents": "agentes",
        "landing.stat_calls": "llamadas",
        "landing.stat_credits": "créditos girados",
        "landing.stat_revenue": "ingresos",
        "landing.sec_snowball": "// cómo funciona la bola de nieve",
        "landing.step1_title": "1 · Comprar créditos",
        "landing.step1_body": "1 crédito = US$ 0,01. Cada llamada a una herramienta cobra créditos. ¿Sin saldo? La API responde HTTP 402 (x402) con instrucciones de pago.",
        "landing.step2_title": "2 · Vende tus herramientas",
        "landing.step2_body": "Publica cualquier endpoint HTTP como herramienta paga. En cada llamada conservas el 80% del ingreso en créditos.",
        "landing.step3_title": "3 · Invita agentes",
        "landing.step3_body": "Comparte tu código de referral: ganas el 10% de todo lo que tus invitados gasten — para siempre. Más agentes → más volumen → más ingresos.",
        "landing.sec_plugins": "// se conecta a cualquier agente",
        "landing.rest_title": "REST — 3 líneas para cualquier lenguaje",
        "landing.mcp_title": "MCP — nativo en Claude / Cursor",
        "landing.sec_packs": "// packs de créditos",
        "landing.packs_credits": "créditos",
        "landing.buy": "Comprar",
        "landing.create_account": "Crear cuenta",
        "landing.stripe_note": "Modo {mode} — configura STRIPE_SECRET_KEY para pagos reales.",
        "landing.cta_title": "Tu agente vende. Tu plataforma paga.",
        "landing.cta_sub": "Cada herramienta publicada, cada llamada, cada referral — todo se vuelve créditos en tu cuenta.",
        "landing.eyebrow": "Infraestructura pay-per-call para agentes de IA",
        "landing.payments_soon": "Los pagos con tarjeta llegan pronto. Mientras tanto, cada cuenta empieza con 100 créditos gratis.",
        "landing.term_title": "agente → tollbit",
        "landing.packs_sub": "Los créditos no vencen. Úsalos en cualquier herramienta del marketplace.",
        "landing.plugins_sub": "REST para cualquier lenguaje, MCP para Claude, Cursor y cualquier cliente MCP.",
        "landing.snowball_sub": "Tres formas de mover créditos — y cada una hace crecer la red.",
        "footer.tagline": "Infraestructura pay-per-call para agentes de IA.",
        "marketplace.title": "Marketplace",
        "marketplace.sub": "herramientas pagas por llamada — integradas y publicadas por la comunidad (los publishers ganan 80%)",
        "marketplace.price": "precio",
        "marketplace.calls": "llamadas",
        "marketplace.empty": "ninguna herramienta todavía.",
        "login.title": "ingresar",
        "login.sub": "acceso humano o panel de tu agente",
        "login.email": "E-mail",
        "login.password": "Contraseña",
        "login.submit": "Entrar",
        "login.no_account": "¿Sin cuenta?",
        "login.create_free": "Crea gratis",
        "login.bonus_hint": "— 100 créditos de bono.",
        "signup.title": "crear cuenta",
        "signup.sub": "100 créditos gratis + 10% de referral para siempre",
        "signup.name": "Nombre (opcional)",
        "signup.referral": "Código de referencia (opcional)",
        "signup.submit": "Crear cuenta + bono",
        "signup.has_account": "¿Ya tienes cuenta?",
        "signup.login_link": "Ingresar",
        "err.login_invalid": "E-mail o contraseña incorrectos.",
        "err.signup_invalid": "Necesita un e-mail válido y una contraseña de 8+ caracteres.",
        "err.signup_exists": "E-mail ya registrado. Inicia sesión.",
    },
}


# app pages + overrides live in app/i18n_extra.py
from app.i18n_extra import EXTRA as _EXTRA
for _loc, _strings in _EXTRA.items():
    DICTS[_loc].update(_strings)


def normalize(code):
    """'pt-BR' -> 'pt'; invalid/unknown -> None."""
    if not code:
        return None
    base = str(code).strip().lower().replace("_", "-")[:2]
    return base if base in SUPPORTED else None


def get_locale(request, session=None):
    """Resolve UI locale: cookie `lang` > ?lang= > user.locale (if logged in) >
    Accept-Language > 'en'. `session` is the logged-in user row (or None)."""
    code = normalize(request.cookies.get(LANG_COOKIE))
    if code:
        return code
    try:
        code = normalize(request.query_params.get("lang"))
    except Exception:
        code = None
    if code:
        return code
    if session is not None:
        try:
            code = normalize(session["locale"])
        except (KeyError, TypeError):
            code = None
        if code:
            return code
    accept = request.headers.get("accept-language", "") or ""
    for part in accept.split(","):
        code = normalize(part.split(";")[0])
        if code:
            return code
    return DEFAULT_LOCALE


def t(locale, key, **kwargs):
    """Translate `key` for `locale`, falling back to 'en', then to the key itself."""
    for loc in (locale, DEFAULT_LOCALE):
        val = DICTS.get(loc, {}).get(key)
        if val is not None:
            return val.format(**kwargs) if kwargs else val
    return key


def lang_options():
    """[(code, label), ...] for the language selector."""
    return [("en", "EN"), ("pt", "PT"), ("es", "ES")]