"""Drive the terminal app on a pseudo-terminal and read its screen back.

Runs the built `bloodpie-tui` against a local stand-in for a model that calls
tools, keeps a copy of the screen as a terminal would show it, asserts on what
the transcript, the tool rows and the footer say, and prints the last screen.

    python3 scripts/test-tuiview.py ~/out/agent-tuiview/bloodpie-tui [scratch-dir]
"""
import base64
import fcntl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import struct
import subprocess
import sys
import termios
import threading
import time
import unicodedata

ROWS, COLS = 120, 100


class Screen:
    """Enough of a terminal to know which character is in which cell."""

    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.cells = [[" "] * cols for _ in range(rows)]
        self.r = self.c = 0
        self.saved = (0, 0)
        self.top, self.bottom = 0, rows - 1
        self.pending = b""
        self.state = "ground"
        self.arg = ""
        self.last = " "
        self.titles = []
        self.pictures = []
        self.raw = bytearray()

    def text(self):
        return "\n".join("".join(row).rstrip() for row in self.cells)

    def lines(self):
        return ["".join(row).rstrip() for row in self.cells]

    def feed(self, data):
        self.raw.extend(data)
        data = self.pending + data
        try:
            text = data.decode("utf-8")
            self.pending = b""
        except UnicodeDecodeError as e:
            if e.reason != "unexpected end of data":
                text = data.decode("utf-8", "replace")
                self.pending = b""
            else:
                text = data[:e.start].decode("utf-8", "replace")
                self.pending = data[e.start:]
        for ch in text:
            self.put(ch)

    def scroll_up(self, n=1):
        for _ in range(n):
            del self.cells[self.top]
            self.cells.insert(self.bottom, [" "] * self.cols)

    def scroll_down(self, n=1):
        for _ in range(n):
            del self.cells[self.bottom]
            self.cells.insert(self.top, [" "] * self.cols)

    def newline(self):
        if self.r == self.bottom:
            self.scroll_up()
        elif self.r < self.rows - 1:
            self.r += 1

    def put(self, ch):
        s = self.state
        if s == "ground":
            if ch == "\x1b":
                self.state = "esc"
            elif ch == "\r":
                self.c = 0
            elif ch == "\n":
                self.newline()
            elif ch == "\b":
                self.c = max(0, self.c - 1)
            elif ch == "\t":
                self.c = min(self.cols - 1, (self.c // 8 + 1) * 8)
            elif ch < " " or ch == "\x7f":
                pass
            else:
                self.write(ch)
        elif s == "esc":
            self.arg = ""
            if ch == "[":
                self.state = "csi"
            elif ch == "]":
                self.state = "osc"
            elif ch in "P_^X":
                self.state = "string"
                self.kind = ch
            elif ch == "7":
                self.saved = (self.r, self.c)
                self.state = "ground"
            elif ch == "8":
                self.r, self.c = self.saved
                self.state = "ground"
            elif ch == "M":
                if self.r == self.top:
                    self.scroll_down()
                else:
                    self.r = max(0, self.r - 1)
                self.state = "ground"
            elif ch in "()":
                self.state = "charset"
            else:
                self.state = "ground"
        elif s == "charset":
            self.state = "ground"
        elif s == "csi":
            if "\x40" <= ch <= "\x7e":
                self.csi(self.arg, ch)
                self.state = "ground"
            else:
                self.arg += ch
        elif s in ("osc", "string"):
            if ch == "\x07" or (ch == "\\" and self.arg.endswith("\x1b")):
                body = self.arg[:-1] if ch == "\\" else self.arg
                if s == "osc" and body[:2] in ("0;", "2;"):
                    self.titles.append(body[2:])
                if s == "osc" and body.startswith("1337;File="):
                    self.pictures.append(("iterm2", self.r, self.c, body[:80]))
                if s == "string" and self.kind == "_" and body.startswith("G"):
                    self.pictures.append(("kitty", self.r, self.c, body[:80]))
                self.state = "ground"
            else:
                self.arg += ch

    def write(self, ch):
        if unicodedata.combining(ch):
            return
        wide = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if self.c + wide > self.cols:
            self.c = 0
            self.newline()
        self.cells[self.r][self.c] = ch
        if wide == 2 and self.c + 1 < self.cols:
            self.cells[self.r][self.c + 1] = ""
        self.c += wide
        self.last = ch

    def csi(self, arg, final):
        private = arg != "" and arg[0] in "?<>="
        if self.c >= self.cols:
            self.c = self.cols - 1
        nums = [int(p) if p.isdigit() else 0 for p in re.split("[;:]", arg.lstrip("?<>="))] if arg.lstrip("?<>=") else []
        n = nums[0] if nums and nums[0] else 1
        if private:
            if final in "hl" and 1049 in nums:
                self.cells = [[" "] * self.cols for _ in range(self.rows)]
                self.r = self.c = 0
            return
        if final in "Hf":
            self.r = min(self.rows, max(1, nums[0] if nums and nums[0] else 1)) - 1
            self.c = min(self.cols, max(1, nums[1] if len(nums) > 1 and nums[1] else 1)) - 1
        elif final == "A":
            self.r = max(0, self.r - n)
        elif final == "B":
            self.r = min(self.rows - 1, self.r + n)
        elif final == "C":
            self.c = min(self.cols - 1, self.c + n)
        elif final == "D":
            self.c = max(0, self.c - n)
        elif final == "E":
            self.r, self.c = min(self.rows - 1, self.r + n), 0
        elif final == "F":
            self.r, self.c = max(0, self.r - n), 0
        elif final == "G":
            self.c = min(self.cols, n) - 1
        elif final == "d":
            self.r = min(self.rows, n) - 1
        elif final == "J":
            mode = nums[0] if nums else 0
            if mode == 0:
                self.cells[self.r][self.c:] = [" "] * (self.cols - self.c)
                for row in range(self.r + 1, self.rows):
                    self.cells[row] = [" "] * self.cols
            elif mode == 1:
                self.cells[self.r][:self.c + 1] = [" "] * (self.c + 1)
                for row in range(self.r):
                    self.cells[row] = [" "] * self.cols
            else:
                self.cells = [[" "] * self.cols for _ in range(self.rows)]
        elif final == "K":
            mode = nums[0] if nums else 0
            if mode == 0:
                self.cells[self.r][self.c:] = [" "] * (self.cols - self.c)
            elif mode == 1:
                self.cells[self.r][:self.c + 1] = [" "] * (self.c + 1)
            else:
                self.cells[self.r] = [" "] * self.cols
        elif final == "X":
            self.cells[self.r][self.c:self.c + n] = [" "] * min(n, self.cols - self.c)
        elif final == "P":
            row = self.cells[self.r]
            del row[self.c:self.c + n]
            row.extend([" "] * (self.cols - len(row)))
        elif final == "@":
            row = self.cells[self.r]
            row[self.c:self.c] = [" "] * n
            del row[self.cols:]
        elif final == "L":
            for _ in range(n):
                del self.cells[self.bottom]
                self.cells.insert(self.r, [" "] * self.cols)
        elif final == "M":
            for _ in range(n):
                del self.cells[self.r]
                self.cells.insert(self.bottom, [" "] * self.cols)
        elif final == "S":
            self.scroll_up(n)
        elif final == "T":
            self.scroll_down(n)
        elif final == "r":
            self.top = (nums[0] if nums and nums[0] else 1) - 1
            self.bottom = (nums[1] if len(nums) > 1 and nums[1] else self.rows) - 1
            self.r = self.c = 0
        elif final == "b":
            for _ in range(n):
                self.write(self.last)
        elif final == "s":
            self.saved = (self.r, self.c)
        elif final == "u" and not arg:
            self.r, self.c = self.saved


class App:
    def __init__(self, binary, home, cwd, args=(), env=None):
        self.screen = Screen(ROWS, COLS)
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        full = dict(HOME=str(home), PWD=str(cwd), PATH=os.environ["PATH"], TERM="xterm-256color", PI_OFFLINE="1",
                    PI_SKIP_VERSION_CHECK="1")
        full.update(env or {})
        self.proc = subprocess.Popen([binary, *args], cwd=cwd, env=full, stdin=slave, stdout=slave, stderr=slave,
                                     start_new_session=True)
        os.close(slave)
        self.fd = master

    def pump(self, seconds):
        deadline = time.monotonic() + seconds
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return
            if select.select([self.fd], [], [], left)[0]:
                try:
                    self.screen.feed(os.read(self.fd, 65536))
                except OSError:
                    return

    def wait(self, marker, timeout=30, gone=None):
        """Reads until `marker` is on screen (and `gone`, if given, is not)."""
        deadline = time.monotonic() + timeout
        while True:
            text = self.screen.text()
            if marker in text and (gone is None or gone not in text):
                self.pump(0.3)
                return self.screen.text()
            if time.monotonic() > deadline:
                raise AssertionError(f"never saw {marker!r} on screen:\n{show(text)}")
            self.pump(0.1)

    def send(self, data):
        os.write(self.fd, data if isinstance(data, bytes) else data.encode())

    def quit(self):
        self.send(b"\x04")
        try:
            # Keep reading: on leaving the full screen the app writes the
            # conversation out, and it waits while nobody reads it.
            deadline = time.monotonic() + 20
            while self.proc.poll() is None and time.monotonic() < deadline:
                self.pump(0.1)
            code = self.proc.wait(timeout=1)
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait()
            os.close(self.fd)
        return code


def show(text):
    lines = text.split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    first = next((i for i, line in enumerate(lines) if line.strip()), 0)
    return "\n".join(f"{i + 1:3} |{line}" for i, line in enumerate(lines) if i >= first)


def chunk(delta, finish=None, usage=None):
    body = {"id": "x", "model": "m-1", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
    if usage:
        body["usage"] = usage
    return b"data: " + json.dumps(body).encode() + b"\n\n"


def call(index, ident, name, arguments):
    return {"tool_calls": [{"index": index, "id": ident, "type": "function",
                            "function": {"name": name, "arguments": json.dumps(arguments)}}]}


# Prints a word, waits, prints another: neither word is in the command itself.
SLOW = "for w in ear-ly la-te; do printf '%s\\n' \"$w\" | tr -d -; sleep 3; done"
NOTES = "".join(f"note line {i}\n" for i in range(1, 13))
REPLY = """All done. Here is what changed:

1. The adder now **adds**; it used to ~~subtract~~.
2. Notes are in `notes.md`.
   - a nested point that is long enough to wrap around the edge of the terminal so the hanging indent can be seen
- [x] tests pass
- [ ] ship it

| file | change |
|---|---|
| calc.py | `-` became `+` |
| notes.md | new |

```python
def add(a, b):
    return a + b  # fixed
```
"""


def usage(prompt, completion, cached=0):
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion,
            "prompt_tokens_details": {"cached_tokens": cached}}


def text_of(message):
    content = message.get("content") or ""
    return content if isinstance(content, str) else " ".join(p.get("text", "") for p in content if isinstance(p, dict))


def script(messages):
    """What the stand-in model says next, from the conversation so far."""
    # A picture a tool returned may travel in a user message of its own, so
    # this prompt is looked for among all of them.
    slow = [i for i, m in enumerate(messages) if m["role"] == "user" and "slow please" in text_of(m)]
    if slow:
        if any(m["role"] == "tool" for m in messages[slow[-1]:]):
            return [chunk({"content": "slow done"}), chunk({}, "stop", usage(7200, 3, 7100))]
        return [chunk(call(0, "call_9", "bash", {"command": SLOW})), chunk({}, "tool_calls", usage(7100, 20, 7000))]
    pictures = [i for i, m in enumerate(messages) if m["role"] == "user" and "picture please" in text_of(m)]
    if pictures:
        if any(m["role"] == "tool" for m in messages[pictures[-1]:]):
            return [chunk({"content": "seen it"}), chunk({}, "stop", usage(7000, 3, 6900))]
        return [chunk(call(0, "call_8", "read", {"path": "dot.png"})), chunk({}, "tool_calls", usage(6500, 20, 6400))]
    last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
    asked = messages[last_user]["content"]
    asked = asked if isinstance(asked, str) else " ".join(p.get("text", "") for p in asked)
    results = sum(1 for m in messages[last_user:] if m["role"] == "tool")
    if "tools please" in asked:
        if results == 0:
            return [chunk({"reasoning_content": "Let me look at the files first."}),
                    chunk({"content": "I'll look around."}),
                    chunk(call(0, "call_1", "bash", {"command": "printf 'out-%s\\n' 1 2 3 4 5 6 7 8 9", "timeout": 20})),
                    chunk(call(1, "call_2", "read", {"path": "calc.py", "offset": 1, "limit": 2})),
                    chunk({}, "tool_calls", usage(1000, 100))]
        if results == 2:
            return [chunk(call(0, "call_3", "edit", {"path": "calc.py", "oldText": "a - b", "newText": "a + b"})),
                    chunk(call(1, "call_4", "write", {"path": "notes.md", "content": NOTES})),
                    chunk(call(2, "call_5", "grep", {"pattern": "return", "path": ".", "glob": "*.py"})),
                    chunk(call(3, "call_6", "ls", {})),
                    chunk(call(4, "call_7", "read", {"path": "missing.py"})),
                    chunk({}, "tool_calls", usage(3050, 200, 3000))]
        return [chunk({"content": REPLY}), chunk({}, "stop", usage(5070, 400, 5050))]
    return [chunk({"content": f"echo: {asked}"}), chunk({}, "stop", usage(6000, 5, 5900))]


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        for piece in script(body["messages"]):
            self.wfile.write(piece)
            self.wfile.flush()
            time.sleep(0.02)
        self.wfile.write(b"data: [DONE]\n\n")


DOT = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
RATES = {"input": 3, "output": 15, "cacheRead": 0.3, "cacheWrite": 3.75}


def pi_tokens(n):
    if n < 1000:
        return str(n)
    if n < 10000:
        return f"{n / 1000:.1f}k"
    if n < 1000000:
        return f"{round(n / 1000)}k"
    if n < 10000000:
        return f"{n / 1000000:.1f}M"
    return f"{round(n / 1000000)}M"


def footer_from_file(sessions):
    """Pi's footer counts, summed from every entry of the saved session."""
    path, = sessions.glob("*/*.jsonl")
    total = dict(input=0, output=0, cacheRead=0, cacheWrite=0, cost=0.0)
    for line in path.read_text().splitlines():
        entry = json.loads(line)
        used = entry.get("usage") if entry.get("type") in ("usage", "compaction", "branch_summary") else None
        message = entry.get("message") or {}
        if entry.get("type") == "message" and message.get("role") in ("assistant", "toolResult"):
            used = message.get("usage")
        if not used:
            continue
        for key in ("input", "output", "cacheRead", "cacheWrite"):
            total[key] += used.get(key, 0)
        # A reply saved without its price costs what the model's rates say.
        priced = sum(used.get(key, 0) * rate for key, rate in RATES.items()) / 1e6
        total["cost"] += (used.get("cost") or {}).get("total", priced)
    parts = []
    for mark, key in (("↑", "input"), ("↓", "output"), ("R", "cacheRead"), ("W", "cacheWrite")):
        if total[key]:
            parts.append(mark + pi_tokens(total[key]))
    return " ".join(parts), f"${total['cost']:.3f}", total


def main():
    binary = sys.argv[1]
    scratch = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/agent-tuiview")
    home, project = scratch / "home", scratch / "home" / "proj"
    shutil.rmtree(home, ignore_errors=True)
    project.mkdir(parents=True)
    (project / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (project / "dot.png").write_bytes(base64.b64decode(DOT))
    (project / ".git").mkdir()
    (project / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    agent = home / ".bloodpie" / "agent"
    agent.mkdir(parents=True)
    (agent / "models.json").write_text(json.dumps({"providers": {"fake": {
        "baseUrl": f"http://127.0.0.1:{server.server_port}/v1", "api": "openai-completions", "apiKey": "k",
        "models": [{"id": "m-1", "reasoning": True, "contextWindow": 200000, "input": ["text", "image"],
                    "cost": RATES}]}}}))
    (agent / "settings.json").write_text(json.dumps({
        "defaultProvider": "fake", "defaultModel": "m-1", "defaultProjectTrust": "trusted",
        "defaultTools": ["read", "bash", "edit", "write", "grep", "find", "ls"]}))
    sessions = agent / "sessions"

    app = App(binary, home, project)
    try:
        start = app.wait("m-1")
        print("== start ==")
        print(show(start))
        assert "~/proj (main)" in start, "the footer names the folder and its branch"
        # The window is wide enough that nothing is summarised in the middle of the script.
        assert "0.0%/200k (auto)" in start, "an empty context is 0.0% of the window"
        assert "◆ bloodpie v0.1.0" in start and "escape interrupt · ctrl+c/ctrl+d clear/exit · / commands · ! bash · ctrl+o more" in start
        assert "Press ctrl+o to show full startup help and loaded resources." in start

        app.send("tools please\r")
        text = app.wait("ship it", timeout=60)
        text = app.wait("fixed", timeout=10)
        print("== after a turn with tools ==")
        print(show(text))
        # Each tool's row as Pi writes it.
        assert "$ printf 'out-%s\\n' 1 2 3 4 5 6 7 8 9 (timeout 20s)" in text
        assert "... (4 earlier lines, ctrl+o to expand)" in text and "out-9" in text and "out-4" not in text
        assert re.search(r"Took \d+\.\ds", text), "a command says how long it took"
        assert "read calc.py:1-2" in text
        assert "edit calc.py" in text and "-2     return a - b" in text and "+2     return a + b" in text
        assert "write notes.md" in text and "note line 10" in text and "note line 11" not in text
        assert "... (2 more lines, 12 total, ctrl+o to expand)" in text
        assert "grep /return/ in . (*.py)" in text
        assert re.search(r"^\s*ls \.$", text, re.M), "ls names the folder it lists"
        assert "read missing.py" in text
        # The reply's Markdown.
        assert "All done. Here is what changed:" in text
        assert "**" not in text and "~~" not in text, "bold and strike marks are styled, not shown"
        assert "1. The adder now adds; it used to subtract." in text and "2. Notes are in notes.md." in text
        assert re.search(r"^\s+- a nested point that is long enough", text, re.M), "a nested list hangs under its item"
        assert "- [x] tests pass" in text and "- [ ] ship it" in text
        assert "┌" in text and re.search(r"│ file\s+│ change\s+│", text) and re.search(r"│ calc.py\s+│ - became \+\s+│", text)
        assert "```python" in text and "return a + b  # fixed" in text
        assert re.search(r"^\s*tools please\s*$", text, re.M), "what the user wrote has no mark before it"
        assert "◆ bloodpie v0.1.0" in text, "the header stays above the conversation"
        # The footer's sums are those of every reply the file holds.
        counts, cost, total = footer_from_file(sessions)
        assert total["output"] == 700, total
        assert counts in text, (counts, show(text))
        assert cost in text, (cost, show(text))

        # Ctrl+O opens every row.
        app.send(b"\x0f")
        opened = app.wait("out-1", timeout=10)
        assert "earlier lines" not in opened and "note line 12" in opened
        assert "def add(a, b):" in opened, "an opened read shows the file"
        app.send(b"\x0f")
        app.wait("earlier lines", timeout=10)

        app.send("again\r")
        text = app.wait("echo: again", timeout=30)
        counts, cost, total = footer_from_file(sessions)
        assert total["output"] == 705, total
        assert counts in text and cost in text, (counts, cost, show(text))

        app.send("/session\r")
        info = app.wait("Session Info", timeout=10)
        assert "Tools: 7 calls, 7 results" in info, show(info)
        print("== /session ==")
        print(show(info))
        assert app.quit() == 0

        # The same session, opened again: the same rows and the same sums.
        app = App(binary, home, project, ["-c"])
        again = app.wait("echo: again", timeout=30)
        print("== reopened ==")
        print(show(again))
        assert counts in again and cost in again, (counts, cost, show(again))
        assert "edit calc.py" in again and "+2     return a + b" in again
        assert "read calc.py:1-2" in again
        assert app.quit() == 0

        # A terminal that draws pictures with Kitty's protocol is sent the
        # picture a call returned, into the room under the call's row.
        app = App(binary, home, project, ["-c"], env={"BLOODPIE_IMAGE_PROTOCOL": "kitty"})
        app.wait("echo: again", timeout=30)
        app.send("picture please\r")
        app.wait("seen it", timeout=30)
        app.pump(1.5)
        seen = app.screen.text()
        print("== picture ==")
        print(show(seen))
        kitty = [p for p in app.screen.pictures if p[0] == "kitty"]
        assert kitty, "Kitty was sent no picture"
        uploads = [b for _, _, _, b in kitty if b.startswith("Ga=T,f=100,q=2,C=1,c=")]
        assert uploads, kitty
        uploaded_id = re.search(r",i=(\d+)", uploads[-1].split(";", 1)[0])
        assert uploaded_id, uploads[-1][:120]
        _, row, column, body = kitty[-1]
        assert body == uploads[-1] or (
            body.startswith("Ga=p,") and f",i={uploaded_id.group(1)}," in body
        ), body
        lines = seen.split("\n")
        header = max(i for i, line in enumerate(lines) if "read dot.png" in line)
        assert row == header + 1 and column == 1, (row, column, header)
        assert "[Image:" not in seen, "a picture that is drawn is not named as well"

        # A command that is still running shows what it has printed so far, and for how long it has run.
        app.send("slow please\r")
        running = app.wait("early", timeout=30)
        print("== a running command ==")
        print(show(running))
        assert "late" not in running.replace("la-te", ""), "the second word is printed only later"
        assert re.search(r"Elapsed \d+\.\ds", running), "a running command says how long it has run"
        done = app.wait("slow done", timeout=30)
        assert "late" in done.replace("la-te", "") and re.search(r"Took \d+\.\ds", done)
        assert app.quit() == 0

        # iTerm2's way, in a session opened again: the picture comes from the file.
        app = App(binary, home, project, ["-c"], env={"BLOODPIE_IMAGE_PROTOCOL": "iterm2"})
        app.wait("seen it", timeout=30)
        app.pump(1.5)
        inline = [p for p in app.screen.pictures if p[0] == "iterm2"]
        assert inline and inline[-1][3].startswith("1337;File=inline=1;size="), inline
        assert not [p for p in app.screen.pictures if p[0] == "kitty"]
        assert app.quit() == 0

        # A terminal that draws none: the opened row names the picture.
        app = App(binary, home, project, ["-c"])
        app.wait("seen it", timeout=30)
        app.send(b"\x0f")
        named = app.wait("[Image: [image/png] 1x1]", timeout=10)
        assert not app.screen.pictures, app.screen.pictures
        assert app.quit() == 0
        app = None
        print("ok")
    finally:
        if app is not None and app.proc.poll() is None:
            print("== last screen ==")
            print(show(app.screen.text()))
            app.proc.kill()
            app.proc.wait()


if __name__ == "__main__":
    main()
