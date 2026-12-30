"""Test isolated login and first-token rendering without real credentials."""
import fcntl
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import pty
import select
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
from urllib.parse import parse_qs, urlencode, urlparse

KEY = "sk-ant-dummy-integration-test"
finish = threading.Event()


class Provider(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def chunk(self, data):
        self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
        self.wfile.flush()

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["content-length"])))
        assert self.path == "/v1/messages"
        assert self.headers.get("x-api-key") == KEY
        assert request["stream"] is True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        self.chunk(b'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"FIRST-PART"}}\n\n')
        assert finish.wait(12), "The UI never showed the first delta"
        self.chunk(b'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":" LAST-PART"}}\n\ndata: {"type":"message_stop"}\n\n')

        self.chunk(b"")


def run(binary, home, provider):
    root = home / ".bloodpie/agent"
    root.mkdir(parents=True)
    auth = root / "auth.json"
    other = {"opaque": {"keep": [1, "two"]}, "version": 1}
    auth.write_text(json.dumps(other, indent=2) + "\n")
    # C-96 (Pi #auth-storage): rewriting an existing auth.json preserves its mode.
    initial_auth_mode = auth.stat().st_mode & 0o777
    catalog = {"models": [{"id": "local-test", "name": "Local", "provider": "fixture",
                           "api": "anthropic-messages", "base_url": f"http://127.0.0.1:{provider.server_port}"}]}
    (root / "catalog.json").write_text(json.dumps(catalog))
    for opener in ["xdg-open", "open"]:
        script = home / opener
        script.write_text('#!/bin/sh\nprintf "%s" "$1" > "$HOME/url"\n')
        script.chmod(0o700)
    env = dict(HOME=str(home), PWD=str(home), PATH=str(home), TERM="xterm-256color")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
    proc = subprocess.Popen([binary], cwd=home, env=env, stdin=slave,
                            stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)
    capture = bytearray()

    def expect(marker):
        start = len(capture)
        deadline = time.monotonic() + 8
        while marker not in capture[start:]:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([master], [], [], left)[0]:
                raise AssertionError((marker, capture[-550:]))
            capture.extend(os.read(master, 65536))
        assert KEY.encode() not in capture

    # The empty composer's hint. The app draws its cursor over the first letter,
    # so that letter arrives wrapped in colour codes of its own.
    EMPTY_COMPOSER = b"essage or /command"
    try:
        expect(b"Enter sends")
        os.write(master, b"/login\r")
        expect(b"Sign in with an API key")
        os.write(master, b"\x1b[B\r")
        expect(b"Connect provider")
        os.write(master, b"anthropic\r")
        expect(b"Enter save")
        os.write(master, b"\x1b[200~" + KEY.encode() + b"\n\x1b[201~")
        expect(b"Pasted")
        os.write(master, b"\r")
        expect(b"Saved anthropic")
        assert (auth.stat().st_mode & 0o777) == (initial_auth_mode | 0o600)
        saved = json.loads(auth.read_text())
        assert saved["anthropic"]["key"] == KEY and saved["opaque"] == other["opaque"]
        os.write(master, b"/login openai\r")
        expect(b"Sign in with an API key")
        os.write(master, b"\x1b[B\r")
        expect(b"Enter save")
        os.write(master, b"\x1b[200~dummy with spaces\x1b[201~")
        expect(b"without spaces")
        os.write(master, b"\x03")
        expect(EMPTY_COMPOSER)
        assert json.loads(auth.read_text()) == saved
        os.write(master, b"/login fixture\r")
        expect(b"Enter save")
        os.write(master, KEY.encode() + b"\r")
        expect(b"using local-test")
        os.write(master, b"hello\r")
        expect(b"FIRST-PART")
        finish.set()
        expect(b"LAST-PART")
        if EMPTY_COMPOSER not in capture[capture.index(b"LAST-PART"):]:
            expect(EMPTY_COMPOSER)
        # Use a fake browser and cancel at the local callback. No token exchange.
        with socket.socket() as check:
            check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            check.bind(("127.0.0.1", 1455))
        os.write(master, b"/login openai-codex\r")
        expect(b"Browser login (default)")
        os.write(master, b"\r")
        expect(b"Waiting for authorization")
        for _ in range(50):
            if (home / "url").exists():
                break
            time.sleep(.05)
        url = urlparse((home / "url").read_text())
        query = parse_qs(url.query)
        assert url.hostname == "auth.openai.com"
        assert query["redirect_uri"] == ["http://localhost:1455/auth/callback"]
        assert query["code_challenge_method"] == ["S256"]
        conn = http.client.HTTPConnection("127.0.0.1", 1455, timeout=4)
        conn.request("GET", "/auth/callback?" + urlencode({"error": "access_denied", "state": query["state"][0]}))
        assert conn.getresponse().status == 400
        conn.close()
        expect(b"authorization failed: access_denied")
        os.write(master, b"\x04")
        assert proc.wait(timeout=5) == 0
    finally:
        finish.set()
        os.close(master)
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    for session in (root / "sessions").rglob("*.jsonl"):
        assert KEY not in session.read_text()

    def cli(*args, key=""):
        return subprocess.run([binary, "auth", *args], cwd=home,
                              env=dict(env, BLOODPIE_API_KEY=key), timeout=8)
    assert cli("login", "anthropic", "--api-key", key="replacement").returncode == 0
    assert json.loads(auth.read_text())["anthropic"]["key"] == "replacement"
    assert cli("logout", "anthropic").returncode == 0
    assert cli("logout", "fixture").returncode == 0
    assert json.loads(auth.read_text()) == other
    auth.write_text("{broken")
    assert cli("login", "anthropic", "--api-key", key="test").returncode != 0
    assert auth.read_text() == "{broken"


if __name__ == "__main__":
    binary = Path(sys.argv[1] if len(sys.argv) > 1 else "./bloodpie").resolve()
    with tempfile.TemporaryDirectory() as home, ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        run(binary, Path(home), server)
    print("Passed key entry, streaming, callback denial, rotation and logout")
