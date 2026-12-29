#!/usr/bin/env python3
"""Scripted MCP stdio server for bloodpie's MCP client tests.

usage: fake_mcp_scripted.py MODES [RECORD_FILE]

MODES is a comma-separated list (use "plain" for none):
  old        answer initialize with protocol 2024-11-05
  badver     answer initialize with a protocol version nobody speaks
  stateless  reject initialize; speak the 2026-07-28 revision (server/discover)
  notools    declare no tools capability
  stubborn   keep running for 30 s after standard input closes (leave on SIGTERM)
  resources  list resources in two pages, with templates, an MCP App entry and
             icons, and read them by address
Every message received is appended to RECORD_FILE as one JSON line.
"""
import json
import os
import signal
import sys
import threading
import time

MODES = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else set()
RECORD = sys.argv[2] if len(sys.argv) > 2 else ""
LOCK = threading.Lock()
CANCELLED = set()
STATE = {"grown": False, "roots_reply": None}


def record(entry):
    if not RECORD:
        return
    with LOCK:
        with open(RECORD, "a") as f:
            f.write(json.dumps(entry) + "\n")


def send(msg):
    with LOCK:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()


def on_term(signum, frame):
    record({"signal": "term"})
    sys.exit(0)


signal.signal(signal.SIGTERM, on_term)


def tool(name, description="", schema=None):
    return {"name": name, "description": description, "inputSchema": schema or {"type": "object", "properties": {"text": {"type": "string"}}}}


def tools_page(cursor):
    if cursor is None:
        return {"tools": [tool("alpha", "first page")], "nextCursor": "p2"}
    if cursor == "p2":
        return {"tools": [tool("beta", "second page"), {"name": "untitled", "title": "Untitled tool", "inputSchema": {}}], "nextCursor": "p3"}
    last = [tool("gamma", "third page", {"type": "object", "properties": {"n": {"type": "integer"}}}),
            tool("odd.name-1", "needs a safe name"),
            {"name": "typed", "description": "has an output schema", "inputSchema": {"type": "object"},
             "outputSchema": {"type": "object", "properties": {"n": {"type": "integer"}}}},
            tool("echo", "echoes text"), tool("image", "draws a chart"), tool("grow", "adds a tool"), tool("roots", "asks for roots"), tool("log", "logs a line")]
    if STATE["grown"]:
        last.append(tool("delta", "added later"))
    return {"tools": last}


def capabilities():
    caps = {"resources": {}}
    if "notools" not in MODES:
        caps["tools"] = {"listChanged": True}
    return caps


