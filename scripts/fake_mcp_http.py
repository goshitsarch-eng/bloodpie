#!/usr/bin/env python3
"""Fake streamable-HTTP MCP server for bloodpie tests (SSE-framed replies)."""
import http.server
import json
import sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8919


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = body.get("method", "")
        if "id" not in body:  # notification
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if method == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "fake-http", "version": "1"}}
        elif method == "tools/list":
            result = {"tools": [{"name": "echo", "description": "echoes",
                                 "inputSchema": {"type": "object",
                                                 "properties": {"text": {"type": "string"}},
                                                 "required": ["text"]}}]}
        elif method == "tools/call":
            text = body["params"]["arguments"].get("text", "")
            result = {"content": [{"type": "text", "text": "echo:" + text}], "isError": False}
        else:
            result = {}
        payload = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result})
        sse = ("event: message\r\ndata: " + payload + "\r\n\r\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Mcp-Session-Id", "sess-123")
        self.send_header("Content-Length", str(len(sse)))
        self.end_headers()
        self.wfile.write(sse)


http.server.HTTPServer(("127.0.0.1", PORT), H).serve_forever()
