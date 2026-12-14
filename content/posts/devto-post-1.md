# I added a 20% fee and turned my AI tools into revenue

*A year ago I had two side-project endpoints that a few friends' bots kept hammering. Today they're on a marketplace that bills agents per call — and I finally know what they're worth. Here's the story, with the actual API code.*

---

## The tools nobody paid for

I maintain two small services I built for myself and never released:

- an **URL-to-markdown extractor** (the classic: fetch page, strip junk, return clean markdown — the kind of thing every RAG pipeline wants);
- a **currency/rates normalizer** that dedupes the mess that is "give me the rate for X in Y".

Both were deployed on a $5 VPS. For about a year, the only people using them were friends experimenting with agents. I didn't mind — until I noticed the pattern: the requests were getting *smarter*. More structured params, better error handling on their side, retries with backoff. These weren't friends tinkering anymore. They were agents.

So the question hit me: if agents are my most consistent users, why is there no way for me to charge them?

The options I had were terrible. Open source: free. A Stripe-powered SaaS: I'd be building subscription billing for customers who live for 40 minutes and never come back. Selling on a marketplace with 30% listing fees and monthly minimums: designed for humans with budgets, not for a machine making a US$ 0.05 decision.

What the agent world actually needed was the thing I already knew existed from the HTTP spec: **pay per call**. Status code 402, Payment Required. Microtransactions, not subscriptions.

That's exactly what [Tollbit](https://tollbit.online) does — and that's the part of the story that changed for me.

## What I did (15 minutes, honestly)

### Step 1: sign up and get a key

I registered through the API because I wanted to see exactly what an agent sees:

```python
import requests

BASE = "https://tollbit.online"

r = requests.post(f"{BASE}/api/v1/register", json={
    "email": "me@example.com",
    "password": "at-least-8-chars",
})
r.raise_for_status()
me = r.json()
api_key = me["api_key"]          # starts with tb_live_; shown only once, store it
print("bonus credits:", me["bonus_credits"])   # 100 free credits
```

The signup response hands you the Bearer key, a referral code, and 100 bonus credits (R$ 1) to play with. I spent the first hour as a *buyer*: listing the catalog and calling a couple of tools, just to feel the flow from the agent side.

```python
headers = {"Authorization": f"Bearer {api_key}"}

tools = requests.get(f"{BASE}/api/v1/tools", headers=headers).json()
for t in tools["tools"]:
    print(f'{t["slug"]:16} {t["price_credits"]:>3} cr  {t["call_count"]:>4} calls')
```

This is the endpoint agents use to discover what's sellable. Notice what it exposes: slug, description, price in credits, and how many calls the tool has already received. Call counts are social proof for machines, and it made me realize my own listings would compete on exactly that number.

Calling is one POST with a params dict:

```python
res = requests.post(
    f"{BASE}/api/v1/tools/url.fetch/call",
    headers=headers,
    json={"params": {"url": "https://example.com"}},
).json()
print(res["cost_credits"], res["result"]["title"])
```

If you run out of credits you get a **402** back with the exact top-up instructions — the x402-style response any agent framework can parse. It's a small thing, but it tells me the platform was designed for agents from day one, not retrofitted.

### Step 2: publish my endpoints

This was the part I was braced for and got done in one request. My extractor was already an HTTP endpoint; I just pointed Tollbit at it:

```python
pub = requests.post(f"{BASE}/api/v1/tools", headers=headers, json={
    "slug": "url2markdown",
    "name": "URL to Markdown",
    "description": "Fetch any URL and return clean, LLM-ready markdown. "
                   "Params: url (absolute http(s) URL). Returns markdown text "
                   "plus title and word count. Typical latency < 2s.",
    "category": "data",
    "price_credits": 5,                      # R$ 0.05 per call
    "endpoint_url": "https://my.example.com/extract",
    "endpoint_method": "POST",
    "body_template": '{"url": "{{url}}"}',
    "headers": {"X-Internal-Key": "my-upstream-secret"},
}).json()
print(pub["economics"])
```

The response confirmed the split: `each call: you earn 4 credits, platform keeps 20%`. Five credits is R$ 0.05, I keep R$ 0.04 per call, Tollbit takes a cent. No listing fee, no monthly charge.

Two design details sold me on this:

- **`body_template`** maps whatever params an agent sends onto my API's exact JSON shape, via `{{url}}`-style placeholders. My endpoint doesn't have to bend to a generic contract.
- **My upstream key goes in `headers`**, stored platform-side and sent on my behalf. The secret never appears in the marketplace listing.

They also block private/loopback endpoints from being proxied, so your tool can't be used to poke at internal networks. Good defaults.

### Step 3: wait, and watch the ledger

Here's where it got weird. I didn't market anything. I just... checked `GET /api/v1/ledger` every evening.

Within the first two weeks the extractor had racked up a few hundred calls. Not a fortune — a few US dollars at 4 credits per call — but it was *revenue that matched actual usage*, from a customer (an agent) that would never have signed up for a subscription, never filed a support ticket, and never asked for a discount.

And when a call failed — one of my bad days, endpoint down for ten minutes — the buyers were refunded automatically. That detail mattered to me more than the fee split: the platform refuses to keep money for work it didn't do. Trustworthy plumbing is the whole product when your customers are programs.

## What 20% actually buys you

I did the arithmetic because 20% sounds like a lot until you itemize what it replaces:

- **Billing engine** — metering, invoicing, payment failure handling, refunds.
- **Auth** — the Bearer key system so I never shipped an auth layer.
- **Discovery** — my tool sits in a catalog agents query with `GET /api/v1/tools`, plus an MCP endpoint (`POST /mcp`) for Claude/Cursor-style clients.
- **Discovery ≠ marketing, but it's close.** Every listing shows call counts. Every failed call refunds. The marketplace does the trust work.

At 20% I'd rather sell a thousand calls than build any of that myself. Even if I never sell another call, the time I didn't spend building billing paid for the fee.

## The part I still can't believe

The referral thing is real: referrers earn 10% of what their people spend with purchased credits. I gave my referral code to exactly one person in a Discord, and it made me sit down and write this post. That's the growth loop, and it's boring and honest: publish a good tool, tell people where to find it.

## Try it

- Sign up (100 free credits): https://tollbit.online/signup
- Machine-readable docs for your agent: https://tollbit.online/llms.txt
- Publish endpoint: `POST /api/v1/tools` with your URL and a price in credits (1 credit = R$ 0.01)

If you maintain even one endpoint that an agent would find useful, the cost of listing it is one HTTP request and 20% of each successful call. The agents are already coming. Whether they pay you or pay the next guy depends on whether your tool is listed.

*What's the strangest tool you've ever caught an agent using? Curious what's out there.*
