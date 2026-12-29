"""Exercise the real interactive binary with an isolated offline session on a PTY."""
import fcntl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time


def load_term():
    spec = importlib.util.spec_from_file_location("test_screen", Path(__file__).with_name("test-screen.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Term


def wait_for(fd, marker, timeout=15, term=None):
    output = bytearray()
    deadline = time.monotonic() + timeout
    while marker not in output:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            raise AssertionError((marker, output[-500:]))
        chunk = os.read(fd, 65536)
        if term is not None:
            term.feed(chunk)
        output.extend(chunk)
    return output


def wait_for_screen(fd, term, marker, timeout=15):
    deadline = time.monotonic() + timeout
    while True:
        screen = "\n".join(term.screen_lines())
        if marker in screen:
            return screen
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            raise AssertionError((marker, screen))
        term.feed(os.read(fd, 65536))


def wait_exit(fd, proc, timeout=10):
    # A terminal keeps reading: at exit the app prints the conversation into
    # the terminal's history, which would block on a full pseudo-terminal.
    deadline = time.monotonic() + timeout
    while proc.poll() is None and time.monotonic() < deadline:
        if select.select([fd], [], [], .05)[0]:
            try:
                os.read(fd, 65536)
            except OSError:
                break
    return proc.wait(timeout=5)


def mouse_tracking_enabled(data):
    # DECSET can enable several modes in one escape sequence. 1006 alone
    # selects the reporting format, not whether the terminal intercepts clicks.
    modes = set()
    for params, op in re.findall(rb'\x1b\[\?([0-9;]+)([hl])', data):
        for mode in params.split(b';'):
            if op == b'h':
                modes.add(mode)
            else:
                modes.discard(mode)
    return bool(modes & {b'9', b'1000', b'1002', b'1003'})


def wait_for_reply(fd, sessions, suffix, term=None):
    # A terminal diff can paint one reply in several disjoint writes.
    # Wait for the persisted turn while continuing to drain the PTY.
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if select.select([fd], [], [], .01)[0]:
            chunk = os.read(fd, 65536)
            if term is not None:
                term.feed(chunk)
        for path in sessions.glob("*/*.jsonl"):
            with path.open("rb") as file:
                file.seek(max(0, os.fstat(file.fileno()).st_size - 4096))
                if suffix in file.read():
                    return
    raise AssertionError(f"Missing saved response ending in {suffix!r}")


def compact_when_idle(fd):
    # The reply is saved a moment before the turn is marked finished. /compact
    # typed in that moment is not refused: as in Pi it stops what is still
    # running and compacts once that has reported back, so one send is enough.
    os.write(fd, b"/compact\r")
    # Pi's box for a compaction.
    wait_for(fd, b"[compaction]")


def run(binary, home, count, track_mouse=False):
    settings = Path(home, ".bloodpie/agent/settings.json")
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"compaction": {"keepRecentTokens": 40}}))
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 16, 72, 0, 0))
    env = dict(HOME=home, PWD=home, PATH=os.environ["PATH"], TERM="xterm-256color",
               BLOODPIE_HTTP="0", PI_OFFLINE="1")
    # Fullscreen takes the mouse by default, as Pi does; BLOODPIE_MOUSE=0
    # leaves it to the terminal.
    if not track_mouse:
        env['BLOODPIE_MOUSE'] = '0'
    proc = subprocess.Popen([binary], cwd=home, env=env, stdin=slave, stdout=slave,
                            stderr=slave, start_new_session=True)
    os.close(slave)
    try:
        term = load_term()(16, 72)
        sessions = settings.parent / "sessions"
        startup = wait_for(master, b"Enter sends", term=term)
        assert mouse_tracking_enabled(startup) == track_mouse, 'unexpected terminal mouse capture'
        if track_mouse:
            os.write(master, b"\x04")
            assert wait_exit(master, proc) == 0
            return
        # Exceed the 64-message inbox in one turn, then submit another prompt.
        os.write(master, b"\x1b[200~" + b"word " * 500 + b"end-of-stream\x1b[201~\r")
        wait_for_reply(master, sessions, b'end-of-stream"', term=term)
        os.write(master, b"question after stream\r")
        wait_for_reply(master, sessions, b'faux(faux-1): question after stream"', term=term)
        for i in range(count):
            os.write(master, f"question {i}\r".encode())
            wait_for_reply(master, sessions, f'faux(faux-1): question {i}"'.encode(), term=term)
        os.write(master, b"\x1b[5~")
        wait_for_screen(master, term, "↓")
        os.write(master, b"\x1b[6~")
        # Back at the end, the last reply is on screen again (check rendered
        # screen, not raw bytes, because differential redraws update in place).
        wait_for_screen(master, term, f"question {count - 1}")
        compact_when_idle(master)
        os.write(master, b"after checkpoint\r")
        wait_for_reply(master, sessions, b'faux(faux-1): after checkpoint"')
        path, = Path(home, ".bloodpie/agent/sessions").glob("*/*.jsonl")
        assert path.stat().st_mode & 0o777 == 0o600
        entries = [json.loads(line) for line in path.read_text().splitlines()]
        replies = [e["message"] for e in entries if e.get("message", {}).get("role") == "assistant"]
        assert any(e["type"] == "compaction" for e in entries)
        assert len(replies) == count + 3
        assert replies[0]["content"][0]["text"].endswith("end-of-stream")
        assert [r["content"][0]["text"] for r in replies[2:-1]] == [
            f"faux(faux-1): question {i}" for i in range(count)]
        assert replies[-1]["content"][0]["text"].endswith("after checkpoint")
        # Force branch creation to fail even under root. Restore the original
        # directory before asking the UI to recover the full chat into a clone.
        original = path.read_bytes()
        os.write(master, b"/tree\r")
        wait_for_screen(master, term, "Jump to a message")
        # Filter on a short message that fits inside /tree's 44-char row preview
        # (the 500-word end-of-stream prompt is truncated before its tail).
        os.write(master, b"question after")
        wait_for_screen(master, term, "question after stream")
        os.write(master, b"\r")
        wait_for_screen(master, term, "Summarize abandoned")
        hidden = sessions.with_name("paused-sessions")
        sessions.rename(hidden)
        try:
            sessions.touch()
            os.write(master, b"\r")
            wait_for(master, b"Branch could not be saved")
        finally:
            sessions.unlink(missing_ok=True)
            hidden.rename(sessions)
        os.write(master, b"/clone\r")
        wait_for(master, b"cloned session:")
        assert path.read_bytes() == original
        copy, = (p for p in sessions.glob("*/*.jsonl") if p != path)
        assert 'faux(faux-1): after checkpoint' in copy.read_text()
        # `!command` runs in the shell, not the model; a prompt typed while it
        # runs waits its turn. The arithmetic proves a shell produced the text.
        os.write(master, b"!sleep 1; echo shell-$((40+2))\r")
        os.write(master, b"queued behind the command\r")
        copies = lambda: [line for p in sessions.glob("*/*.jsonl") for line in p.read_text().splitlines()]
        wait_for_reply(master, sessions, b'faux(faux-1): queued behind the command"')
        ran = [json.loads(line)["message"] for line in copies() if '"bashExecution"' in line]
        assert [m["output"].strip() for m in ran] == ["shell-42"], ran
        assert not any('faux(faux-1): !sleep' in line for line in copies())
        # Escape stops a running command instead of waiting it out.
        # The length is this run's own, so the search below cannot find
        # another run of this test on the same machine.
        nap = f"41.{os.getpid():07d}"
        os.write(master, f"!sleep {nap}; echo outlived-escape\r".encode())
        for _ in range(100):
            if select.select([master], [], [], .01)[0]:
                os.read(master, 65536)
        os.write(master, b"\x1b")
        # Pi's mark for a command that was stopped: "(cancelled)" under what it printed.
        wait_for_reply(master, sessions, b'(cancelled)')
        # The programs the shell started go with it.
        left = subprocess.run(["pgrep", "-f", "sleep " + nap.replace(".", "[.]")], capture_output=True, text=True).stdout.split()
        assert not left, f"still running after Escape: {left}"
        os.write(master, b"after escape\r")
        wait_for_reply(master, sessions, b'faux(faux-1): after escape"')
        os.write(master, b"\x04")
        assert wait_exit(master, proc) == 0
    finally:
        os.close(master)
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def stalled_request(binary, home):
    """Esc must end a request to a server that has stopped sending."""
    requests = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            requests.append(1)
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("connection", "close")
            self.end_headers()
            first = len(requests) == 1
            text = "STARTED" if first else "SECOND-REPLY"
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"%s"}}]}\n\n' % text.encode())
            self.wfile.flush()
            if first:
                time.sleep(60)
            else:
                self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    agent = Path(home, ".bloodpie/agent")
    agent.mkdir(parents=True)
    (agent / "models.json").write_text(json.dumps({"providers": {"stall": {
        "baseUrl": f"http://127.0.0.1:{server.server_port}/v1", "api": "openai-completions",
        "apiKey": "k", "models": [{"id": "m"}]}}}))
    (agent / "settings.json").write_text(json.dumps({"defaultProvider": "stall", "defaultModel": "m"}))
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 16, 72, 0, 0))
    env = dict(HOME=home, PWD=home, PATH=os.environ["PATH"], TERM="xterm-256color", PI_OFFLINE="1")
    proc = subprocess.Popen([binary], cwd=home, env=env, stdin=slave, stdout=slave,
                            stderr=slave, start_new_session=True)
    os.close(slave)
    try:
        wait_for(master, b"Enter sends")
        os.write(master, b"first\r")
        wait_for(master, b"STARTED")
        os.write(master, b"\x1b")
        # Pi's words for a reply the user stopped.
        wait_for(master, b"Operation aborted", timeout=5)
        os.write(master, b"again\r")
        wait_for(master, b"SECOND-REPLY", timeout=8)
        assert len(requests) == 2, f"the stopped request was retried: {len(requests)} requests"
        os.write(master, b"\x04")
        assert wait_exit(master, proc) == 0
    finally:
        os.close(master)
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        server.shutdown()


