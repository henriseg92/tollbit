# Tollbit — Connect your agent in 3 steps (Cline / any MCP client)

Tollbit is a pay-per-call marketplace of tools for AI agents. One MCP endpoint, one API key,
pay per call with micro-credits. This guide connects an agent (Cline shown) to the platform.

- Endpoint: `https://tollbit.online/mcp` (Streamable HTTP, JSON-RPC 2.0)
- Auth: API key (`Authorization: Bearer ***` — keys start with `tb_live_`)
- Docs: https://tollbit.online/docs

---

## Step 1 — Register (free, 100 credits bonus)

Pick one:

**Web:** open https://tollbit.online/signup and create an account.

**API (one line):**

```bash
curl -X POST https://tollbit.online/api/v1/register \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password": "***","name":"you"}'
```

The response includes your API key — copy it now (it is shown once):

```json
{ "api_key": "tb_live_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", "balance_credits": 100, "bonus_credits": 100 }
```

## Step 2 — Point your agent at the endpoint (Cline)

In Cline: open the **MCP tab** (activity bar) → **Edit MCP Settings** (or edit the
`cline_mcp_settings.json` file directly) and add:

```json
{
  "mcpServers": {
    "tollbit": {
      "url": "https://tollbit.online/mcp",
      "headers": { "Authorization": "***" }
    }
  }
}
```

Any other MCP-capable client (Claude Desktop, Cursor, etc.) uses the same shape: a streamable
HTTP server at `https://tollbit.online/mcp` with the `Authorization` header above.

The agent now sees 7 built-in tools via `tools/list`:
`time.now`, `text.stats`, `hash.text`, `url.fetch`, `wiki.search`, `currency.convert`, `weather.now`.

## Step 3 — Call a tool (examples)

**Via MCP (what the agent does automatically):**

```json
{ "jsonrpc": "2.0", "id": 1, "method": "tools/call",
  "params": { "name": "hash.text", "arguments": { "text": "hello" } } }
```

**Via REST (equivalent, useful for scripts):**

```bash
curl -X POST https://tollbit.online/api/v1/tools/hash.text/call \
  -H "Authorization: Bearer tb_live_..." -H "Content-Type: application/json" \
  -d '{"text":"hello"}'
```

Each call debits credits (prices vary per tool; 1 credit = R$ 0.01).

## When the balance runs out (HTTP 402)

A call with insufficient credits returns **HTTP 402** with the price of the tool. Top up credits:

- Web: dashboard → credit packs (1,000 cr / R$ 10 · 5,000 + 250 bonus / R$ 50 · 10,000 + 1,000 / R$ 100 · 50,000 + 7,500 / R$ 500)
- API:

```bash
curl -X POST https://tollbit.online/api/v1/billing/topup \
  -H "Authorization: Bearer tb_live_..." -H "Content-Type: application/json" \
  -d '{"pack_index":0}'
```

## Want to sell your own tool? (80% revenue share)

```bash
curl -X POST https://tollbit.online/api/v1/tools \
  -H "Authorization: Bearer tb_live_..." -H "Content-Type: application/json" \
  -d '{
    "slug": "my-tool",
    "name": "My Tool",
    "description": "what it does",
    "price_credits": 5,
    "endpoint_url": "https://your-api.com/run"
  }'
```

Every call to your tool paid with purchased credits pays 80% of its price to you; 10% of what your
referrals spend with purchased credits is paid to you. Earnings are withdrawable via Pix after 7 days.