#!/usr/bin/env python3
"""Scripted streamable-HTTP MCP server, with an OAuth server beside it, for
bloodpie's MCP client tests.

usage: fake_mcp_web.py PORT [RECORD_FILE]

Paths:
  /mcp        a plain server: session, paged tools, JSON and SSE replies
  /auth/mcp   the same, behind a bearer token (see TOKENS)
  /stateless  speaks only the 2026-07-28 revision
  /flaky      answers 503 once, then like /mcp
  /token, /register, /.well-known/...   the OAuth side
Every request is appended to RECORD_FILE as one JSON line. Prints "ready"
once it listens. Leaves when its standard input (a pipe) closes, or after
five minutes.
"""
import http.server
import json
import os
import stat
import sys
import threading
import urllib.parse

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 20820
RECORD = sys.argv[2] if len(sys.argv) > 2 else ""
BASE = "http://127.0.0.1:%d" % PORT
STATE = {"session": 1, "valid": {"sess-1"}, "tokens": {"good-token"}, "refreshes": 0, "flaky": 0, "grown": False, "pending": None}
KEPT = ("authorization", "mcp-session-id", "mcp-protocol-version", "last-event-id", "mcp-method", "mcp-name", "accept", "content-type")


def record(entry):
    if RECORD:
        with open(RECORD, "a") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")


