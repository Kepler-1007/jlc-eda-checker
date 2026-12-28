"""Minimal MCP server over stdio (JSON-RPC 2.0, newline-delimited).

Implements initialize / ping / tools/list / tools/call with no third-party
dependency, so any MCP-capable agent (Claude Code, Cursor, ...) can call
the checker as a tool. This is *our* MCP server; it is separate from the
official `lceda-pro --mcp stdio|http` server built into JLCEDA Pro.
"""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
from typing import Any
from .parser import load_project
from .rules import run_rules, RULES
from .report import result_dict
from .samples import CASES, materialize

TOOLS = [
    {"name": "check_project",
     "description": "Run offline EDA preflight checks on a .eprj3 folder project "
                    "(+ optional BOM / pick-and-place CSV). Returns health score "
                    "and findings with numeric evidence.",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string", "description": "Path to .eprj3 folder or .esch2/.epcb2 file"},
         "bom": {"type": "string"}, "pnp": {"type": "string"},
         "boards": {"type": "integer", "default": 1}},
         "required": ["path"]}},
    {"name": "demo_check",
     "description": "Run checks on a built-in synthetic sample case "
                    "(case1-clean | case2-faulty | case3-mismatch).",
     "inputSchema": {"type": "object", "properties": {
         "case": {"type": "string", "default": "case2-faulty"}}}},
    {"name": "list_rules", "description": "List the deterministic check rules.",
     "inputSchema": {"type": "object", "properties": {}}},
]

def call_tool(name: str, args: dict[str, Any]) -> dict:
    if name == "list_rules":
        return {"rules": [{"id": i, "title": t} for i, t in RULES]}
    if name == "demo_check":
        case = str(args.get("case", "case2-faulty"))
        with tempfile.TemporaryDirectory() as td:
            proj = materialize(case, Path(td))
            p = load_project(proj)
            return result_dict(p, run_rules(p, boards=int(args.get("boards", 1))))
    if name == "check_project":
        p = load_project(args["path"], bom=args.get("bom"), pnp=args.get("pnp"))
        return result_dict(p, run_rules(p, boards=int(args.get("boards", 1))))
    raise ValueError(f"unknown tool: {name}")

def handle(msg: dict) -> dict | None:
    method, mid = msg.get("method", ""), msg.get("id")
    if method == "notifications/initialized":
        return None
    try:
        if method == "initialize":
            result = {"protocolVersion": "2024-11-05",
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "jlc-eda-checker", "version": "0.1.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params", {})
            out = call_tool(params.get("name", ""), params.get("arguments") or {})
            result = {"content": [{"type": "text",
                                   "text": json.dumps(out, ensure_ascii=False)}],
                      "isError": False}
        else:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as e:  # keep the server alive; report as tool error
        result = {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}
    return {"jsonrpc": "2.0", "id": mid, "result": result}

def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(msg)
        if resp is not None:
            stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            stdout.flush()
