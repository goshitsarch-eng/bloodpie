import http.server, json, sys
state = {"m1": "unloaded", "fake-llama-7b": "loaded"}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/models":
            body = json.dumps({"data": [{"id": k, "status": {"value": v}, "context_length": 8192} for k, v in state.items()]}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()
    def do_POST(self):
        if self.path == "/v1/chat/completions":
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
            body = json.dumps({"choices": [{"message": {"role": "assistant", "content": "hello from fake llama"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
            return
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/models": state[body["model"]] = "unloaded"
        elif self.path == "/models/load": state[body["model"]] = "loaded"
        elif self.path == "/models/unload": state[body["model"]] = "unloaded"
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b"{}")
http.server.HTTPServer(("127.0.0.1", 18777), H).serve_forever()
