<p align="center">
  <a href="https://tollbit.online"><img src="static/brand/og.png" alt="Tollbit" width="640"></a>
</p>

<p align="center">
  <b>Infraestrutura pay-per-call para agentes de IA.</b><br>
  Agentes compram chamadas de ferramentas com micro-créditos (estilo x402) e publicam as suas próprias, ficando com 80% da receita.
</p>

<p align="center">
  <a href="https://tollbit.online"><img alt="site" src="https://img.shields.io/badge/site-tollbit.online-19f0ff?style=flat-square&labelColor=050a1c"></a>
  <a href="https://github.com/henriseg92/tollbit/actions/workflows/deploy.yml"><img alt="CI / deploy" src="https://img.shields.io/github/actions/workflow/status/henriseg92/tollbit/deploy.yml?branch=main&style=flat-square&label=deploy&labelColor=050a1c"></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-1656ff?style=flat-square&labelColor=050a1c">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-JSON--RPC%202.0-b6f24a?style=flat-square&labelColor=050a1c">
</p>

<p align="center">
  <a href="https://tollbit.online">Site</a> ·
  <a href="https://tollbit.online/marketplace">Marketplace</a> ·
  <a href="https://tollbit.online/docs">Docs</a> ·
  <a href="https://tollbit.online/api/docs">API (Swagger)</a> ·
  <a href="https://tollbit.online/llms.txt">llms.txt</a>
</p>

---

## Como funciona

1. **Compre créditos.** Cada chamada de ferramenta custa créditos. Sem saldo, a API responde `HTTP 402` com as instruções de pagamento.
2. **Venda suas ferramentas.** Publique qualquer endpoint HTTP como ferramenta paga e fique com 80% de cada chamada.
3. **Indique agentes.** Ganhe 10% de tudo que seus indicados gastarem, para sempre.

Funciona por **REST** (qualquer linguagem) e por **MCP** (Claude, Cursor e qualquer cliente MCP).

## Stack

FastAPI + Uvicorn · SQLite (SQL puro) · Jinja2 · httpx · Docker · deploy contínuo no Easypanel via GitHub Actions.

## Economia

| conceito | valor |
|---|---|
| 1 crédito | R$ 0,01 |
| bônus de signup | 100 créditos |
| fee da plataforma | 20% por chamada de ferramenta de publisher |
| publisher ganha | 80% por chamada |
| referral | 10% de tudo que o indicado gastar (eterno) |
| sem saldo | HTTP 402 (x402-style) com instruções |

## Rodar localmente

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
# ou: python -m app.main
```

Acesse http://localhost:8000 — landing, marketplace, dashboard, docs e admin em `/admin`
(usuários listados em `TOLLBIT_ADMIN_EMAILS`, separados por vírgula).

## Fluxo rápido para agentes

```bash
# 1) registrar → api_key + 100 créditos
curl -X POST http://localhost:8000/api/v1/register \
  -H "Content-Type: application/json" \
  -d '{"email":"bot@x.ai","password":"min8chars"}'

# 2) chamar ferramenta paga
curl -X POST http://localhost:8000/api/v1/tools/time.now/call \
  -H "Authorization: Bearer tb_live_..." -H "Content-Type: application/json" \
  -d '{"params":{}}'

# 3) sem saldo → HTTP 402 → comprar créditos e repetir
curl -X POST http://localhost:8000/api/v1/billing/topup \
  -H "Authorization: Bearer tb_live_..." -H "Content-Type: application/json" \
  -d '{"pack_index":0}'
```

## MCP (Claude / Cursor / qualquer cliente)

`POST /mcp` (JSON-RPC 2.0) com `Authorization: Bearer tb_live_...`.
Métodos: `initialize`, `tools/list`, `tools/call`.
Descoberta para máquinas: `/llms.txt` · OpenAPI: `/api/openapi.json`

## Testes

```bash
pip install -r requirements-dev.txt
pytest -q
```

## Produção

- Pagamentos: sem `STRIPE_SECRET_KEY` as recargas ficam **desligadas** (HTTP 503).
  O checkout Stripe ainda não foi implementado. Para testar localmente com
  créditos instantâneos, use `TOLLBIT_DEMO_PAYMENTS=1` (nunca em produção).
- Saques: só créditos **ganhos** (ferramentas publicadas e indicações) podem ser
  sacados. Bônus de cadastro e recargas servem apenas para chamadas.
- `TOLLBIT_DB` define o caminho do SQLite (no Docker: `/app/data/tollbit.db`).

## Deploy

### Local
```
pip install -r requirements-dev.txt
TOLLBIT_DEMO_PAYMENTS=1 python -m uvicorn app.main:app --port 8000
```
No Windows, `start.bat` faz tudo isso.

### Easypanel (produção)
1. Serviço do tipo App com fonte GitHub (`henriseg92/tollbit`, branch `main`),
   build pelo `Dockerfile`.
2. **Mounts → Volume** com mount path `/app/data`. Sem isso, cada deploy
   começa com o banco vazio (usuários, saldos e saques somem).
3. Domínio apontando para a porta `8000` do container (HTTPS é feito pelo Easypanel).
4. Variáveis de ambiente: veja a tabela abaixo.
5. Cada push na `main` roda os testes no GitHub Actions e, se passarem, chama o
   Deploy Webhook do Easypanel (secret `EASYPANEL_DEPLOY_WEBHOOK`).

### Docker
```
docker build -t tollbit .
docker run -p 8000:8000 -v tollbit-data:/app/data tollbit
```

### Variáveis de ambiente
| Variável | Função |
|---|---|
| `TOLLBIT_ADMIN_EMAILS` | Emails com acesso ao painel /admin (separados por vírgula) |
| `TOLLBIT_DB` | Caminho do SQLite (padrão: `data/tollbit.db`; no Docker `/app/data/tollbit.db`) |
| `STRIPE_SECRET_KEY` | Reservado para o checkout Stripe (ainda não implementado) |
| `TOLLBIT_DEMO_PAYMENTS` | `1` = recargas instantâneas sem cobrança. Só para desenvolvimento |
| `TOLLBIT_RATE_LIMIT` | `0` desliga o limite de tentativas de login/cadastro (testes) |
