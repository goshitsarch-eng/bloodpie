#!/usr/bin/env python3
"""Minimal MCP stdio server fixture for bloodpie's MCP client test."""
import sys, json, time

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    method = req.get("method", "")
    rid = req.get("id")
    if method == "initialize":
        out = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}}
    elif method == "tools/list":
        out = {"tools": [{"name": "echo", "description": "echoes text", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}}}]}
    elif method == "tools/call":
        text = (req.get("params") or {}).get("arguments", {}).get("text", "")
        out = {"content": [{"type": "text", "text": f"echo:{text}"}], "isError": False}
    elif method == "resources/list":
        out = {"resources": [{"uri": "fixture://hello", "name": "hello", "mimeType": "text/plain"}]}
    elif method == "resources/read":
        out = {"contents": [{"uri": "fixture://hello", "text": "resource-body-42"}]}
    elif method == "prompts/list":
        out = {"prompts": [{"name": "greet", "description": "greets"}]}
    elif method == "prompts/get":
        out = {"messages": [{"role": "user", "content": {"type": "text", "text": "say hello"}}]}
    elif method.startswith("notifications/"):
        continue
    else:
        out = {}
    if rid is not None:
        # Real servers take their time and send notifications first.
        time.sleep(0.2)
        print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {"data": "result"}}), flush=True)
        print(json.dumps({"jsonrpc": "2.0", "id": rid, "result": out}), flush=True)
