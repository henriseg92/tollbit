"""MCP JSON-RPC endpoint.

Tollbit speaks MCP: any MCP client can point at POST /mcp and call
paid tools with the operator's API key (Authorization: Bearer tb_live_...).

handle_mcp(conn, user, body) is called by app.main; `user` is None for the
public discovery methods (initialize, tools/list, ping); billing goes through the central engine in app.main
(lazy import to avoid a circular dependency at module load).
"""
from __future__ import annotations

import json
from typing import Any, Dict

from app.db import query

PROTOCOL_VERSION = "2025-06-18"
# methods that work without an API key (discovery only, nothing is charged)
PUBLIC_METHODS = ("initialize", "tools/list", "ping")
INSTRUCTIONS = ("Tollbit: pay-per-call tools for AI agents. Listing tools is free; calling one costs "
                "credits (1 credit = R$ 0.01) and needs an API key sent as Authorization: Bearer tb_live_... "
                "Get a free key with 100 bonus credits: POST https://tollbit.online/api/v1/register "
                "{\"email\": ..., \"password\": ...}. Out of credits: the error carries an x402 object "
                "with top-up packs. Docs: https://tollbit.online/docs")


def _rpc_error(req_id, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _rpc_result(req_id, result):
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _tool_json_schema(params_spec):
    """params_spec is either a list of param names or a dict of name->info."""
    props, required = {}, []
    if isinstance(params_spec, dict):
        for k, v in params_spec.items():
            props[k] = {"type": "string",
                        "description": (v or {}).get("description", k) if isinstance(v, dict) else k}
            if isinstance(v, dict) and v.get("required"):
                required.append(k)
    elif isinstance(params_spec, (list, tuple)):
        for item in params_spec:
            if isinstance(item, dict):
                name = item.get("name") or item.get("slug")
                if not name:
                    continue
                prop = {"type": item.get("type") if item.get("type") in ("string", "number") else "string",
                        "description": item.get("description") or item.get("desc") or name}
                if "default" in item:
                    prop["default"] = item["default"]
                props[name] = prop
                if item.get("required"):
                    required.append(name)
            else:
                name = str(item)
                props[name] = {"type": "string", "description": name}
    return {"type": "object", "properties": props, "required": required}


def handle_mcp(conn, user, body: Dict[str, Any]) -> Dict[str, Any]:
    method = body.get("method")
    params = body.get("params") or {}
    req_id = body.get("id")

    if method == "initialize":
        return _rpc_result(req_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "tollbit", "version": "1.2.0"},
            "instructions": INSTRUCTIONS,
        })

    if method == "ping":
        return _rpc_result(req_id, {})

    if method == "tools/list":
        from app import tools_builtin
        tools = []
        # builtin tools carry a rich params spec in memory
        for slug, t in tools_builtin.BUILTIN_TOOLS.items():
            tools.append({
                "name": slug,
                "description": "%s Cost: %d credits (R$ %.2f) per call." % (t["description"], t["price_credits"], t["price_credits"] / 100),
                "inputSchema": _tool_json_schema(t.get("params")),
                "annotations": {"cost_credits": t["price_credits"]},
            })
        # publisher tools from the marketplace (generic schema)
        rows = query("SELECT slug, name, description, price_credits FROM tools "
                     "WHERE active = 1 AND kind = 'publisher' ORDER BY slug")
        for r in rows:
            tools.append({
                "name": r["slug"],
                "description": "%s Cost: %d credits (R$ %.2f) per call." % ((r["description"] or r["name"]).rstrip(), r["price_credits"], r["price_credits"] / 100),
                "inputSchema": {"type": "object", "properties": {}, "required": [], "additionalProperties": True},
                "annotations": {"cost_credits": r["price_credits"]},
            })
        return _rpc_result(req_id, {"tools": tools})

    if method == "tools/call":
        if user is None:  # defensive: app.main already refuses anonymous calls
            return _rpc_error(req_id, -32001, "unauthorized: tools/call needs an API key")
        name = params.get("name")
        args = params.get("arguments") or {}
        if not name:
            return _rpc_error(req_id, -32602, "missing 'name' in params")
        # lazy import: app.main imports app.mcp at module load
        from app import main as _m
        tool = _m.tool_by_slug(name)
        if not tool:
            return _rpc_error(req_id, -32002, "Unknown tool: %s" % name)
        status, payload = _m.execute_call(user, tool, args)
        if status == "ok":
            text = payload["result"] if isinstance(payload["result"], str) \
                else json.dumps(payload["result"], ensure_ascii=False, default=str)
            return _rpc_result(req_id, {
                "content": [{"type": "text", "text": text}],
                "isError": False,
                "meta": {"request_id": payload.get("request_id"),
                        "cost_credits": payload.get("cost_credits")},
            })
        if status == "payment_required":
            price = int(tool["price_credits"])
            return _rpc_error(req_id, -32004,
                              "Payment required: this tool costs %d credits" % price, {
                "amount_credits": price,
                "balance": payload.get("balance", 0),
                "x402": {
                    "version": "1",
                    "payment_required": True,
                    "currency": "BRL-CREDIT",
                    "pay_to": "/api/v1/billing/topup",
                    "instructions": "POST /api/v1/billing/topup, then call the tool again.",
                },
            })
        text = json.dumps(payload, ensure_ascii=False, default=str)
        return _rpc_result(req_id, {
            "content": [{"type": "text", "text": text}],
            "isError": True,
        })

    return _rpc_error(req_id, -32601, "Method not found: %s" % method)
