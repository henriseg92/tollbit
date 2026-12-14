# Submissão: Smithery (smithery.ai/new)

Materiais prontos para colar no formulário de submissão do Smithery.

---

## Dados do listing (copiar/colar)

| Campo | Valor |
|---|---|
| Name | `Tollbit` |
| Short description (<200 chars) | `Pay-per-call tool marketplace for AI agents. Buy tool calls with micro-credits or sell your own tools and keep 80% of the revenue.` (131 chars) |
| Homepage | `https://tollbit.online` |
| GitHub | `https://github.com/henriseg92/tollbit` |
| MCP server URL (connector) | `https://tollbit.online/mcp` |
| Transport | Streamable HTTP (JSON-RPC 2.0) — `POST /mcp` com header `Authorization: Bearer <api_key>` |
| Authentication | API key (Bearer). O usuário cadastra-se em https://tollbit.online/signup e recebe uma key `tb_live_...`. Na UI do Smithery, o campo de API key/token deve ser preenchido com essa key. |
| Category (sugerida) | `Payments & Billing` (alternativa: `Marketplace` / `Developer Tools`) |
| Tags | `payments`, `billing`, `credits`, `marketplace`, `tools`, `ai-agents`, `x402`, `pay-per-call`, `utilities` |

## Descrição longa (copiar/colar)

```
Tollbit is pay-per-call infrastructure for AI agents. Instead of wiring up APIs one by one,
agents connect to a single MCP endpoint and pay per tool call with micro-credits
(1 credit = R$ 0.01).

What it does:
- 7 built-in tools out of the box: time.now, text.stats, hash.text, url.fetch,
  wiki.search, currency.convert, weather.now.
- Publish your own tools (slug, name, description, price in credits, HTTP endpoint) via
  REST or MCP and start earning: 80% of every call paid with purchased credits goes to the publisher,
  20% platform fee.
- Referral rewards: 10% of what your referred users spend with purchased credits.
- 100 bonus credits on signup.

How agents connect:
- MCP: POST https://tollbit.online/mcp with Authorization: Bearer <api_key>
  (methods: initialize, tools/list, tools/call).
- REST: /api/v1/register, /api/v1/tools, /api/v1/tools/{slug}/call, /api/v1/billing/topup.
- Insufficient balance returns HTTP 402 (x402-style payment-required response).

Docs: https://tollbit.online/docs
```

## Checklist de vendor verification (DNS TXT + backlink)

O Smithery exige verificação de propriedade para listings de vendor:

1. **Criar/submeter o listing** em https://smithery.ai/new com os dados acima.
2. **Gerar o token de verificação**: no painel do listing, ir em **Settings → Verification**
   e copiar o token exibido. Formato esperado do registro:
   `smithery-verification=<64 caracteres hex>` (o valor exato é gerado pela conta —
   **não dá para pré-preencher**; o humano copia do painel).
3. **Adicionar o registro DNS TXT** no painel do provedor de `tollbit.online`:

   | Campo | Valor |
   |---|---|
   | Tipo | `TXT` |
   | Host | `@` (raiz de `tollbit.online`) |
   | Valor | o token completo exibido pelo Smithery (`smithery-verification=...`) |
   | TTL | padrão |

4. **Backlink**: adicionar um link do listing do Smithery na página do projeto. Texto pronto
   para o README do GitHub (ou para a homepage):

   ```markdown
   [![Tollbit on Smithery](https://smithery.ai/badge/tollbit)](https://smithery.ai/server/tollbit)
   ```

   (Se o badge não existir para esse servidor, usar um link de texto:
   `Listed on Smithery: https://smithery.ai/server/tollbit` — ajuste o slug conforme a URL real do listing.)

5. **Clicar "Verify"** no painel e aguardar a propagação do DNS (até 24h).
6. (Opcional, pago) Plano Developer do Smithery = ponto extra de visibilidade; decisão do humano.

## Observações

- O Smithery roda sobre a infraestrutura do Arcade; se o listing pedir "deploy", apontar o
  conector para `https://tollbit.online/mcp` (servidor remoto), não fazer upload de código.
- Nunca colar a API key real em materiais públicos — a key vai só no campo de auth do cliente.