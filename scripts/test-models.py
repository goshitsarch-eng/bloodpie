"""Offline regression checks against the full catalog, including nested gateway IDs."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time


def picker(binary, home, env):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 120, 0, 0))
    proc = subprocess.Popen([binary], cwd=home, env=env, stdin=slave,
                            stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)

    def wait(marker):
        data = bytearray()
        end = time.monotonic() + 12
        while marker not in data:
            left = end - time.monotonic()
            if left <= 0 or not select.select([master], [], [], left)[0]:
                raise AssertionError((marker, data[-360:]))
            data.extend(os.read(master, 65536))

    try:
        wait(b"Enter sends")
        for command, key in [(b"/mode", b"openai/gpt-5.4"),
                             (b"/mo", b"vercel-ai-gateway/openai/gpt-5.4"),
                             (b"/model", b"openrouter/openai/gpt-5.4")]:
            os.write(master, command + b"\r")
            wait(b"Select model")
            os.write(master, b"\x1b[200~" + key + b"\x1b[201~\r")
            # status_note replaces the previous "model: ..." line in place, so
            # differential redraws only emit the changed model suffix.
            wait(key)
        os.write(master, b"\x04")
        assert proc.wait(timeout=5) == 0
    finally:
        os.close(master)
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def run(binary, catalog, home):
    root = home / ".bloodpie/agent"
    root.mkdir(parents=True)
    (root / "catalog.json").write_bytes(catalog.read_bytes())
    env = dict(HOME=str(home), PWD=str(home), PATH=os.environ["PATH"],
               TERM="xterm-256color", BLOODPIE_HTTP="0", PI_OFFLINE="1")
    models = json.loads(catalog.read_text())["models"]
    pairs = {(m["provider"], m["id"]) for m in models}
    names = {name for _, name in pairs}
    direct = {(p, m) for p, m in pairs if f"{p}/{m}" in names}
    aliases = {f"{p}/{m}" for p, m in direct}
    gateways = {(p, m) for p, m in pairs if m in aliases}
    assert ("openai", "gpt-5.4") in direct
    queries = []
    expected = []
    for provider, model in sorted(direct | gateways):
        queries.append({"type": "set_model", "model": f"{provider}/{model}"})
        queries.append({"type": "set_model", "provider": provider, "modelId": model})
        expected.extend([(provider, model)] * 2)
    queries.extend([{"type": "set_model"}, {"type": "set_model", "provider": "missing", "modelId": "gpt-5.4"}])
    result = subprocess.run([binary, "--mode", "rpc"], cwd=home, env=env,
                            input="".join(json.dumps(q) + "\n" for q in queries),
                            capture_output=True, check=True, text=True, timeout=60)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    for ev in events:
        if ev.get("type") != "response":
            assert ev.get("type") == "thinking_level_changed" and ev.get("level"), ev
    replies = [ev for ev in events if ev.get("type") == "response"]
    assert len(replies) == len(queries)
    for pair, reply in zip(expected, replies):
        assert reply["success"], (pair, reply)
        actual = reply["data"]
        assert (actual["provider"], actual["id"]) == pair, (pair, actual)
    assert not replies[-1]["success"] and not replies[-2]["success"]
    print(f"Passed {len(direct)} direct selections across {len({p for p, _ in direct})} providers and {len(gateways)} gateway selections in both RPC formats")

    for provider, model in [("openai", "gpt-5.4"), ("vercel-ai-gateway", "openai/gpt-5.4")]:
        result = subprocess.run([binary, "--provider", provider, "--model", model,
                                 "--mode", "json", "--no-session", "-p", "fixture"],
                                cwd=home, env=env, capture_output=True, text=True, check=True, timeout=12)
        messages = [json.loads(line).get("message", {}) for line in result.stdout.splitlines()]
        first = next(m for m in messages if isinstance(m, dict) and m.get("role") == "assistant")
        assert (first["provider"], first["model"]) == (provider, model), first
    picker(binary, home, env)
    print("Passed provider flags and real terminal model picker")


if __name__ == "__main__":
    binary = Path(sys.argv[1] if len(sys.argv) > 1 else "./bloodpie").resolve()
    catalog = Path(__file__).resolve().parents[1] / "catalog.json"
    with tempfile.TemporaryDirectory() as home:
        run(binary, catalog, Path(home))
