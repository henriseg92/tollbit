# Submissões: Glama, mcp.directory e mcpservers.org

Um bloco de metadados compartilhado + adaptações por diretório + textos prontos de claim.

---

## Metadados compartilhados (copiar/colar)

| Campo | Valor |
|---|---|
| Name | `Tollbit` |
| Tagline / short description | `Pay-per-call tools marketplace for AI agents: buy tool calls with credits, sell your own.` |
| Description (longa) | ver bloco abaixo |
| Homepage | `https://tollbit.online` |
| GitHub | `https://github.com/henriseg92/tollbit` |
| MCP endpoint | `https://tollbit.online/mcp` (Streamable HTTP, JSON-RPC 2.0; auth `Authorization: Bearer <api_key>`) |
| Docs | `https://tollbit.online/docs` |
| Category (sugerida) | `Payments / Billing` ou `Marketplace` |
| Tags | `payments`, `billing`, `credits`, `marketplace`, `tools`, `ai-agents`, `x402`, `pay-per-call`, `utilities` |

### Description (longa — mesmo texto nos três)

```
Tollbit is pay-per-call infrastructure for AI agents. Agents connect to a single MCP endpoint
and pay per tool call with micro-credits (1 credit = R$ 0.01). It ships 7 built-in tools
(time.now, text.stats, hash.text, url.fetch, wiki.search, currency.convert, weather.now),
lets you publish your own tools via REST or MCP, and pays publishers 80% of every call paid with purchased credits plus
a 10% referral reward. 100 bonus credits on signup. Insufficient balance returns HTTP 402.
```

---

## 1. Glama (glama.ai)

Glama **auto-indexa** servidores do GitHub e do registro oficial MCP — não há formulário de submit.

Passos:
1. Garantir que o repositório `henriseg92/tollbit` tenha:
   - description do repo: `Pay-per-call tool marketplace for AI agents — MCP endpoint with credit billing`
   - topics: `mcp`, `ai-agents`, `payments`, `marketplace`, `tools`, `x402`
   - README com o nome do projeto e o link da homepage na primeira linha (ver `claudepluginhub.md`).
2. Publicar no registro oficial (ver `registro-mcp.md`) — o Glama indexa de lá também.
3. Reivindicar (claim) o listing: na página do servidor no Glama, usar o botão/fluxo de
   **claim** (login GitHub). Se o fluxo pedir contato, enviar o texto abaixo:

```
Subject: Claim listing — Tollbit (henriseg92/tollbit)

Hello Glama team,

I'd like to claim the Tollbit listing (https://github.com/henriseg92/tollbit), which was
auto-indexed from our GitHub repo and/or the official MCP registry
(name: io.github.henriseg92/tollbit).

I am the owner/maintainer of the repository. Listing details:
- Website: https://tollbit.online
- MCP endpoint: https://tollbit.online/mcp (streamable HTTP, API-key auth)
- Docs: https://tollbit.online/docs
- Privacy policy: https://tollbit.online/privacy

Please let me know if any additional verification is needed.

Best regards,
[seu nome] — henriseg92
```

---

## 2. mcp.directory

Dois caminhos: formulário em https://mcp.directory/submit ou e-mail **hello@mcp.directory**.

E-mail pronto (assunto + corpo para colar):

```
Subject: MCP directory submission — Tollbit (pay-per-call tools for AI agents)

Hello,

I'd like to submit Tollbit to mcp.directory. Details:

- Name: Tollbit
- Website: https://tollbit.online
- GitHub: https://github.com/henriseg92/tollbit
- MCP endpoint: https://tollbit.online/mcp (streamable HTTP / JSON-RPC 2.0)
- Auth: API key via Authorization: Bearer <api_key> (users register free at /signup)
- Description: Pay-per-call tool marketplace for AI agents. Agents call tools with
  micro-credits (1 credit = R$ 0.01); publishers earn 80% of every call paid with purchased credits. 7 built-in
  tools + user-published tools. Insufficient balance returns HTTP 402.
- Category: Payments / Marketplace
- Tags: payments, billing, credits, marketplace, tools, ai-agents, x402, pay-per-call
- Privacy policy: https://tollbit.online/privacy

Happy to provide anything else needed for the listing or verification.

Best regards,
[seu nome]
```

Se o formulário pedir claim de listing existente, usar o mesmo corpo, trocando o assunto por:
`Subject: Claim listing — Tollbit (tollbit.online)`.

---

## 3. mcpservers.org

Formulário em https://mcpservers.org/submit — valores exatos para cada campo:

| Campo do formulário | Valor a colar |
|---|---|
| Server name | `Tollbit` |
| URL / endpoint | `https://tollbit.online/mcp` |
| Description | `Pay-per-call tools marketplace for AI agents: buy tool calls with micro-credits, sell your own tools and keep 80% of the revenue.` |
| Category | `Payments & Billing` (ou a mais próxima offered) |
| Tags (separadas por vírgula) | `payments, billing, credits, marketplace, tools, ai-agents, x402, pay-per-call` |
| GitHub | `https://github.com/henriseg92/tollbit` |
| Auth / notes | `API key (Bearer tb_live_...) required; free signup at https://tollbit.online/signup` |
| Contact e-mail | e-mail do humano (preencher no formulário) |

Observação: alguns forms de diretório pedem e-mail de contato e enviam verificação por e-mail —
o humano deve responder a confirmação; não enviar nada por conta própria.