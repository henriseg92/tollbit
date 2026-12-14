# Awesome list entry — punkpeye/awesome-mcp-servers

## Recommended category

**🔗 Aggregators** — described in the list as "Servers for accessing many apps and tools through a single MCP server." That is exactly what Tollbit is: one hosted MCP server (`POST /mcp`) that exposes a catalog of many tools — built-ins plus publisher tools — behind a single Bearer key, with per-call billing.

## The line (paste into the Aggregators section, alphabetical order)

```markdown
- [Tollbit](https://tollbit.online) ☁️ - Pay-per-call marketplace for AI agent tools: one hosted MCP server exposing a catalog of paid tools (credits, 1 credit = US$ 0.01) with x402-style HTTP 402 billing responses; publish your own HTTP endpoint as a sellable tool via POST /api/v1/tools and keep 80% of each successful call. REST API + llms.txt docs.
```

## Justification (for the PR description)

1. **Category fit.** Tollbit is a hosted, cloud-run MCP server (no local install — the list's legend marks it ☁️) whose entire purpose is giving an agent access to many tools through one endpoint. The Aggregators section already contains marketplaces and hosted catalogs (e.g., findagent-mcp, a "marketplace of vetted agents"), so a paid-tools marketplace belongs there. If maintainers prefer, **🛠️ Developer Tools** is a reasonable secondary home, since the built-ins (url.fetch, hash.text, text.stats, currency.convert, weather.now) are developer utilities.
2. **It's a real MCP server, not just an API.** Tollbit speaks MCP JSON-RPC 2.0 at `POST /mcp` with `initialize`, `tools/list` and `tools/call`, authenticated with a Bearer API key — any MCP client (Claude, Cursor, etc.) can connect and pay for calls with the operator's key. This is verified against the live codebase (FastAPI app, `app/mcp.py`).
3. **Novelty to the list.** The list currently has no entry combining an MCP server with per-call metered billing. Tollbit adds the pay-per-call dimension (credits, 402/x402 payment responses, automatic refunds on failed calls), which is directly relevant to the MCP ecosystem's direction.
4. **Link target.** The list links to GitHub repos; Tollbit is hosted at https://tollbit.online (source repo: https://github.com/henriseg92/tollbit). If the maintainer requires a repo link, point the entry at the GitHub repo and keep the site URL in the description.
5. **No hype, checkable facts.** The description claims only what the code implements: catalog via tools/list, calls via tools/call, 80/20 publisher split, credit pricing 1–10,000, MCP endpoint.

## Suggested PR title

`Add Tollbit to Aggregators: pay-per-call MCP marketplace with per-call billing`

## Notes for the human submitting the PR

- The awesome-mcp-servers README states the main list is "for servers with a GitHub repo you install and run yourself"; hosted servers are pointed to the sister list **awesome-remote-mcp-servers** (https://github.com/punkpeye/awesome-remote-mcp-servers). Tollbit is hosted-only, so the maintainer may redirect this PR there — the same entry line works for both lists (Aggregators / Remote Servers section).
- Keep the entry to one bullet, matching the existing format; do not add badges unless a Glama listing exists.
