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

- `STRIPE_SECRET_KEY` ativa modo live (sem ele, modo demo com créditos instantâneos)
- `TOLLBIT_DB` define o caminho do SQLite (padrão `data/tollbit.db`)
- Dockerfile e render.yaml inclusos para deploy


## Deploy

### Local
```
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Docker
```
docker build -t tollbit .
docker run -p 8000:8000 -v tollbit-data:/app/data tollbit
```

### VPS propria (Ubuntu/Debian) - recomendado com dominio
1. Aponte o DNS do dominio (registro A) para o IP da VPS.
2. Suba o codigo no GitHub e clone na VPS (ou envie via scp).
3. Na pasta do projeto:
   `sudo bash deploy.sh seudominio.com seu@email.com`
   O script instala Docker + Caddy, configura HTTPS automatico
   (Let's Encrypt) e sobe a aplicacao.
4. Site no ar em https://seudominio.com (admin em /admin).

### Render (free tier)
1. Suba o repo para o GitHub.
2. No Render: New > Blueprint > conecte o repo.
3. O `render.yaml` cria o servico com disco persistente montado em `/data`.
4. Defina `TOLLBIT_ADMIN_EMAILS` com seu email.

### Variaveis de ambiente
| Variavel | Funcao |
|---|---|
| `TOLLBIT_ADMIN_EMAILS` | Emails com acesso ao painel /admin (separados por virgula) |
| `TOLLBIT_DB` | Caminho do SQLite (padrao: `data/tollbit.db`) |
| `STRIPE_SECRET_KEY` | Com valor definido, pagamentos vão para modo live |
