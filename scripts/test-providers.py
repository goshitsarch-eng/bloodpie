#!/usr/bin/env python3
"""The real provider code against a local server that misbehaves on purpose.

usage: test-providers.py BINARY

Covers the OpenAI chat, OpenAI Responses, Anthropic, Google and Mistral wire
formats: tool calls, cut and empty streams, mid-stream errors, token limits
and HTTP errors. Needs no network and no credentials.
"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

hits = {}
lock = threading.Lock()


def turns(body):
    return body.get("messages") or body.get("input") or body.get("contents") or []


def text_of(m):
    c = m.get("content", m.get("parts"))
    if isinstance(c, str):
        return c
    return " ".join(p.get("text", "") for p in (c or []) if "text" in p)


def last_user(body):
    for m in reversed(turns(body)):
        if m.get("role") == "user" and text_of(m).strip():
            return text_of(m)
    return ""


def tool_outputs(body):
    found = []
    for m in turns(body):
        if m.get("role") == "tool":
            found.append(str(m.get("content")))
        if m.get("type") == "function_call_output":
            found.append(str(m.get("output")))
        parts = m.get("content") if isinstance(m.get("content"), list) else m.get("parts") or []
        for p in parts:
            if p.get("type") == "tool_result":
                c = p.get("content")
                found.append(c if isinstance(c, str) else " ".join(x.get("text", "") for x in c))
            if "functionResponse" in p:
                found.append(json.dumps(p["functionResponse"].get("response")))
    return " / ".join(o.strip() for o in found) if found else None


FIRST = json.dumps({"command": "echo first-$((1+0))"})
SECOND = json.dumps({"command": "echo second-$((1+1))"})


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def sse(self, events, done=True):
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        for e in events:
            self.wfile.write((e if isinstance(e, str) else f"data: {json.dumps(e)}\n\n").encode())
            self.wfile.flush()
        if done:
            self.wfile.write(b"data: [DONE]\n\n")

    def plain(self, status, body, kind="application/json", extra=()):
        data = body.encode()
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(data)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        name = last_user(body).strip().split()[0] if last_user(body).strip() else "plain"
        kind = ("a" if self.path.endswith("/messages") else "r" if self.path.endswith("/responses")
                else "g" if "GenerateContent" in self.path else "o")
        key = self.path.split("/")[1] + ":" + name
        with lock:
            hits[key] = hits.get(key, 0) + 1
        sent = json.dumps(body)
        if "Too-long history" in sent or name == "overflow":
            reply = None
            if "## Goal" in sent:
                reply = "SUMMARY OF EARLIER WORK"
            elif name == "overflow" and "compacted into the following summary" in sent:
                reply = "AFTER SUMMARY"
            elif name == "overflow":
                return self.plain(400, json.dumps({"error": {"code": "context_length_exceeded",
                                                            "message": "maximum context length is 500 tokens"}}))
            if reply and not body.get("stream"):
                return self.plain(200, json.dumps({"choices": [{"message": {"role": "assistant", "content": reply},
                                                                "finish_reason": "stop"}]}))
            if reply:
                return self.sse([{"choices": [{"delta": {"content": reply}, "finish_reason": None}]},
                                 {"choices": [{"delta": {}, "finish_reason": "stop"}]}])
        try:
            {"a": self.anthropic, "o": self.openai, "r": self.responses_api, "g": self.google}[kind](name, body, hits[key])
        except (BrokenPipeError, ConnectionResetError):
            pass

    # OpenAI chat completions
    def openai(self, name, body, n):
        chunk = lambda delta, finish=None: {"id": "c1", "object": "chat.completion.chunk", "model": body["model"],
                                            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
        usage = {"id": "c1", "choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}}
        good = [chunk({"role": "assistant", "content": "MOCK "}), chunk({"content": "REPLY"}), chunk({}, "stop"), usage]
        if name == "two":
            out = tool_outputs(body)
            if out is None:
                events = []
                for i, args in enumerate((FIRST, SECOND)):
                    events.append(chunk({"tool_calls": [{"index": i, "id": f"call_{i}", "type": "function", "function": {"name": "bash", "arguments": ""}}]}))
                    events.append(chunk({"tool_calls": [{"index": i, "function": {"arguments": args}}]}))
                return self.sse(events + [chunk({}, "tool_calls"), usage])
            return self.sse([chunk({"content": "tool said: " + out}), chunk({}, "stop"), usage])
        if name == "tool":
            out = tool_outputs(body)
            if out is None:
                call = {"index": 0, "id": "call_1", "type": "function", "function": {"name": "bash", "arguments": ""}}
                args = json.dumps({"command": "echo from-tool-$((1+1))"})
                return self.sse([chunk({"role": "assistant", "tool_calls": [call]}),
                                 chunk({"tool_calls": [{"index": 0, "function": {"arguments": args[:9]}}]}),
                                 chunk({"tool_calls": [{"index": 0, "function": {"arguments": args[9:]}}]}),
                                 chunk({}, "tool_calls"), usage])
            return self.sse([chunk({"content": "tool said: " + out.strip()}), chunk({}, "stop"), usage])
        if name == "r429" and n == 1:
            return self.plain(429, '{"error":{"message":"slow down"}}', extra=[("retry-after", "1")])
        if name == "r500":
            return self.plain(500, '{"error":{"message":"upstream exploded"}}')
        if name == "r401":
            return self.plain(401, '{"error":{"message":"Incorrect API key provided"}}')
        if name == "truncated":
            return self.sse([chunk({"role": "assistant", "content": "HALF A REP"})], done=False)
        if name == "garbage":
            return self.sse([chunk({"content": "BEFORE "}), "data: {not json\n\n", chunk({"content": "AFTER"}), chunk({}, "stop")])
        if name == "errorevent":
            return self.sse([chunk({"content": "PARTIAL "}), {"error": {"message": "server overloaded mid-stream"}}], done=False)
        if name == "empty":
            return self.sse([], done=False)
        if name == "html":
            return self.plain(200, "<html><body>Sign in to the hotel wifi</body></html>", "text/html")
        if name == "length":
            return self.sse([chunk({"content": "CUT OFF BY LIMIT"}), chunk({}, "length"), usage])
        if name == "hang":
            self.sse([chunk({"content": "START "})], done=False)
            time.sleep(12)
            return
        self.sse(good)

    # Anthropic messages
    def anthropic(self, name, body, n):
        ev = lambda kind, data: f"event: {kind}\ndata: {json.dumps(dict(type=kind, **data))}\n\n"
        start = ev("message_start", {"message": {"id": "m1", "type": "message", "role": "assistant", "model": body["model"],
                                                 "content": [], "usage": {"input_tokens": 11, "output_tokens": 1}}})
        text = lambda t: [ev("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}),
                          ev("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": t}})]
        end = lambda reason: [ev("content_block_stop", {"index": 0}),
                              ev("message_delta", {"delta": {"stop_reason": reason}, "usage": {"output_tokens": 7}}),
                              ev("message_stop", {})]
        if name in ("two", "tool"):
            out = tool_outputs(body)
            if out is None:
                events = [start]
                for i, args in enumerate((FIRST, SECOND) if name == "two" else (json.dumps({"command": "echo from-tool-$((1+1))"}),)):
                    events += [ev("content_block_start", {"index": i, "content_block": {"type": "tool_use", "id": f"toolu_{i}", "name": "bash", "input": {}}}),
                               ev("content_block_delta", {"index": i, "delta": {"type": "input_json_delta", "partial_json": args}}),
                               ev("content_block_stop", {"index": i})]
                events += [ev("message_delta", {"delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 7}}), ev("message_stop", {})]
                return self.sse(events, done=False)
            return self.sse([start] + text("tool said: " + out) + end("end_turn"), done=False)
        if name == "length":
            return self.sse([start] + text("CUT OFF BY LIMIT") + end("max_tokens"), done=False)
        if name == "never":
            out = None
            if out is None:
                args = json.dumps({"command": "echo from-tool-$((1+1))"})
                return self.sse([start, ev("content_block_start", {"index": 0, "content_block": {"type": "tool_use", "id": "toolu_1", "name": "bash", "input": {}}}),
                                 ev("content_block_delta", {"index": 0, "delta": {"type": "input_json_delta", "partial_json": args}})]
                                + end("tool_use"), done=False)
            return self.sse([start] + text("tool said: " + out.strip()) + end("end_turn"), done=False)
        if name == "truncated":
            return self.sse([start] + text("HALF A REP"), done=False)
        if name == "errorevent":
            return self.sse([start] + text("PARTIAL ") + [ev("error", {"error": {"type": "overloaded_error", "message": "Overloaded"}})], done=False)
        if name == "r401":
            return self.plain(401, '{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}')
        self.sse([start] + text("MOCK REPLY") + end("end_turn"), done=False)

    # OpenAI Responses
    def responses_api(self, name, body, n):
        ev = lambda kind, **data: f"event: {kind}\ndata: {json.dumps(dict(type=kind, **data))}\n\n"
        completed = ev("response.completed", response={"id": "r1", "status": "completed", "usage": {"input_tokens": 11, "output_tokens": 7}})
        text = lambda t: ev("response.output_text.delta", delta=t)
        call = lambda i, args: [ev("response.output_item.added", item={"type": "function_call", "call_id": f"call_{i}", "name": "bash", "arguments": ""}),
                                ev("response.function_call_arguments.delta", delta=args),
                                ev("response.output_item.done", item={"type": "function_call", "call_id": f"call_{i}", "name": "bash", "arguments": args})]
        if name in ("tool", "two"):
            out = tool_outputs(body)
            if out is None:
                events = call(0, FIRST) + (call(1, SECOND) if name == "two" else [])
                return self.sse(events + [completed], done=False)
            return self.sse([text("tool said: " + out), completed], done=False)
        if name == "truncated":
            return self.sse([text("HALF A REP")], done=False)
        if name == "empty":
            return self.sse([], done=False)
        if name == "errorevent":
            return self.sse([text("PARTIAL "), ev("error", message="server had an error")], done=False)
        if name == "length":
            return self.sse([text("CUT OFF BY LIMIT"), ev("response.incomplete", response={"id": "r1", "status": "incomplete"})], done=False)
        self.sse([text("MOCK "), text("REPLY"), completed], done=False)

    # Google generative AI
    def google(self, name, body, n):
        data = lambda parts, finish=None: {"candidates": [dict({"content": {"role": "model", "parts": parts}}, **({"finishReason": finish} if finish else {}))],
                                           "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 7}}
        if name in ("tool", "two"):
            out = tool_outputs(body)
            if out is None:
                calls = [{"functionCall": {"name": "bash", "args": json.loads(a)}} for a in ((FIRST, SECOND) if name == "two" else (FIRST,))]
                return self.sse([data(calls, "STOP")], done=False)
            return self.sse([data([{"text": "tool said: " + out}], "STOP")], done=False)
        if name == "truncated":
            return self.sse([data([{"text": "HALF A REP"}])], done=False)
        if name == "empty":
            return self.sse([], done=False)
        if name == "errorevent":
            return self.sse([data([{"text": "PARTIAL "}]), {"error": {"code": 503, "message": "The model is overloaded"}}], done=False)
        if name == "length":
            return self.sse([data([{"text": "CUT OFF BY LIMIT"}], "MAX_TOKENS")], done=False)
        self.sse([data([{"text": "MOCK "}]), data([{"text": "REPLY"}], "STOP")], done=False)


# scenario: (exit code, stdout, text required in stderr, requests or None)
CUT = (1, "", "stream ended without a complete reply", 4)
LIMIT = (1, "CUT OFF BY LIMIT", "output token limit", 1)
OK = {"plain": (0, "MOCK REPLY", "", 1), "tool": (0, "tool said: ", "", 2), "two": (0, "tool said: ", "", 2)}
COMMON = dict(OK, truncated=CUT, length=LIMIT)
PLANS = {
    "openai/o": dict(COMMON, empty=CUT, errorevent=(1, "", "overloaded", 4), r429=(0, "MOCK REPLY", "", 2),
                     r401=(1, "", "Incorrect API key", 1), html=(1, "", "web page", 1)),
    "anthropic/a": dict(COMMON, errorevent=(1, "", "Overloaded", 4), r401=(1, "", "invalid x-api-key", 1)),
    "responses/r": dict(COMMON, empty=CUT, errorevent=(1, "", "server had an error", 1)),
    "google/g": dict(COMMON, empty=CUT, errorevent=(1, "", "overloaded", 4)),
    "mistral/o": dict(OK, truncated=CUT, empty=CUT, length=LIMIT),
}


def main():
    binary = os.path.abspath(sys.argv[1])
    server = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    failures = []

    with tempfile.TemporaryDirectory(prefix="providers-") as home:
        agent = Path(home, ".bloodpie/agent")
        agent.mkdir(parents=True)
        catalog = Path(__file__).resolve().parent.parent / "catalog.json"
        if catalog.exists():
            shutil.copy(catalog, agent)
        shapes = {"openai": ("/{p}/v1", "openai-completions"), "anthropic": ("/{p}", "anthropic-messages"),
                  "responses": ("/{p}/v1", "openai-responses"), "google": ("/{p}/v1beta", "google-generative-ai"),
                  "mistral": ("/{p}", "mistral-conversations")}
        providers = {name: {"baseUrl": url + path.format(p=name), "api": api, "apiKey": "sk-test",
                            "models": [{"id": "mock"}]} for name, (path, api) in shapes.items()}
        (agent / "models.json").write_text(json.dumps({"providers": providers}))
        env = dict(HOME=home, PWD=home, PATH="/usr/bin:/bin", PI_OFFLINE="1")

        def run(plan):
            provider = plan.split("/")[0]
            for name, (code, out, err, requests) in PLANS[plan].items():
                prompt = f"{provider}:{name}"
                r = subprocess.run([binary, "--no-session", "--model", provider + "/mock", "-p", name + " " + prompt],
                                   cwd=home, env=env, capture_output=True, text=True, timeout=90,
                                   stdin=subprocess.DEVNULL)
                stdout = r.stdout.strip()
                problems = []
                if r.returncode != code:
                    problems.append(f"exit {r.returncode}, wanted {code}")
                if name in ("tool", "two"):
                    wanted = ["first-1", "second-2"] if name == "two" else ["-"]
                    if not (stdout.startswith(out) and all(w in stdout for w in wanted)):
                        problems.append(f"tools did not run: {stdout!r}")
                elif stdout != out:
                    problems.append(f"stdout {stdout!r}, wanted {out!r}")
                if err not in r.stderr:
                    problems.append(f"stderr {r.stderr.strip()!r} lacks {err!r}")
                seen = hits.get(f"{provider}:{name}", 0)
                if seen != requests:
                    problems.append(f"{seen} requests, wanted {requests}")
                if problems:
                    failures.append(f"{provider} {name}: " + "; ".join(problems))

        with ThreadPoolExecutor(len(PLANS)) as pool:
            list(pool.map(run, PLANS))
        # A conversation the provider will not take is summarised and sent again.
        for prompt, extra in (("plain Too-long history " + "word " * 3000, []), ("overflow openai:overflow", ["--continue"])):
            r = subprocess.run([binary, "--model", "openai/mock", *extra, "-p", prompt], cwd=home, env=env,
                               capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
        if r.returncode != 0 or r.stdout.strip() != "AFTER SUMMARY":
            failures.append(f"overflow recovery: exit {r.returncode}, {r.stdout.strip()!r} {r.stderr.strip()!r}")
        elif hits.get("openai:overflow") != 2:
            failures.append(f"overflow recovery: {hits.get('openai:overflow')} requests, wanted refusal then retry")
        # The summary is what was saved: resuming is not refused again.
        r = subprocess.run([binary, "--model", "openai/mock", "--continue", "-p", "overflow openai:overflow"],
                           cwd=home, env=env, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
        if r.returncode != 0 or hits.get("openai:overflow") != 3:
            failures.append(f"overflow resume: exit {r.returncode}, {hits.get('openai:overflow')} requests, wanted 3")

        # A server that stops sending must not hold the session: abort ends the turn.
        rpc = subprocess.Popen([binary, "--no-session", "--model", "openai/mock", "--mode", "rpc"], cwd=home, env=env,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        rpc.stdin.write(json.dumps({"id": "1", "type": "prompt", "message": "hang openai:hang"}) + "\n")
        rpc.stdin.flush()
        time.sleep(1.5)
        began = time.monotonic()
        try:
            out, _ = rpc.communicate('{"id":"2","type":"abort"}\n{"id":"3","type":"get_state"}\n', timeout=60)
        except subprocess.TimeoutExpired:
            rpc.kill()
            out, _ = rpc.communicate()
        if time.monotonic() - began > 5 or '"id":"3"' not in out.replace(" ", ""):
            failures.append(f"abort of a stalled request took {time.monotonic() - began:.1f}s")
        elif hits.get("openai:hang") != 1:
            failures.append(f"an aborted request was retried: {hits.get('openai:hang')} requests")
    server.shutdown()
    total = sum(len(p) for p in PLANS.values()) + 3
    for failure in sorted(failures):
        print("FAIL", failure)
    print(f"{total - len(failures)}/{total} provider scenarios passed")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
