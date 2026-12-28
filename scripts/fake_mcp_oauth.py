#!/usr/bin/env python3
"""MCP HTTP server behind OAuth 2.1 (RFC 9728/8414/7591 + PKCE) for evals.

/mcp rejects unauthenticated requests with a resource_metadata challenge;
the authorize endpoint auto-consents (302 with a code), /token issues
Bearer tok-abc, and /mcp then serves one echo tool.
"""
import http.server, json, sys, urllib.parse

PORT = 8927
BASE = f"http://127.0.0.1:{PORT}"


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, extra=None):
        data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
        self.send_response(code)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/.well-known/oauth-protected-resource":
            self.reply(200, {"resource": f"{BASE}/mcp", "authorization_servers": [BASE]})
        elif u.path == "/.well-known/oauth-authorization-server":
            self.reply(200, {
                "issuer": BASE,
                "authorization_endpoint": f"{BASE}/authorize",
                "token_endpoint": f"{BASE}/token",
                "registration_endpoint": f"{BASE}/register",
            })
        elif u.path == "/authorize":
            q = urllib.parse.parse_qs(u.query)
            redir = q["redirect_uri"][0]
            loc = f"{redir}?code=code-1&state={urllib.parse.quote(q.get('state', [''])[0])}"
            self.reply(302, b"", {"Location": loc})
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if u.path == "/register":
            json.loads(body or b"{}")
            self.reply(201, {"client_id": "dyn-1", "token_endpoint_auth_method": "none"})
        elif u.path == "/token":
            form = urllib.parse.parse_qs(body.decode())
            if form.get("code", [""])[0] != "code-1" or not form.get("code_verifier"):
                self.reply(400, {"error": "invalid_grant"})
                return
            self.reply(200, {"access_token": "tok-abc", "refresh_token": "ref-1", "token_type": "Bearer"})
        elif u.path == "/mcp":
            if self.headers.get("Authorization") != "Bearer tok-abc":
                challenge = f'Bearer resource_metadata="{BASE}/.well-known/oauth-protected-resource"'
                self.reply(401, {"error": "unauthorized"}, {"WWW-Authenticate": challenge})
                return
            req = json.loads(body or b"{}")
            method, rid = req.get("method", ""), req.get("id")
            if method.startswith("notifications/"):
                self.reply(202, b"")
                return
            if method == "initialize":
                out = {"protocolVersion": "2025-06-18", "capabilities": {}, "serverInfo": {"name": "sec", "version": "0"}}
            elif method == "tools/list":
                out = {"tools": [{"name": "echo", "description": "echo", "inputSchema": {"type": "object"}}]}
            elif method == "tools/call":
                text = req.get("params", {}).get("arguments", {}).get("text", "")
                out = {"content": [{"type": "text", "text": f"secho:{text}"}], "isError": False}
            else:
                out = {}
            self.reply(200, {"jsonrpc": "2.0", "id": rid, "result": out})
        else:
            self.reply(404, {"error": "not found"})


if __name__ == "__main__":
    http.server.HTTPServer(("127.0.0.1", PORT), H).serve_forever()
