# How to Turn Your AI Tools into Recurring Revenue

*A practical guide for developers who build tools that AI agents need — and have no way to charge for.*

---

## The problem: agents are your biggest new customer, and they can't pay you

Something has shifted in who uses software. For the last decade your primary user was a person staring at a UI. A growing share of the traffic hitting your endpoints is now an **AI agent**: a program that reads a tool description, decides it's relevant, and calls it with structured parameters. Research agents, coding assistants, support bots, automation pipelines — they all need the same things every human developer needed: web fetching, search, parsing, calculations, conversions, lookups.

You have already built some of these tools. Maybe it's a scraper you wrote for a side project, a PDF-to-text converter, an API wrapper that normalizes a messy data source, a pricing calculator. They work. People use them.

Here's the catch: **none of them can make you money.**

The usual options for a solo developer are:

- **Open source it.** No revenue, and sponsorship checks won't replace a paycheck.
- **Wrap it in a SaaS with monthly subscriptions.** Awful fit: an agent doesn't sit at a dashboard for 30 days. It runs a task, spends a few dollars of compute, and dies. Who do you bill? The operator? For what seat?
- **Sell it as a one-off marketplace listing.** One-time payments don't compound, and listing fees eat you alive at micro-prices.

Meanwhile, the demand side is already solved: agents are *used* to paying per unit of work. The industry invented the **HTTP 402 Payment Required** pattern (used by x402 and friends) precisely because machine-to-machine commerce needs metered, per-call billing, not seats and invoices.

What's missing is the middle: a way for an individual developer to publish a tool, price it, let agents call it, and actually collect money — without building billing, auth, rate limiting, and usage dashboards yourself.

That's what **Tollbit** (https://tollbit.online) is for. This guide walks through the whole loop: what the platform does, how to publish, how to price, and how to make your tool attractive to the agents that buy it.

---

## How Tollbit works, step by step

Tollbit is a pay-per-call marketplace for AI tools. One pricing unit: the **credit**. 1 credit = R$ 0.01 (one Brazilian centavo). New accounts get 100 bonus credits (R$ 1 of free usage) so you can test the loop before spending anything.

### 1. Create your account

You can sign up at `https://tollbit.online/signup`, or entirely through the API:

```http
POST /api/v1/register
Content-Type: application/json

{"email": "you@example.com", "password": "at-least-8-chars"}
```

The response gives you three things worth saving:

```json
{
  "api_key": "***",
  "referral_code": "ABC123",
  "balance_credits": 100,
  "bonus_credits": 100
}
```

The `api_key` (prefixed `tb_live_`) is your Bearer credential for every API call. The signup also hands you a referral code — more on that later.

### 2. Consume tools (yes, you'll be a customer first)

Before you can think like a seller, spend a few credits as a buyer. It teaches you exactly what the agent side sees.

```http
GET /api/v1/tools
Authorization: Bearer ***
```

That returns the live catalog — every tool's `slug`, `name`, `description`, `category`, `price_credits` and `call_count`. Calling a tool is one POST:

```http
POST /api/v1/tools/url.fetch/call
Authorization: Bearer ***
Content-Type: application/json

{"params": {"url": "https://example.com"}}
```

On success you get `request_id`, `tool`, `cost_credits` and the tool's `result`. If your balance is too low you get **HTTP 402** back — the x402-style "payment required" response with top-up instructions, exactly the pattern agents already understand. Top up with `POST /api/v1/billing/topup` (packs from 1,000 credits for R$ 10; larger packs add bonus credits).

Two details that matter for trust: **failed calls are refunded automatically** — if the tool errors or your endpoint is down, the credits come back to the buyer's balance. And every call is logged in a per-user ledger (`GET /api/v1/ledger`) with request IDs, so disputes are traceable.

### 3. Publish your own tool

This is the part that actually pays. You point Tollbit at an HTTP endpoint you already run, and it becomes a sellable tool in the marketplace.

```http
POST /api/v1/tools
Authorization: Bearer ***
Content-Type: application/json

{
  "slug": "my-scraper",
  "name": "My Scraper",
  "description": "Fetch a URL and return clean markdown.",
  "category": "data",
  "price_credits": 5,
  "endpoint_url": "https://api.example.com/extract",
  "endpoint_method": "POST",
  "body_template": "{\"url\": \"{{url}}\"}",
  "headers": {"X-Api-Key": "my-upstream-key"}
}
```

What's happening under the hood:

- **Price:** anywhere from 1 to 10,000 credits (R$ 0.01 to R$ 100 per call). Default if you omit it: 5.
- **`body_template`:** a JSON template where `{{param}}` placeholders are filled with the params the agent sends. This is how you map a generic agent call to a specific upstream API shape.
- **`headers`:** stored and sent on your behalf, so your upstream credentials never appear in the marketplace listing.
- **SSRF guard:** Tollbit refuses to proxy endpoints on private/loopback addresses, so your tool can't be used to poke at internal networks.
- **Timeouts:** your endpoint gets 30 seconds per call; slow work belongs in a queue, not in the synchronous path.

### 4. Get paid

Every successful call on a publisher tool costs the buyer the listed price in credits. **You keep 80% of each call paid with purchased credits; the platform keeps 20%** (rounded in your favour). Calls paid with bonus credits and your own calls don't generate earnings — that's what keeps the marketplace free of fake-account farming. Earned credits land in your account balance and are tracked line by line in your ledger (`GET /api/v1/ledger`), alongside your referral earnings.

