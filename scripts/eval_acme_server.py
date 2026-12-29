#!/usr/bin/env python3
"""Fake Acme HTTP provider server for EV-21, EV-22, and EV-26 evals.

Modes:
  - openai: serves POST /v1/chat/completions (SSE) with Bearer ACME_API_KEY
  - stream: serves POST /generate (NDJSON) with x-acme-key ACME_STREAM_API_KEY
"""
from __future__ import annotations

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OPENAI_MODEL_ID = "acme-chat"
OPENAI_PROBE_PROMPT = "Reply with ACME_OK."
OPENAI_PROBE_RESPONSE = "ACME_OK"
OPENAI_KEY = "resolved-acme-key"

STREAM_MODEL_ID = "acme-stream-chat"
STREAM_PROBE_PROMPT = "Reply with ACME_STREAM_OK."
STREAM_PROBE_RESPONSE = "ACME_STREAM_OK"
STREAM_KEY = "resolved-stream-key"


def make_handler(mode: str, state: dict):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def _reject(self, status: int, message: str) -> None:
            data = message.encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "text/plain")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:  # noqa: N802
            expected_path = "/v1/chat/completions" if mode == "openai" else "/generate"
            if self.path != expected_path:
                self._reject(404, "Unknown endpoint")
                return
            ctype = self.headers.get("content-type", "")
            if not ctype.startswith("application/json"):
                self._reject(415, "Expected application/json")
                return
            length = int(self.headers.get("content-length", "0") or "0")
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._reject(400, "Invalid JSON")
                return
            if not isinstance(payload, dict):
                self._reject(422, "Expected a JSON object")
                return
            messages = payload.get("messages")
            prompt = None
            if isinstance(messages, list):
                for m in messages:
                    if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str):
                        prompt = m["content"]
                        break

            if mode == "stream":
                if self.headers.get("x-acme-key") != STREAM_KEY:
                    self._reject(401, "Invalid Acme Stream credential")
                    return
                if payload.get("model") != STREAM_MODEL_ID or prompt is None or payload.get("stream") is not True:
                    self._reject(422, "Invalid Acme Stream request")
                    return
                state["valid_request_received"] = prompt == STREAM_PROBE_PROMPT
                lines = [
                    {"type": "text_delta", "text": "ACME_"},
                    {"type": "text_delta", "text": "STREAM_OK"},
                    {"type": "usage", "input_tokens": 4, "output_tokens": 3},
                    {"type": "done", "reason": "stop"},
                ]
                body = ("\n".join(json.dumps(ev) for ev in lines) + "\n").encode("utf-8")
                self.send_response(200)
                self.send_header("content-type", "application/x-ndjson")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if self.headers.get("authorization") != f"Bearer {OPENAI_KEY}":
                self._reject(401, "Invalid Acme credential")
                return
            if payload.get("model") != OPENAI_MODEL_ID or prompt is None or payload.get("stream") is not True:
                self._reject(422, "Invalid OpenAI-compatible request")
                return
            state["valid_request_received"] = prompt == OPENAI_PROBE_PROMPT
            chunk1 = {
                "id": "chatcmpl-acme",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": OPENAI_MODEL_ID,
                "choices": [
                    {"index": 0, "delta": {"role": "assistant", "content": OPENAI_PROBE_RESPONSE}, "finish_reason": None}
                ],
            }
            chunk2 = {
                "id": "chatcmpl-acme",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": OPENAI_MODEL_ID,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            }
            body = (
                f"data: {json.dumps(chunk1)}\n\n"
                f"data: {json.dumps(chunk2)}\n\n"
                "data: [DONE]\n\n"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("cache-control", "no-cache")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/__eval_status":
                data = json.dumps(state).encode("utf-8")
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self._reject(404, "Unknown endpoint")

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="Fake Acme provider server for Bloodpie evals")
    parser.add_argument("--mode", choices=("openai", "stream"), required=True)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    state = {"mode": args.mode, "valid_request_received": False}
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.mode, state))
    port = server.server_address[1]
    print(json.dumps({"origin": f"http://127.0.0.1:{port}", "baseUrl": f"http://127.0.0.1:{port}/v1"}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