def call_tool(rid, params):
    name = params.get("name", "")
    args = params.get("arguments") or {}
    token = (params.get("_meta") or {}).get("progressToken")
    if name == "echo":
        return {"content": [{"type": "text", "text": "echo:" + str(args.get("text", ""))}]}
    if name == "image":
        return {"content": [{"type": "text", "text": "a chart"}, {"type": "image", "data": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "mimeType": "image/png"}]}
    if name == "big":
        return {"content": [{"type": "text", "text": "x" * 30000}]}
    if name == "fail":
        return {"content": [], "isError": True}
    if name == "grow":
        STATE["grown"] = True
        send({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})
        return {"content": [{"type": "text", "text": "grown"}]}
    if name == "log":
        send({"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "warning", "logger": "db", "data": "disk is\nalmost full"}})
        return {"content": [{"type": "text", "text": "logged"}]}
    if name == "progress":
        for step in range(3):
            time.sleep(1.2)
            send({"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progressToken": token, "progress": step + 1, "total": 3}})
        time.sleep(0.6)
        return {"content": [{"type": "text", "text": "done after progress token=" + json.dumps(token)}]}
    if name == "slow":
        for _ in range(300):
            time.sleep(0.1)
            if rid in CANCELLED:
                return None
        return {"content": [{"type": "text", "text": "slow done"}]}
    if name == "roots":
        send({"jsonrpc": "2.0", "id": "srv-1", "method": "roots/list"})
        for _ in range(100):
            time.sleep(0.05)
            if STATE["roots_reply"] is not None:
                break
        return {"content": [{"type": "text", "text": json.dumps(STATE["roots_reply"], sort_keys=True)}]}
    if name == "typed":
        return {"content": [], "structuredContent": {"n": 7}}
    if name == "env":
        seen = ["%s=%s" % (key, os.environ.get(key, "")) for key in ("AI_AGENT", "PI_CODING_AGENT", "EXTRA")]
        return {"content": [{"type": "text", "text": " ".join(seen)}]}
    return {"content": [{"type": "text", "text": "unknown tool " + name}], "isError": True}


PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


def resources_reply(method, params):
    """The result of a resource request in the "resources" mode, or an error object."""
    if method == "resources/templates/list":
        return {"resourceTemplates": [
            {"uriTemplate": "fixture://{name}", "name": "by name", "_meta": {"internal": True}},
            {"uriTemplate": "ui://panel/{id}", "name": "panel"}]}
    if method == "resources/list":
        if params.get("cursor") is None:
            return {"resources": [{"uri": "fixture://hello", "name": "hello", "mimeType": "text/plain",
                                   "_meta": {"internal": True}, "icons": [{"src": "https://example.test/i.png"}]}],
                    "nextCursor": "r2"}
        return {"resources": [
            {"uri": "fixture://picture", "name": "picture", "mimeType": "image/png"},
            {"uri": "ui://panel", "name": "panel", "mimeType": "text/html;profile=mcp-app"},
            {"uri": "fixture://pair", "name": "pair"}]}
    uri = params.get("uri", "")
    if uri == "fixture://picture":
        return {"contents": [{"uri": uri, "mimeType": "image/png", "blob": PIXEL}]}
    if uri == "fixture://pair":
        return {"contents": [{"uri": uri + "/a", "text": "alpha"}, {"uri": uri + "/b", "text": "beta"}]}
    if uri == "fixture://empty":
        return {"contents": []}
    if uri == "fixture://nothing":
        return {"code": -32002, "message": "Resource not found"}
    return {"contents": [{"uri": uri, "text": "an \"error\" is only a word here"}]}


def answer(req):
    method = req.get("method", "")
    rid = req.get("id")
    params = req.get("params") or {}
    stateless = "stateless" in MODES
    if method == "initialize":
        if stateless:
            return send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32021, "message": "initialize is not part of this protocol revision"}})
        version = "2025-11-25"
        if "old" in MODES:
            version = "2024-11-05"
        if "badver" in MODES:
            version = "1999-01-01"
        return send({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": version, "capabilities": capabilities(), "serverInfo": {"name": "scripted", "version": "1"}, "instructions": "Scripted server:\n  Use it for tests.\n"}})
    if method == "server/discover":
        if not stateless:
            return send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}})
        return send({"jsonrpc": "2.0", "id": rid, "result": {"supportedVersions": ["2026-07-28"], "capabilities": capabilities(), "instructions": "Stateless scripted server."}})
    if stateless:
        meta = params.get("_meta") or {}
        if meta.get("io.modelcontextprotocol/protocolVersion") != "2026-07-28" or "io.modelcontextprotocol/clientInfo" not in meta:
            return send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32022, "message": "request metadata is missing"}})
    if method == "ping":
        return send({"jsonrpc": "2.0", "id": rid, "result": {}})
    if method == "tools/list":
        return send({"jsonrpc": "2.0", "id": rid, "result": tools_page(params.get("cursor"))})
    if "resources" in MODES and method in ("resources/list", "resources/templates/list", "resources/read"):
        result = resources_reply(method, params)
        if "code" in result:
            return send({"jsonrpc": "2.0", "id": rid, "error": result})
        return send({"jsonrpc": "2.0", "id": rid, "result": result})
    if method == "resources/list":
        return send({"jsonrpc": "2.0", "id": rid, "result": {"resources": [{"uri": "fixture://hello", "name": "hello", "mimeType": "text/plain"}]}})
    if method == "resources/read":
        return send({"jsonrpc": "2.0", "id": rid, "result": {"contents": [{"uri": params.get("uri", ""), "text": "an \"error\" is only a word here"}]}})
    if method == "tools/call":
        result = call_tool(rid, params)
        if result is None:
            return None
        if stateless and params.get("name") == "echo" and "inputResponses" not in params:
            # The stateless revision asks for input in the result instead of sending a request.
            return send({"jsonrpc": "2.0", "id": rid, "result": {"resultType": "input_required", "inputRequests": {"r1": {"method": "roots/list"}}, "requestState": "state-1"}})
        if stateless and params.get("name") == "echo":
            roots = params["inputResponses"]["r1"]["roots"]
            result = {"content": [{"type": "text", "text": "echo with %d root(s), state %s" % (len(roots), params.get("requestState"))}]}
        out_id = str(rid) if params.get("name") == "echo" and (params.get("arguments") or {}).get("text") == "string-id" else rid
        return send({"jsonrpc": "2.0", "id": out_id, "result": result})
    return send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found: " + method}})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        record(msg)
        if "method" not in msg:
            # The client's answer to a request of ours.
            if msg.get("id") == "srv-1":
                STATE["roots_reply"] = msg.get("result", msg.get("error"))
            continue
        if "id" not in msg:
            if msg["method"] == "notifications/cancelled":
                CANCELLED.add((msg.get("params") or {}).get("requestId"))
            continue
        threading.Thread(target=answer, args=(msg,), daemon=True).start()
    record({"stdin": "closed"})
    if "stubborn" in MODES:
        # Long enough to outlast the client's patience, not to outlive the test.
        for _ in range(300):
            time.sleep(0.1)


main()