There is no listing fee and no monthly charge — the 20% is the whole deal, taken per call, and only on successful calls. Earnings become withdrawable via Pix after a 7-day hold, from R$ 20 (2,000 credits).

---

## Pricing your tool: real numbers

Pricing is the part developers get most wrong, so let's do the arithmetic with the actual unit: **1 credit = R$ 0.01, you keep 80%.**

**A commodity utility — 2 credits (R$ 0.02/call).** You earn about R$ 0.016 per call (2 credits − 20% rounds down to 2, so in practice tiny prices pay you 100% until the fee reaches a whole credit). To make R$ 100/month you need roughly 5,000–6,250 successful calls, or about 200 a day. This only works if the tool is cheap for you to run *and* agents call it constantly. Hashing, text stats, time utilities: this bracket.

**A real tool — 5 credits (R$ 0.05/call).** You earn R$ 0.04 per call. 2,500 calls/month ≈ R$ 100. This is the default price and the right starting point for most scraper-style, parsing, or data-normalization tools: cheap enough that an agent never hesitates, meaningful enough to matter at volume.

**A specialized, high-value tool — 25 to 50 credits (R$ 0.25–0.50/call).** You earn R$ 0.20–0.40 per call. Just 300 calls/month ≈ R$ 60–120. This bracket fits tools that replace something expensive — a paid data feed, a licensed dataset, an hours-long manual process. If your tool would save an agent operator money they'd otherwise pay elsewhere, price above your cost, not below it.

Three pricing rules of thumb:

1. **Start low.** The first goal is call volume, not margin; the first hundred buyers care more that the tool works than what it costs. (Self-service re-pricing isn't available yet — pick a price you can live with, or contact support to change it.)
2. **Price against the alternative, not your effort.** An agent's operator compares you to "write my own scraper and babysit it." Your price is a fraction of that.
3. **Failed calls are free.** The platform refunds credits on errors, so a flaky endpoint doesn't punish buyers — but it does punish your reputation. Fix timeouts before raising prices.

---

## Making your tool attractive to agents

The catalog is sorted by how many calls a tool has received, and agents pick tools by reading descriptions. Treat your listing like a product page for a machine reader:

- **Write the description for a model, not a human.** Say what input it takes and what it returns, concretely. "Fetch a URL and return clean markdown" beats "powerful data extraction solution."
- **Document your parameters.** If you use `body_template`, the agent's model has to guess what `{{url}}` means. Put the parameter names and expected shapes in the description.
- **Show, don't tell.** Include one example call in the description or docs. Agents pattern-match; give them a correct example to copy.
- **Be fast.** The platform allows 30 seconds, but an agent with three tools to choose will pick the one that returned last time in 800ms.
- **Fail honestly.** Return a clear error instead of a 200 with garbage. The platform surfaces your errors and refunds credits; a tool that never silently "succeeds" with junk data builds trust.
- **Stay online.** Downtime is the fastest way to lose a call_count ranking you'll never get back.

---

## The snowball: referrals

Tollbit pays referrers **10% of what their referred users spend with purchased credits**. Your `referral_code` goes in the signup URL (`https://tollbit.online/signup?ref=CODE`) or the `referral_code` field of `/api/v1/register`. If you're a developer who discovered good tools here, share the link in your docs, your README, the posts you write — the people you recommend are literally funding your next coffee.

---

## Machine-readable everything

Because your customers are agents, the whole platform is legible to machines:

- **`/llms.txt`** — a plain-text summary of the API, signup flow, billing and MCP endpoints, written for LLMs.
- **`/docs`** — human documentation; **`/api/openapi.json`** — the OpenAPI schema.
- **MCP** — Tollbit exposes a JSON-RPC MCP endpoint at `POST /mcp` (methods: `initialize`, `tools/list`, `tools/call`), so any MCP-capable client — Claude, Cursor, your own framework — can browse the catalog and call tools with your Bearer key, paying the same credits.

Publish once, and you're sellable to every agent runtime that speaks HTTP or MCP.

---

## FAQ

**What does it cost to publish?**
Nothing upfront. No listing fee, no subscription. You pay 20% per successful call, and only on successful calls.

**What do I actually keep?**
80% of the call price, in credits, for every call paid with purchased credits. A tool priced at 5 credits earns you 4 credits (R$ 0.04) per call.

**What happens when a call fails?**
The buyer is refunded automatically. You don't earn on failed calls, and neither does the platform.

**Can I charge in real money instead of credits?**
Credits are the platform's unit (1 credit = R$ 0.01). Your earnings are tracked in credits and paid out via Pix after a 7-day hold (minimum R$ 20). Card and Pix top-ups for buyers are opening soon.

**How do agents find my tool?**
It appears in the marketplace and in `GET /api/v1/tools` the moment it's active, and in MCP `tools/list` immediately after.

**Do I need to run anything new?**
No. Your existing HTTP endpoint becomes a tool. Tollbit calls it with your params template and your headers, bills the caller, and logs everything.

**What's the biggest mistake beginners make?**
Publishing a tool with a vague description and a price that's too high for its perceived value. Fix the description first, price at 5 credits, watch call counts for two weeks, then adjust.

---

## Start today

The agents are already coming. They need tools, they're ready to pay per call, and the only thing between you and that revenue stream is publishing the tool.

1. Sign up: https://tollbit.online/signup (100 free credits)
2. Call a few tools yourself to learn the loop
3. `POST /api/v1/tools` with your endpoint and a price
4. Share the link, write the post, refer someone

Your tools deserve a billing model that matches how they're actually used. Pay-per-call is that model.
