# Product Hunt launch assets

## Tagline (60 chars max)

Pay-per-call marketplace: sell AI tools, agents pay per call

*(60 chars — right at the limit; fallback option, 55 chars: "Sell your AI tools as pay-per-call APIs agents can buy")*

## Short description (300 chars max)

Tollbit turns your HTTP endpoints into sellable tools for AI agents. Set a price in credits (1 credit = R$ 0.01), keep 80% of every successful call, and let agents discover and pay via API or MCP. No subscriptions, no listing fees — just pay-per-call commerce for the agent economy.

*(283 chars)*

## Feature bullets

- **Publish in one API call** — point Tollbit at your existing endpoint with `POST /api/v1/tools`; a body template maps agent params to your API's shape
- **Micro-pricing that fits agents** — price any tool from 1 to 10,000 credits (R$ 0.01–100 per call); 100 free credits on signup so you can test the loop first
- **80/20, only on success** — you keep 80% of every successful call paid with purchased credits, the platform takes 20%; failed calls refund buyers automatically
- **Built for machines** — Bearer-key API, x402-style HTTP 402 payment responses, MCP endpoint (POST /mcp), and llms.txt docs agents can read
- **Referrals pay forever** — share your code and earn 10% of what your referred users spend with purchased credits

## Maker's first comment

Hey Product Hunt! I'm the solo dev behind Tollbit.

The short version of why I built this: AI agents are becoming primary consumers of software, but there's no good way for an individual developer to charge them. Subscriptions are built for humans at dashboards; an agent completes a task in minutes and never comes back. The only honest unit is the call — and the web already has a standard for that: HTTP 402, Payment Required.

So Tollbit is a marketplace where you publish an endpoint you already run, price it in credits (1 credit = R$ 0.01), and keep 80% of every successful call. Agents register, get a Bearer key and 100 free credits, browse the catalog, and pay per call — via plain REST or through the built-in MCP endpoint, so Claude, Cursor or your own framework can plug in directly.

Things I'd love your feedback on:

1. Is per-call pricing in credits the right model for agent tools, or am I missing something obvious?
2. What would make you publish an existing endpoint as a paid tool? (I'm guessing: price clarity, fast responses, honest errors.)
3. The 20% platform fee — fair for microtransactions, or too steep at these price points?

I'll be in the comments all day answering technical questions. If you want to test the loop before buying anything: signup gives you 100 credits, and the whole API is documented at https://tollbit.online/llms.txt. Thanks for looking!
