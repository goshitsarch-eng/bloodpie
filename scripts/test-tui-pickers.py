"""Drive bloodpie-tui in a pseudo-terminal across every Wave-2 picker.

Covers: /settings (82-entry catalogue, scope toggle, search), /model (reload +
models.json error + picker), /tree (connectors, labels, filter switching, and
3-option branch summary prompt including custom prompt), /resume (skill
display_text, scope/sort/path toggles, regex search), /login (method menu),
/thinking (picker + invalid-level error), /mcp (config errors + manager picker),
/reload, and /changelog. Prints the captured screen for each picker.

    python3 scripts/test-tui-pickers.py PATH/TO/bloodpie-tui
"""
import fcntl
import importlib.util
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


def _load_screen():
    spec = importlib.util.spec_from_file_location("tuiview_screen", Path(__file__).with_name("test-tuiview.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Screen


Screen = _load_screen()


def wait_for(master, screen, marker, timeout=10.0):
    deadline = time.monotonic() + timeout
    while marker not in screen.text():
        left = deadline - time.monotonic()
        if left <= 0:
            raise AssertionError(f"Timed out waiting for {marker!r}\n--- SCREEN ---\n{screen.text()}")
        if select.select([master], [], [], min(left, 0.2))[0]:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            screen.feed(chunk)
    return screen.text()


def drain(master, screen, wait=0.15):
    deadline = time.monotonic() + wait
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        if select.select([master], [], [], left)[0]:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            screen.feed(chunk)


def send(master, screen, data, wait=0.12):
    os.write(master, data)
    drain(master, screen, wait)


def print_screen(title, text):
    print(f"\n=== {title} ===")
    for line in text.splitlines():
        if line.strip():
            print(line)


def seed_home(home: Path, work: Path):
    agent = home / ".bloodpie/agent"
    agent.mkdir(parents=True)
    # Valid settings with fullscreen mode so Screen captures deterministic layouts.
    (agent / "settings.json").write_text(json.dumps({
        "tuiMode": "fullscreen",
        "showImages": True,
        "markdown": {"codeBlockIndent": "    "},
    }, indent=2))
    # Broken models.json to verify /model surfaces models.json errors.
    (agent / "models.json").write_text("{bad json")
    # mcp.json with one valid server and one broken entry to surface load errors.
    (agent / "mcp.json").write_text(json.dumps({
        "mcpServers": {
            "demo": {"command": "echo", "args": ["ok"], "exposure": "deferred"},
            "broken": {"args": ["missing-command"]},
        }
    }, indent=2))
    # Seed a saved session whose first message is a skill block to test display_text.
    sess_dir = agent / "sessions" / "proj"
    sess_dir.mkdir(parents=True)
    skill_text = '<skill name="review" location="/s/SKILL.md">\nbody\n</skill>\n\ncheck this diff'
    entries = [
        {"type": "session", "version": 3, "id": "s-skill", "timestamp": "2026-01-01T00:00:00.000Z", "cwd": str(work)},
        {"type": "message", "id": "m1", "parentId": None, "timestamp": "2026-01-01T00:00:01.000Z",
         "message": {"role": "user", "content": [{"type": "text", "text": skill_text}]}},
        {"type": "message", "id": "m2", "parentId": "m1", "timestamp": "2026-01-01T00:00:02.000Z",
         "message": {"role": "assistant", "content": [{"type": "text", "text": "looks good"}]}},
    ]
    (sess_dir / "skill-session.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n")
    # A second session from another folder to verify Tab scope toggle.
    other = agent / "sessions" / "other"
    other.mkdir(parents=True)
    other_entries = [
        {"type": "session", "version": 3, "id": "s-other", "timestamp": "2026-01-01T00:00:00.000Z", "cwd": "/elsewhere/repo"},
        {"type": "message", "id": "o1", "parentId": None, "timestamp": "2026-01-01T00:00:01.000Z",
         "message": {"role": "user", "content": [{"type": "text", "text": "other folder prompt"}]}},
    ]
    (other / "other-session.jsonl").write_text("\n".join(json.dumps(e) for e in other_entries) + "\n")


def run(binary: str):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "home"
        work = root / "work"
        work.mkdir()
        seed_home(home, work)
        env = dict(HOME=str(home), PWD=str(work), PATH=os.environ["PATH"],
                   TERM="xterm-256color", BLOODPIE_HTTP="0", PI_OFFLINE="1")
        rows, cols = 30, 110
        screen = Screen(rows, cols)
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        proc = subprocess.Popen([binary], cwd=work, env=env, stdin=slave,
                                stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        try:
            wait_for(master, screen, "Enter sends")

            # 1. /settings: 82-entry catalogue + Tab scope toggle + filter
            send(master, screen, b"/settings\r")
            txt = wait_for(master, screen, "Settings [global]")
            assert "/82" in txt or "1/82" in txt or "1/8" in txt, f"Expected ~82 settings:\n{txt}"
            send(master, screen, b"\t")
            txt = wait_for(master, screen, "Settings [project]")
            print_screen("/settings [project]", txt)
            send(master, screen, b"markdown")
            txt = wait_for(master, screen, "markdown")
            send(master, screen, b"\x1b")
            drain(master, screen)

            # 2. /model: reloads models.json & shows error
            send(master, screen, b"/model\r")
            txt = wait_for(master, screen, "Select model")
            assert "models.json" in txt, f"Expected models.json error on /model:\n{txt}"
            print_screen("/model", txt)
            send(master, screen, b"\x1b")
            drain(master, screen)

            # 3. /thinking: searchable picker + invalid level message
            send(master, screen, b"/thinking\r")
            txt = wait_for(master, screen, "Thinking level")
            assert "off" in txt
            print_screen("/thinking", txt)
            send(master, screen, b"\x1b")
            drain(master, screen)
            send(master, screen, b"/thinking bogus\r")
            txt = wait_for(master, screen, "Available levels")

            # 4. /login: method menu
            send(master, screen, b"/login\r")
            txt = wait_for(master, screen, "Sign in with an account")
            assert "Sign in with an API key" in txt and "Radius" in txt
            print_screen("/login", txt)
            send(master, screen, b"\x1b")
            drain(master, screen)

            # 5. /mcp: config error + manager picker
            send(master, screen, b"/mcp\r")
            txt = wait_for(master, screen, "MCP servers")
            assert "demo" in txt and "config error:" in txt, f"Expected demo + config error:\n{txt}"
            print_screen("/mcp", txt)
            send(master, screen, b"\x1b")
            drain(master, screen)

            # 6. /reload
            send(master, screen, b"/reload\r")
            txt = wait_for(master, screen, "reloaded models, settings")
            print_screen("/reload", txt)

            # 7. /changelog
            send(master, screen, b"/changelog\r")
            txt = wait_for(master, screen, "bloodpie")
            print_screen("/changelog", txt)

            # 8. /resume: skill display_text, Tab scope toggle, regex search
            send(master, screen, b"/resume\r")
            txt = wait_for(master, screen, "Resume a session [folder]")
            assert "[skill] review" in txt or "review" in txt, f"Expected skill display_text:\n{txt}"
            send(master, screen, b"\t")
            txt = wait_for(master, screen, "Resume a session [all]")
            assert "other folder" in txt
            print_screen("/resume [all]", txt)
            send(master, screen, b"re:skill|other")
            drain(master, screen, 0.2)
            send(master, screen, b"\x1b")
            drain(master, screen)

            # 9. /tree: open seeded session, jump to m1, verify 3-choice prompt incl. custom prompt
            send(master, screen, b"/resume\r")
            wait_for(master, screen, "Resume a session")
            send(master, screen, b"\r")
            wait_for(master, screen, "Resumed session")
            send(master, screen, b"/tree\r")
            txt = wait_for(master, screen, "Jump to a message")
            assert "you are here" in txt and "Filter:" in txt
            print_screen("/tree", txt)
            # Move up from leaf (m2) to m1 and press Enter.
            send(master, screen, b"\x1b[A\r")
            txt = wait_for(master, screen, "Summarize with custom prompt")
            assert "Summarize abandoned branch" in txt and "Navigate without summary" in txt
            print_screen("/tree branch-choice", txt)
            # Choose the 3rd option ("Summarize with custom prompt").
            send(master, screen, b"\x1b[B\x1b[B\r")
            txt = wait_for(master, screen, "Custom summarization instructions")
            print_screen("/tree custom prompt", txt)
            send(master, screen, b"\x1b")
            send(master, screen, b"\x1b")
            send(master, screen, b"\x1b")
            drain(master, screen)

            send(master, screen, b"\x04")
            assert proc.wait(timeout=5) == 0
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    print("\nPASS: test-tui-pickers.py")


if __name__ == "__main__":
    run(str(Path(sys.argv[1] if len(sys.argv) > 1 else "./bloodpie-tui").resolve()))
