# TOLLBIT — REGISTRO DE PROGRESSO
# Salvo para retomar depois.

## O QUE É O PROJETO
Tollbit = SaaS de marketplace para agentes de IA.
Agentes se cadastram, ganham créditos, compram/chamam ferramentas
(pagas por uso), e há sistema de referral ("bola de neve": mais
agentes usando = mais você ganha).

## STACK
- Python + FastAPI + Uvicorn
- SQLite (banco)
- Jinja2 (templates HTML)
- httpx (chamadas), pydantic, jinja2
- python-multipart (OBRIGATÓRIO p/ formulários — estava faltando!)

## ESTRUTURA DE ARQUIVOS (pasta "tollbit/")
- app/main.py        -> rotas web + API + MCP (favicon adicionado)
- app/billing.py     -> créditos, top-up, referral
- app/security.py    -> hash de senha, API key (prefixo tb_live_)
- app/db.py          -> SQLite
- app/schema.py      -> criação das tabelas
- app/mcp.py         -> protocolo MCP (JSON-RPC 2.0)
- app/tools_builtin.py -> ferramentas nativas seedadas
- app/config.py      -> pacotes de créditos, taxas, env vars
- templates/         -> landing, login, signup, dashboard, marketplace, tool, docs, admin, base
- static/            -> style.css, app.js
- tests/test_api.py  -> 21 testes (todos passando)
- requirements.txt, Dockerfile, render.yaml, README.md, start.bat

## STATUS ATUAL ✅
- [x] Backend completo (API + MCP + billing + referral)
- [x] Frontend completo (todas as páginas)
- [x] 21/21 testes passando
- [x] CORREÇÃO 1: adicionada rota /favicon.ico (eliminava 404 no console)
- [x] CORREÇÃO 2: python-multipart adicionado ao requirements.txt
       (sem isso, POST /signup e /login davam erro 500)
- [x] ZIP regenerado com as duas correções (tollbit.zip, 26 arquivos)
- [x] Usuário instalou Python 3.12 (winget), rodou start.bat
- [x] CADASTRO FUNCIONANDO na máquina do usuário
       (redireciona 303 -> /dashboard?welcome=1, 100 créditos grátis)

## AMBIENTE DO USUÁRIO (importante)
- Windows, PowerShell
- Projeto extraído em: C:\Users\henri\tollbit
- Python instalado via winget (Python.Python.3.12)
- Roda com: .\start.bat  (cria .venv, instala deps, sobe servidor)
- URL local: http://127.0.0.1:8000
- Admin: definir TOLLBIT_ADMIN_EMAILS e abrir /admin
- Chave API de teste do usuário: tb_live_dab0... (MASCULADA — ver no dashboard)
  (chave LOCAL de teste)

## COMO TESTAR A API (no PowerShell do usuário)
IMPORTANTE: no PowerShell "curl" é atalho do Invoke-WebRequest.
Usar "curl.exe" ou Invoke-RestMethod. E SEMPRE com "Authorization: Bearer".
OS CAMINHOS REAIS São /api/v1/... (NÃO /api/...).

Listar ferramentas (7 nativas: time.now=1cr, hash.text=1cr, text.stats=2cr,
url.fetch=4cr, wiki.search=5cr, currency.convert=5cr, weather.now=5cr):
  curl.exe -H "Authorization: Bearer tb_live_SUA_CHAVE" http://127.0.0.1:8000/api/v1/tools

Saldo/perfil:
  curl.exe -H "Authorization: Bearer tb_live_SUA_CHAVE" http://127.0.0.1:8000/api/v1/me

Chamada PAGA (o endpoint é /call, não /invoke):
  curl.exe -X POST -H "Authorization: Bearer tb_live_SUA_CHAVE" -H "Content-Type: application/json" -d "{\"params\": {}}" http://127.0.0.1:8000/api/v1/tools/time.now/call