def tool(name):
    return {"name": name, "description": name + " tool", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}}}


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, status, body=b"", ctype="application/json", headers=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        if body:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, value, headers=None):
        self.send(status, json.dumps(value), "application/json", headers)

    def note(self, body):
        record({"verb": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items() if k.lower() in KEPT}, "body": body})

    def bearer(self):
        value = self.headers.get("Authorization", "")
        return value[7:] if value.startswith("Bearer ") else ""

    # --- OAuth ---------------------------------------------------------------
    def do_GET(self):
        self.note("")
        path = self.path.split("?")[0]
        if path == "/.well-known/oauth-protected-resource/auth/mcp":
            return self.send_json(200, {"resource": BASE + "/auth/mcp", "authorization_servers": [BASE + "/as"], "scopes_supported": ["mcp:read", "mcp:write"]})
        if path == "/.well-known/openid-configuration/as":
            return self.send_json(200, {"issuer": BASE + "/as", "authorization_endpoint": BASE + "/as/authorize", "token_endpoint": BASE + "/token", "registration_endpoint": BASE + "/register", "scopes_supported": ["mcp:read", "mcp:write", "offline_access"]})
        if path == "/.well-known/oauth-authorization-server/wrong":
            return self.send_json(200, {"issuer": BASE + "/elsewhere", "authorization_endpoint": BASE + "/x", "token_endpoint": BASE + "/y"})
        if path in ("/mcp", "/auth/mcp"):
            # Resuming a response stream that ended early.
            if self.headers.get("Last-Event-ID") == "ev-1" and STATE["pending"] is not None:
                payload = json.dumps({"jsonrpc": "2.0", "id": STATE["pending"], "result": {"content": [{"type": "text", "text": "resumed"}]}})
                STATE["pending"] = None
                return self.send(200, "id: ev-2\ndata: " + payload + "\n\n", "text/event-stream")
            return self.send(405)
        return self.send(404)

    def do_DELETE(self):
        self.note("")
        STATE["valid"].discard(self.headers.get("Mcp-Session-Id", ""))
        self.send(200)

    def token(self, form):
        if form.get("grant_type") == ["refresh_token"]:
            if form.get("refresh_token") == ["dead-refresh"]:
                return self.send_json(400, {"error": "invalid_grant", "error_description": "refresh token revoked"})
            STATE["refreshes"] += 1
            access = "fresh-token-%d" % STATE["refreshes"]
            STATE["tokens"] = {access}
            return self.send_json(200, {"access_token": access, "refresh_token": "refresh-%d" % STATE["refreshes"], "expires_in": 3600, "token_type": "Bearer"})
        if form.get("grant_type") == ["authorization_code"]:
            STATE["tokens"] = {"code-token"}
            return self.send_json(200, {"access_token": "code-token", "refresh_token": "code-refresh", "expires_in": 3600})
        return self.send_json(400, {"error": "unsupported_grant_type"})

    # --- MCP -----------------------------------------------------------------
    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode()
        self.note(raw)
        path = self.path.split("?")[0]
        if path == "/token":
            return self.token(urllib.parse.parse_qs(raw))
        if path == "/register":
            return self.send_json(201, {"client_id": "dyn-1", "client_name": json.loads(raw).get("client_name")})
        if path == "/flaky":
            STATE["flaky"] += 1
            if STATE["flaky"] == 1:
                return self.send(503, "warming up", "text/plain")
        elif path == "/auth/mcp":
            if self.bearer() not in STATE["tokens"]:
                return self.send(401, "", headers={"WWW-Authenticate": 'Bearer resource_metadata="%s/.well-known/oauth-protected-resource/auth/mcp"' % BASE})
        elif path not in ("/mcp", "/stateless"):
            return self.send(404)
        msg = json.loads(raw)
        method = msg.get("method", "")
        rid = msg.get("id")
        params = msg.get("params") or {}
        if "method" not in msg or "id" not in msg:
            return self.send(202)
        if path == "/stateless":
            return self.stateless(method, rid, params)
        if method == "initialize":
            sid = "sess-%d" % STATE["session"]
            STATE["valid"].add(sid)
            return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2025-11-25", "capabilities": {"tools": {"listChanged": True}, "resources": {}}, "serverInfo": {"name": "web", "version": "1"}}}, {"Mcp-Session-Id": sid})
        if self.headers.get("Mcp-Session-Id", "") not in STATE["valid"]:
            return self.send(404, "no such session", "text/plain")
        if self.headers.get("MCP-Protocol-Version") != "2025-11-25":
            return self.send(400, "missing MCP-Protocol-Version", "text/plain")
        if method == "ping":
            return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": {}})
        if method == "tools/list":
            if params.get("cursor") is None:
                return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": [tool("echo"), tool("whoami")], "nextCursor": "page-2"}})
            more = [tool("stream"), tool("resume"), tool("expire"), tool("revoke"), tool("roots")]
            if STATE["grown"]:
                more.append(tool("later"))
            return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": more}})
        if method == "tools/call":
            return self.call(rid, params)
        return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found: " + method}})

    def call(self, rid, params):
        name = params.get("name", "")
        args = params.get("arguments") or {}
        reply = lambda text: json.dumps({"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": text}]}})
        if name == "echo":
            return self.send(200, reply("echo:" + str(args.get("text", ""))))
        if name == "whoami":
            return self.send(200, reply("bearer:" + self.bearer()))
        if name == "stream":
            STATE["grown"] = True
            body = ": keep-alive\r\n\r\n"
            body += "event: message\r\ndata: " + json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info", "data": {"step": 1}}}) + "\r\n\r\n"
            body += "data: " + json.dumps({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}) + "\r\n\r\n"
            body += "event: message\r\ndata: " + reply("streamed") + "\r\n\r\n"
            return self.send(200, body, "text/event-stream")
        if name == "resume":
            STATE["pending"] = rid
            body = "id: ev-1\nretry: 10\ndata: " + json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {"data": "half way"}}) + "\n\n"
            return self.send(200, body, "text/event-stream")
        if name == "roots":
            body = "data: " + json.dumps({"jsonrpc": "2.0", "id": "srv-1", "method": "roots/list"}) + "\n\n"
            body += "data: " + reply("asked for roots") + "\n\n"
            return self.send(200, body, "text/event-stream")
        if name == "expire":
            STATE["valid"] = set()
            STATE["session"] += 1
            return self.send(200, reply("session dropped"))
        if name == "revoke":
            STATE["tokens"] = set()
            return self.send(200, reply("token revoked"))
        return self.send(200, json.dumps({"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": "unknown tool"}], "isError": True}}))

    def stateless(self, method, rid, params):
        if method == "initialize":
            return self.send_json(400, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32021, "message": "this server speaks only 2026-07-28"}})
        meta = params.get("_meta") or {}
        if self.headers.get("MCP-Protocol-Version") != "2026-07-28" or self.headers.get("Mcp-Method") != method or meta.get("io.modelcontextprotocol/protocolVersion") != "2026-07-28":
            return self.send_json(400, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32022, "message": "request metadata is missing"}})
        if method == "server/discover":
            return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": {"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}, "instructions": "Stateless web server."}})
        if method == "tools/list":
            return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": [tool("echo")]}})
        if method == "tools/call":
            return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": "stateless echo:%s name-header:%s" % ((params.get("arguments") or {}).get("text", ""), self.headers.get("Mcp-Name"))}]}})
        return self.send_json(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found: " + method}})


# One thread a connection: a client that keeps an idle connection open must
# not keep the next one waiting.
server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
server.daemon_threads = True


def leave_with_parent():
    """Ends this server when the test that started it is gone, however it went."""
    sys.stdin.buffer.read()
    os._exit(0)


# The test holds this process's standard input as a pipe; it closes when the
# test ends. A server nobody stops leaves by itself after five minutes.
if stat.S_ISFIFO(os.fstat(0).st_mode):
    threading.Thread(target=leave_with_parent, daemon=True).start()
watchdog = threading.Timer(300, os._exit, [0])
watchdog.daemon = True
watchdog.start()
print("ready", flush=True)
server.serve_forever()
