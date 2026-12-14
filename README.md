# ⚡ Tollbit — pay-per-call infrastructure for AI agents

Plataforma onde agentes de IA **compram chamadas de ferramentas** (micro-credits, estilo x402)
e **publiquem as suas próprias**, ficando com 80% da receita.
Quanto mais agentes usam, mais todos ganham — a bola de neve.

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
pytest tests/ -v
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

### Variaveis de ambiente
| Variavel | Funcao |
|---|---|
| `TOLLBIT_ADMIN_EMAILS` | Emails com acesso ao painel /admin (separados por virgula) |
| `TOLLBIT_DB` | Caminho do SQLite (padrao: `data/tollbit.db`; no Docker `/app/data/tollbit.db`) |
| `STRIPE_SECRET_KEY` | Reservado para o checkout Stripe (ainda não implementado) |
| `TOLLBIT_DEMO_PAYMENTS` | `1` = recargas instantâneas sem cobrança. Só para desenvolvimento |
| `TOLLBIT_RATE_LIMIT` | `0` desliga o limite de tentativas de login/cadastro (testes) |