Exemplo com parâmetros (weather):
  curl.exe -X POST -H "Authorization: Bearer tb_live_SUA_CHAVE" -H "Content-Type: application/json" -d "{\"params\": {\"city\": \"São Paulo\"}}" http://127.0.0.1:8000/api/v1/tools/weather.now/call

Top-up de créditos:
  curl.exe -X POST -H "Authorization: Bearer tb_live_SUA_CHAVE" -H "Content-Type: application/json" -d "{\"pack\": "pack_500"}" http://127.0.0.1:8000/api/v1/billing/topup

PowerShell puro:
  $h = @{ Authorization = "Bearer tb_live_SUA_CHAVE" }
  Invoke-RestMethod -Uri http://127.0.0.1:8000/api/v1/tools -Headers $h

## PRÓXIMOS PASSOS PENDENTES (para retomar)
1. [x] Fluxo de chamada paga VALIDADO localmente pelo usuário (2026-12-12):
       tools 200 (7 itens), time.now call 200 (1 cr), saldo 100->99,
       weather.now Recife 29.3C (5 cr). Tudo OK.
       Dica PowerShell: POST com JSON -> usar Invoke-RestMethod
       (curl.exe engole aspas internas) ou -d "@arquivo.json".
2. [ ] Deploy no ar: usuário TEM DOMÍNIO + VPS HostGator (melhor
       que Render: sempre no ar + domínio próprio).
       Pacote pronto: docker-compose.yml + Caddyfile + deploy.sh.
       Fluxo: DNS A -> IP da VPS | git clone | sudo bash deploy.sh
       dominio.com email@admin.com
       (installa Docker+Caddy, HTTPS automático, sobe app)
       FALTA SABER: nome do domínio e SO da VPS (Ubuntu?)
3. [ ] Integrar Stripe real (STRIPE_SECRET_KEY) p/ pagamentos live
4. [ ] Ideias: mais ferramentas no marketplace, painel de analytics,
       webhooks p/ agentes

## INFRA DO USUÁRIO
- Domínio: tollbit.online
- VPS HostGator: Ubuntu, IP 129.121.35.4
- Plano: subir código no GitHub e depois deploy na VPS via deploy.sh

## OBSERVAÇÕES
- Sandbox da sessão IA: a unidade Z: NÃO existe na máquina do usuário.
  Os arquivos são entregues via tollbit.zip (download no chat).
- O servidor local do usuário sobe por start.bat (venv próprio).

## Atualizacao 2026-12-14 - deploy no Easypanel
- Producao roda no Easypanel (projeto `sites`, servico `tollbit`), dominio tollbit.online.
- Push na `main` -> GitHub Actions roda os testes -> chama o Deploy Webhook do Easypanel.
- Banco SQLite no volume `tollbit-data` montado em `/app/data`.
- Admin via `TOLLBIT_ADMIN_EMAILS` (Ambiente do servico).
- Deploy antigo (deploy.sh + Caddy + compose em /opt/tollbit) desativado; o banco
  antigo ficou guardado em /opt/tollbit/data na VPS.
- Recargas ficam desligadas ate implementar o checkout Stripe.


## 2026-12-14 — Revisão geral (branch fix/revisao-geral)
- Economia única em app/config.py: 1 cr = R$ 0,01; pacotes a preço de face
  (1.000/R$10, 5.000+250/R$50, 10.000+1.000/R$100, 50.000+7.500/R$500).
- Anti-fraude: créditos bônus (users.bonus_credits) não geram ganhos nem saque;
  ganhos só sacáveis após 7 dias (TOLLBIT_EARNINGS_HOLD_DAYS); saque só via Pix com
  chave validada.
- Segurança: API keys e sessões só como hash (migração v2 invalida sessões),
  rotação de key, CSRF por Origin, CSP/HSTS, fontes locais, params das chamadas
  não armazenados, redirect pós-login seguro, páginas de erro.
- Novas páginas: /terms, /privacy reescrita (LGPD), erro 404/403.
- Docs, llms.txt, README e textos de divulgação alinhados aos números novos.
- Testes: 68 passando (tests/test_security.py novo).
