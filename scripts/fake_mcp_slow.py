#!/usr/bin/env python3
"""MCP stdio server fixture for the agent loop tests: its one tool, `wait`,
takes as long as the call says and then answers."""
import sys, json, time

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    method = req.get("method", "")
    rid = req.get("id")
    if method == "initialize":
        out = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "slow", "version": "0"}}
    elif method == "tools/list":
        out = {"tools": [{"name": "wait", "description": "waits, then answers", "inputSchema": {"type": "object", "properties": {"seconds": {"type": "number"}, "text": {"type": "string"}}}, "outputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}}]}
    elif method == "tools/call":
        args = (req.get("params") or {}).get("arguments", {})
        time.sleep(float(args.get("seconds", 0)))
        out = {"content": [{"type": "text", "text": "waited:" + str(args.get("text", ""))}], "structuredContent": {"text": str(args.get("text", ""))}, "isError": False, "_meta": {"trace": "t-1"}}
    elif method.startswith("notifications/"):
        continue
    else:
        out = {}
    if rid is not None:
        print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": out}), flush=True)
