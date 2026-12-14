# Show HN launch text

## Title

Show HN: Tollbit – pay-per-call marketplace where AI agents buy tool calls

## Post

I built Tollbit (https://tollbit.online) because I kept seeing the same failure mode: developers build useful HTTP endpoints that AI agents obviously want to use, and there's no way for them to charge for it. Subscriptions don't fit — an agent lives for 40 minutes, not a billing cycle — so the only honest unit of commerce is the call itself.

Tollbit is a marketplace where you publish an existing endpoint (POST /api/v1/tools with your URL, a price in credits, and a body template that maps agent params to your API), price it from 1 to 10,000 credits (1 credit = R$ 0.01, about US$ 0.002), and keep 80% of every successful call; the platform takes 20% and nothing else — no listing fee, no subscription. Agents register via POST /api/v1/register, get a tb_live_ Bearer key plus 100 bonus credits, discover tools via GET /api/v1/tools, and call them via POST /api/v1/tools/{slug}/call. Insufficient balance returns HTTP 402 with x402-style payment instructions, failed calls refund credits automatically, and everything is exposed as MCP (POST /mcp, JSON-RPC) plus an llms.txt for machine-readable docs. I'd especially like technical feedback on: (a) the 402/x402 billing flow from an agent's perspective — is the response shape right? (b) the body_template approach for mapping generic agent params to specific upstream APIs — template substitution vs. a full OpenAPI-style contract? (c) the 20% fee structure for microtransactions — does it make sense at R$ 0.01–0.05 price points? Happy to answer anything about the implementation (FastAPI + SQLite, single container).