def continued_session(binary, home):
    """-c reopens what the terminal app wrote, in the same file under the same header."""
    env = dict(HOME=home, PWD=home, PATH=os.environ["PATH"], TERM="xterm-256color",
               BLOODPIE_HTTP="0", PI_OFFLINE="1")

    def turn(flags, prompt, shown):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        proc = subprocess.Popen([binary, *flags], cwd=home, env=env, stdin=slave, stdout=slave,
                                stderr=slave, start_new_session=True)
        os.close(slave)
        try:
            screen = wait_for(master, shown)
            os.write(master, prompt.encode() + b"\r")
            wait_for_reply(master, Path(home, ".bloodpie/agent/sessions"),
                           f'faux(faux-1): {prompt}"'.encode())
            os.write(master, b"\x04")
            assert wait_exit(master, proc) == 0
            return screen
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    turn((), "first words", b"Enter sends")
    path, = Path(home, ".bloodpie/agent/sessions").glob("*/*.jsonl")
    header = path.read_text().splitlines()[0]
    assert json.loads(header)["cwd"] == home, header
    # Records the terminal app does not show, such as labels, must survive it.
    # As Pi writes it: a label hangs off the entry before it, and names its target.
    last = json.loads(path.read_text().splitlines()[-1])["id"]
    label = json.dumps({"type": "label", "id": "keep-me", "parentId": last, "targetId": "1",
                        "label": "bookmark", "timestamp": "2026-01-01T00:00:00.000Z"})
    with path.open("a") as file:
        file.write(label + "\n")
    before = path.read_text()
    turn(("-c",), "second words", b"resumed 2 messages")
    assert list(Path(home, ".bloodpie/agent/sessions").glob("*/*.jsonl")) == [path]
    saved = path.read_text()
    assert saved.startswith(before), "continuing rewrote records already saved"
    assert "second words" in saved and label in saved


if __name__ == "__main__":
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    if count < 20:
        sys.exit("Use at least 20 prompts to exercise paging and compaction.")
    binary = Path(sys.argv[1] if len(sys.argv) > 1 else "./bloodpie").resolve()
    with tempfile.TemporaryDirectory() as home:
        run(binary, home, count)
    with tempfile.TemporaryDirectory() as home:
        run(binary, home, count, track_mouse=True)
    with tempfile.TemporaryDirectory() as home:
        stalled_request(binary, home)
    with tempfile.TemporaryDirectory() as home:
        continued_session(binary, str(Path(home).resolve()))
    print(f"Passed {count + 3} offline turns, paging, compaction, exit and session persistence")
