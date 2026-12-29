"""Type into the real terminal app on a pseudo-terminal and read its screen.

Covers what a person does at the keyboard: the queue of messages sent while
the agent works, key bindings from keybindings.json, the editor's keys as a
terminal without the Kitty protocol sends them, prompt history, paste, `@`
files, `!` commands, the external editor and suspend.

    python3 scripts/test-tui-input.py PATH/TO/bloodpie-tui [scenario ...]

Each scenario gets a fresh home folder and the built-in offline provider.
"""
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time


class Screen:
    """A small terminal: enough of VT100 to hold what the app draws as text."""

    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.grid = [[" "] * cols for _ in range(rows)]
        self.row = self.col = 0
        self.saved = (0, 0)
        self.top, self.bottom = 0, rows - 1
        self.pending = b""
        self.sent = []  # control sequences the app wrote, for checks on modes

    def text(self):
        return "\n".join("".join(line).rstrip() for line in self.grid)

    def _scroll_up(self, n=1):
        for _ in range(n):
            del self.grid[self.top]
            self.grid.insert(self.bottom, [" "] * self.cols)

    def _scroll_down(self, n=1):
        for _ in range(n):
            del self.grid[self.bottom]
            self.grid.insert(self.top, [" "] * self.cols)

    def _newline(self):
        if self.row == self.bottom:
            self._scroll_up()
        elif self.row < self.rows - 1:
            self.row += 1

    def _put(self, ch):
        if self.col >= self.cols:
            self.col = 0
            self._newline()
        self.grid[self.row][self.col] = ch
        self.col += 1

    def feed(self, data):
        data = self.pending + data
        self.pending = b""
        i, n = 0, len(data)
        while i < n:
            b = data[i]
            if b == 0x1b:
                end = self._escape(data, i)
                if end is None:  # the rest of the sequence has not arrived
                    self.pending = data[i:]
                    return
                i = end
            elif b == 0x0d:
                self.col = 0
                i += 1
            elif b == 0x0a:
                self._newline()
                i += 1
            elif b == 0x08:
                self.col = max(0, self.col - 1)
                i += 1
            elif b == 0x09:
                self.col = min(self.cols - 1, (self.col // 8 + 1) * 8)
                i += 1
            elif b < 0x20 or b == 0x7f:
                i += 1
            else:
                size = 1 if b < 0x80 else 2 if b < 0xe0 else 3 if b < 0xf0 else 4
                if i + size > n:
                    self.pending = data[i:]
                    return
                ch = data[i:i + size].decode("utf-8", "replace")
                # Marks that join the letter before them take no cell.
                if not (0x300 <= ord(ch[0]) <= 0x36f or ord(ch[0]) in (0x200d, 0xfe0f)):
                    self._put(ch)
                i += size

    def _escape(self, data, i):
        n = len(data)
        if i + 1 >= n:
            return None
        kind = data[i + 1]
        if kind == 0x5b:  # CSI
            j = i + 2
            while j < n and not 0x40 <= data[j] <= 0x7e:
                j += 1
            if j >= n:
                return None
            self._csi(data[i + 2:j].decode("ascii", "replace"), chr(data[j]))
            self.sent.append(data[i:j + 1])
            return j + 1
        if kind in (0x5d, 0x50, 0x5f, 0x5e):  # OSC, DCS, APC, PM: to BEL or ST
            j = i + 2
            while j < n:
                if data[j] == 0x07:
                    self.sent.append(data[i:j + 1])
                    return j + 1
                if data[j] == 0x1b and j + 1 < n and data[j + 1] == 0x5c:
                    self.sent.append(data[i:j + 2])
                    return j + 2
                j += 1
            return None
        if kind == 0x37:
            self.saved = (self.row, self.col)
        elif kind == 0x38:
            self.row, self.col = self.saved
        elif kind == 0x4d:  # reverse index
            if self.row == self.top:
                self._scroll_down()
            else:
                self.row = max(0, self.row - 1)
        elif kind in (0x28, 0x29):  # character set: one more byte
            return i + 3 if i + 2 < n else None
        return i + 2

    def _csi(self, params, final):
        private = params[:1] in ("?", ">", "<", "=")
        nums = [int(p) if p.isdigit() else 0 for p in re.split("[;:]", params.lstrip("?><="))] if params.lstrip("?><=") else []

        def arg(k, default=1):
            return nums[k] if len(nums) > k and nums[k] else default

        if private:
            if final in "hl" and params.startswith("?") and 1049 in nums:
                self.grid = [[" "] * self.cols for _ in range(self.rows)]
                self.row = self.col = 0
            return
        if final in "Hf":
            self.row = min(self.rows - 1, arg(0) - 1)
            self.col = min(self.cols - 1, arg(1) - 1)
        elif final == "A":
            self.row = max(0, self.row - arg(0))
        elif final == "B":
            self.row = min(self.rows - 1, self.row + arg(0))
        elif final == "C":
            self.col = min(self.cols - 1, self.col + arg(0))
        elif final == "D":
            self.col = max(0, self.col - arg(0))
        elif final == "E":
            self.row, self.col = min(self.rows - 1, self.row + arg(0)), 0
        elif final == "F":
            self.row, self.col = max(0, self.row - arg(0)), 0
        elif final == "G":
            self.col = min(self.cols - 1, arg(0) - 1)
        elif final == "d":
            self.row = min(self.rows - 1, arg(0) - 1)
        elif final == "J":
            mode = nums[0] if nums else 0
            if mode == 0:
                self._erase_line(self.col, self.cols)
                for r in range(self.row + 1, self.rows):
                    self.grid[r] = [" "] * self.cols
            elif mode == 1:
                self._erase_line(0, self.col + 1)
                for r in range(0, self.row):
                    self.grid[r] = [" "] * self.cols
            else:
                self.grid = [[" "] * self.cols for _ in range(self.rows)]
        elif final == "K":
            mode = nums[0] if nums else 0
            if mode == 0:
                self._erase_line(self.col, self.cols)
            elif mode == 1:
                self._erase_line(0, self.col + 1)
            else:
                self._erase_line(0, self.cols)
        elif final == "X":
            self._erase_line(self.col, min(self.cols, self.col + arg(0)))
        elif final == "P":
            line = self.grid[self.row]
            del line[self.col:self.col + arg(0)]
            line.extend([" "] * (self.cols - len(line)))
        elif final == "@":
            line = self.grid[self.row]
            for _ in range(arg(0)):
                line.insert(self.col, " ")
            del line[self.cols:]
        elif final == "L":
            for _ in range(arg(0)):
                if self.row <= self.bottom:
                    del self.grid[self.bottom]
                    self.grid.insert(self.row, [" "] * self.cols)
        elif final == "M":
            for _ in range(arg(0)):
                if self.row <= self.bottom:
                    del self.grid[self.row]
                    self.grid.insert(self.bottom, [" "] * self.cols)
        elif final == "S":
            self._scroll_up(arg(0))
        elif final == "T":
            self._scroll_down(arg(0))
        elif final == "r":
            self.top = arg(0) - 1
            self.bottom = (nums[1] if len(nums) > 1 and nums[1] else self.rows) - 1
            self.row = self.col = 0
        elif final == "s":
            self.saved = (self.row, self.col)
        elif final == "u" and not params:
            self.row, self.col = self.saved

    def _erase_line(self, start, end):
        for c in range(start, end):
            self.grid[self.row][c] = " "


class App:
    """The terminal app on a pseudo-terminal, with its screen kept as text."""

    def __init__(self, binary, home, rows=30, cols=100, env=None, argv=None, shell=False, cwd=None):
        self.home = home
        self.screen = Screen(rows, cols)
        self.raw = bytearray()
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        full = dict(HOME=home, PWD=cwd or home, PATH=os.environ["PATH"], TERM="xterm-256color",
                    BLOODPIE_HTTP="0", PI_OFFLINE="1")
        full.update(env or {})
        command = argv or [binary]
        if shell:
            # A shell with job control in front, as a person has: suspend needs one.
            command = ["bash", "--norc", "--noprofile", "-i"]
            full["PS1"] = "shell> "
        self.proc = subprocess.Popen(command, cwd=cwd or home, env=full, stdin=slave, stdout=slave,
                                     stderr=slave, start_new_session=True,
                                     preexec_fn=(lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0)) if shell else None)
        os.close(slave)
        self.fd = master

    def pump(self, seconds=0.05):
        deadline = time.monotonic() + seconds
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                return
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                return
            if not data:
                return
            self.raw.extend(data)
            self.screen.feed(data)

    def wait(self, text, timeout=15, gone=False):
        """Until `text` is on the screen (or, with `gone`, no longer on it)."""
        deadline = time.monotonic() + timeout
        while (text in self.screen.text()) == gone:
            if time.monotonic() > deadline:
                raise AssertionError(f"{'still' if gone else 'never'} on screen: {text!r}\n{self.screen.text()}")
            self.pump(0.05)
        return self.screen.text()

    def send(self, data, settle=0.15):
        os.write(self.fd, data if isinstance(data, bytes) else data.encode())
        self.pump(settle)

    def text(self):
        self.pump(0.05)
        return self.screen.text()

    def editor(self):
        """The rows inside the editor's box, the last box on the screen."""
        lines = self.text().split("\n")
        tops = [i for i, line in enumerate(lines) if line.lstrip().startswith("╭")]
        bottoms = [i for i, line in enumerate(lines) if line.lstrip().startswith("╰")]
        if not tops or not bottoms:
            return ""
        body = lines[tops[-1] + 1:bottoms[-1]]
        typed = "\n".join(line.strip().strip("│").strip() for line in body)
        # An empty editor shows a hint in place of text.
        return "" if typed.startswith(("Message or /command", "Steer the reply")) else typed

    def close(self, key=b"\x04"):
        os.write(self.fd, key)
        deadline = time.monotonic() + 5
        while self.proc.poll() is None and time.monotonic() < deadline:
            if select.select([self.fd], [], [], 0.05)[0]:
                try:
                    data = os.read(self.fd, 65536)
                except OSError:
                    break
                if not data:
                    break
                self.raw.extend(data)
                self.screen.feed(data)
        if self.proc.poll() is None:
            self.proc.kill()
        code = self.proc.wait(timeout=5)
        self.pump(0.2)  # what the app wrote on its way out
        os.close(self.fd)
        return code


def sessions(home):
    return list(Path(home, ".bloodpie/agent/sessions").glob("*/*.jsonl"))


def session_text(home):
    return "\n".join(path.read_text() for path in sessions(home))


def wait_saved(app, needle, timeout=15):
    deadline = time.monotonic() + timeout
    while needle not in session_text(app.home):
        if time.monotonic() > deadline:
            raise AssertionError(f"never saved: {needle!r}\n{app.screen.text()}")
        app.pump(0.05)


def agent_dir(home):
    path = Path(home, ".bloodpie/agent")
    path.mkdir(parents=True, exist_ok=True)
    return path


def queue(binary, home):
    """Enter steers while the agent works, Alt+Enter queues; both show, come back, and are sent."""
    app = App(binary, home)
    app.wait("Enter sends")
    # A tool call keeps the agent busy long enough to type.
    app.send("tool:bash sleep 3; echo slept\r")
    app.wait("Escape interrupt")
    app.send("look at the tests\r")
    app.wait("Steering: look at the tests")
    app.send("then summarise")
    app.send(b"\x1b\r")  # Alt+Enter as a terminal without the Kitty protocol sends it
    screen = app.wait("Follow-up: then summarise")
    assert "↳ Alt+Up to edit all queued messages" in screen, screen
    assert app.editor() == "", app.editor()
    # The model takes the steering message when its tool call ends; the follow-up
    # is sent when the reply is done.
    wait_saved(app, "look at the tests")
    wait_saved(app, "faux(faux-1): then summarise")
    app.wait("Steering:", gone=True)
    app.wait("Follow-up:", gone=True)
    saved = session_text(home)
    assert saved.index("look at the tests") < saved.index("then summarise"), "steering comes before the follow-up"

    # Alt+Up brings the queue back to the editor.
    app.send("tool:bash sleep 4\r")
    app.wait("Escape interrupt")
    app.send("first queued\r")
    app.send("second queued")
    app.send(b"\x1b\r")
    app.wait("Follow-up: second queued")
    app.send("draft")
    app.send(b"\x1b[1;3A")  # Alt+Up
    app.wait("Restored 2 queued messages to editor")
    assert app.editor().split("\n") == ["first queued", "", "second queued", "", "draft"], app.editor()
    assert "Steering:" not in app.text() and "Follow-up:" not in app.text()
    app.send(b"\x1b[1;3A")
    app.wait("No queued messages to restore")
    app.send(b"\x03")  # clear the editor
    assert app.editor() == "", app.editor()
    app.wait("Escape interrupt", gone=True)

    # Stopping what runs gives the queue back as well. (A `!command` stops at
    # once; a tool call inside a reply is only stopped when it ends.)
    app.send("!sleep 30\r")
    app.wait("Escape interrupt")
    app.send("kept for later\r")
    app.wait("Steering: kept for later")
    app.send(b"\x1b", settle=0.5)
    app.wait("Escape interrupt", gone=True)
    assert app.editor() == "kept for later", app.editor()
    assert "Steering:" not in app.text()
    print(app.text())
    app.send(b"\x03")
    code = app.close()
    assert code == 0, code


def bindings(binary, home):
    """keybindings.json: several keys for an action, problems said on screen, hints from the bindings."""
    agent_dir(home).joinpath("keybindings.json").write_text(json.dumps({
        "app.interrupt": ["ctrl+q", "f2"],
        "app.message.dequeue": "alt+e",
        "app.tools.expand": 7,
        "tui.editor.cursorLineStart": ["ctrl+a", "f3"],
        "selectModel": "ctrl+k",
    }))
    app = App(binary, home)
    app.wait("Enter sends")
    screen = app.text()
    assert "app.tools.expand is not a key or a list of keys" in " ".join(screen.split()), screen
    # The old action name was rewritten to today's id, as Pi does.
    assert '"app.model.select": "ctrl+k"' in agent_dir(home).joinpath("keybindings.json").read_text()
    app.send("/hotkeys\r")
    screen = app.wait("Change them in keybindings.json")
    # The list is longer than the screen: page back through it, then return.
    for _ in range(8):
        app.send(b"\x1b[5~", settle=0.1)
        screen += "\n" + app.text()
    for _ in range(8):
        app.send(b"\x1b[6~", settle=0.1)
    app.wait("Change them in keybindings.json")
    assert re.search(r"Ctrl\+Q/F2 +│ Abort streaming or running bash command", screen), screen
    assert re.search(r"Alt\+E +│ Restore queued messages", screen), screen
    assert re.search(r"Ctrl\+K +│ Open model selector", screen), screen
    # After Pi's three tables, every other bound action under its id.
    assert re.search(r"Up +│ Move selection up \(tui\.select\.up\)", screen), screen
    assert "(app.interrupt)" not in screen and "(app.session.new)" not in screen, screen
    app.send("!sleep 30\r")
    screen = app.wait("Ctrl+Q/F2 interrupt")
    app.send("queued\r")
    screen = app.wait("Steering: queued")
    assert "↳ Alt+E to edit all queued messages" in screen, screen
    app.send(b"\x1b", settle=0.4)  # Escape is no longer the interrupt key
    assert "Ctrl+Q/F2 interrupt" in app.text()
    app.send(b"\x1bOQ")  # F2
    app.wait("Ctrl+Q/F2 interrupt", gone=True)
    assert app.editor() == "queued", app.editor()
    # F3 goes to the start of the line: the next letter lands in front.
    app.send(b"\x1bOR")
    app.send("X")
    assert app.editor() == "Xqueued", app.editor()
    # A changed file is read again by /reload.
    app.send(b"\x03")
    agent_dir(home).joinpath("keybindings.json").write_text('{"app.interrupt": "ctrl+q",, }')
    app.send("/reload\r")
    screen = app.wait("Invalid keybindings file")
    print(screen)
    code = app.close()
    assert code == 0, code


def editing(binary, home):
    """The editor's keys, sent as a terminal without the Kitty protocol sends them."""
    app = App(binary, home)
    app.wait("Enter sends")
    app.send("fix the bug")
    app.send(b"\x1bb")  # Alt+B: a word left
    app.send("old ")
    assert app.editor() == "fix the old bug", app.editor()
    app.send(b"\x17")  # Ctrl+W takes "old "
    assert app.editor() == "fix the bug", app.editor()
    app.send(b"\x01")  # Ctrl+A
    app.send(b"\x19")  # Ctrl+Y puts it back
    assert app.editor() == "old fix the bug", app.editor()
    app.send(b"\x1f")  # Ctrl+- arrives as 0x1f: undo
    assert app.editor() == "fix the bug", app.editor()
    app.send(b"\x0b")  # Ctrl+K: to the end of the line
    assert app.editor() == "", app.editor()
    app.send(b"\x19")
    assert app.editor() == "fix the bug", app.editor()
    app.send(b"\x1b[1;5D")  # Ctrl+Left
    app.send(b"\x1bd")  # Alt+D: the word ahead
    assert app.editor() == "fix the", app.editor()
    app.send(b"\x1b[H")  # Home
    app.send(b"\x1d")  # Ctrl+]: jump to a character
    app.send("t")
    app.send("_")
    assert app.editor() == "fix _the", app.editor()
    # A new line: backslash then Enter, Alt+Enter with nothing running, and
    # Shift+Enter as xterm's modifyOtherKeys and the Kitty form send it.
    app.send(b"\x05")  # Ctrl+E
    app.send("\\\r")
    app.send("two")
    assert app.editor().split("\n") == ["fix _the", "two"], app.editor()
    app.send(b"\x1b[27;2;13~")
    app.send("three")
    app.send(b"\x1b[13;2u")
    app.send("four")
    assert app.editor().split("\n") == ["fix _the", "two", "three", "four"], app.editor()
    # And the form `CSI 13 ; 2 ~`, which the driver reads as Shift+F3.
    app.send(b"\x1b[13;2~")
    app.send("five")
    assert app.editor().split("\n") == ["fix _the", "two", "three", "four", "five"], app.editor()
    app.send(b"\x7f" * 5)  # "five" and the line break
    assert app.editor().split("\n") == ["fix _the", "two", "three", "four"], app.editor()
    # Up and Down move by row and keep the column.
    app.send(b"\x1b[A")
    app.send(b"\x1b[A")
    app.send("!")
    assert app.editor().split("\n") == ["fix _the", "two!", "three", "four"], app.editor()
    # Ctrl+C clears; Ctrl+D leaves only when the editor is empty.
    app.send(b"\x04")
    assert app.proc.poll() is None
    app.send(b"\x03")
    assert app.editor() == "", app.editor()
    print(app.text())
    code = app.close()
    assert code == 0, code
    # Ctrl+C twice within half a second leaves too.
    app = App(binary, home)
    app.wait("Enter sends")
    app.send(b"\x03", settle=0.05)
    app.send(b"\x03", settle=0.05)
    assert app.proc.wait(timeout=5) == 0


def history(binary, home):
    """Up and Down walk the prompts sent before, and a resumed session brings its own."""
    app = App(binary, home)
    app.wait("Enter sends")
    app.send("first question\r")
    wait_saved(app, "faux(faux-1): first question")
    app.send("second question\r")
    wait_saved(app, "faux(faux-1): second question")
    app.send("/hotkeys\r")
    app.wait("Change them in keybindings.json")
    app.send("draft")
    app.send(b"\x01")  # at the start of the line Up goes to the history
    app.send(b"\x1b[A")
    assert app.editor() == "second question", app.editor()
    app.send(b"\x1b[A")
    assert app.editor() == "first question", app.editor()
    app.send(b"\x1b[A")
    assert app.editor() == "first question", app.editor()
    app.send(b"\x1b[B")
    app.send(b"\x1b[B")
    assert app.editor() == "draft", app.editor()
    app.send(b"\x03")
    code = app.close()
    assert code == 0, code
    app = App(binary, home, argv=[binary, "--continue"])
    app.wait("first question")
    app.send(b"\x1b[A")
    assert app.editor() == "second question", app.editor()
    print(app.text())
    app.send(b"\x03")
    code = app.close()
    assert code == 0, code


FAKE_WL_PASTE = """#!/bin/sh
# Stands in for wl-paste: what it holds is named in the file beside it.
mode=$(cat "$(dirname "$0")/mode")
case "$mode:$*" in
  image:--list-types) printf 'text/plain\\nimage/jpeg\\nimage/png\\n' ;;
  image:"--type image/png --no-newline") printf '\\211PNG fake image bytes' ;;
  files:--list-types) printf 'text/uri-list\\ntext/plain\\n' ;;
  files:"--type text/uri-list --no-newline") printf 'file:///srv/my%%20notes.txt\\r\\nfile:///srv/b.txt\\r\\n' ;;
  text:--list-types) printf 'text/plain\\n' ;;
  *:"--no-newline --type text") printf 'from the clipboard' ;;
  *) exit 1 ;;
esac
"""


def paste(binary, home):
    """Large pastes become a marker; Ctrl+V reads images, copied files and text from the clipboard."""
    import shutil
    tmp = Path(home, "t")
    tmp.mkdir()
    app = App(binary, home, env={"TMPDIR": str(tmp)})
    app.wait("Enter sends")
    big = "".join(f"line {i}\r" for i in range(12))
    app.send("see ")
    app.send(b"\x1b[200~" + big.encode() + b"\x1b[201~")
    assert app.editor() == "see [paste #1 +13 lines]", app.editor()
    app.send(b"\x7f")  # Backspace takes the whole marker
    assert app.editor() == "see", app.editor()
    app.send(b"\x1b[200~" + big.encode() + b"\x1b[201~")
    app.send(b"\x1b[200~" + b"x" * 1200 + b"\x1b[201~")
    assert app.editor() == "see [paste #1 +13 lines][paste #2 1200 chars]", app.editor()
    app.send("\r")
    wait_saved(app, "line 11")
    saved = session_text(home)
    assert "see line 0\\nline 1\\n" in saved and "x" * 1200 in saved and "[paste #" not in saved, saved[-600:]
    # A pasted path keeps clear of the word before it, and control characters go.
    app.send("open")
    app.send(b"\x1b[200~/srv/a\x07.txt\x1b[201~")
    assert app.editor() == "open /srv/a.txt", app.editor()
    app.send(b"\x03")
    # No clipboard program on this machine: Ctrl+V says so.
    if not any(shutil.which(tool) for tool in ("wl-paste", "xclip", "xsel")):
        app.send(b"\x16", settle=0.5)
        app.wait("Failed to paste from clipboard: no clipboard program found")
    code = app.close()
    assert code == 0, code

    fake = Path(home, "fakebin")
    fake.mkdir()
    fake.joinpath("wl-paste").write_text(FAKE_WL_PASTE)
    fake.joinpath("wl-paste").chmod(0o755)
    env = {"TMPDIR": str(tmp), "WAYLAND_DISPLAY": "wayland-test", "BLOODPIE_MOUSE": "1",
           "PATH": f"{fake}:{os.environ['PATH']}"}
    app = App(binary, home, env=env)
    app.wait("Enter sends")
    fake.joinpath("mode").write_text("image")
    app.send("look at ")
    app.send(b"\x16", settle=0.6)
    typed = app.editor()
    found = re.fullmatch(r"look at (\S+/bloodpie-clipboard-[0-9a-f]{16}\.png)", typed)
    assert found, typed
    assert Path(found.group(1)).read_bytes() == b"\x89PNG fake image bytes"
    app.send(b"\x03")
    fake.joinpath("mode").write_text("files")
    app.send("see")
    app.send(b"\x16", settle=0.6)
    assert app.editor().split("\n") == ["see /srv/my notes.txt", "/srv/b.txt"], app.editor()
    app.send(b"\x03")
    # In a `!command` the paths are quoted for the shell, on one line.
    app.send("!wc")
    app.send(b"\x16", settle=0.6)
    assert app.editor() == "!wc '/srv/my notes.txt' /srv/b.txt", app.editor()
    app.send(b"\x1b", settle=0.4)  # Escape leaves a `!command` being typed
    assert app.editor() == "", app.editor()
    fake.joinpath("mode").write_text("text")
    app.send(b"\x16", settle=0.6)
    assert app.editor() == "from the clipboard", app.editor()
    app.send(b"\x03")
    # A right click pastes the clipboard's text.
    app.send(b"\x1b[<2;10;10M\x1b[<2;10;10m", settle=0.6)
    assert app.editor() == "from the clipboard", app.editor()
    print(app.text())
    app.send(b"\x03")
    code = app.close()
    assert code == 0, code


def mention(binary, home):
    """`@` searches the project's files as Pi does; Tab completes the path under the caret."""
    work = Path(home, "work")
    for folder in ("src/ui", "docs", "node_modules/dep", "build", ".git"):
        work.joinpath(folder).mkdir(parents=True)
    for name, body in {".gitignore": "node_modules/\n/build\n*.log\n", "src/main.blood": "", "src/ui/menu.blood": "",
                       "docs/my notes.md": "", "docs/guide.md": "", ".env": "", "debug.log": "",
                       "build/out.bin": "", "node_modules/dep/main.js": "", "Makefile": ""}.items():
        work.joinpath(name).write_text(body)
    app = App(binary, home, cwd=str(work))
    app.wait("Enter sends")
    # `@` opens the list wherever the caret is: folders and hidden files are in,
    # what .gitignore names and .git itself are not.
    app.send("look at  now")
    app.send(b"\x1b[D" * 4)
    app.send("@", settle=0.4)
    listed = app.wait("src/ — src")
    assert ".env — .env" in listed and "docs/ — docs" in listed, listed
    for hidden in ("node_modules", "debug.log", "build/", ".git/"):
        assert hidden not in listed, listed
    app.send("ma", settle=0.4)
    listed = app.wait("main.blood — src/main.blood")
    assert "Makefile — Makefile" in listed and "main.js" not in listed, listed
    app.send(b"\x1b[B")  # Down: the second row
    app.send("\t")
    assert app.editor() == "look at src/main.blood  now", app.editor()
    app.wait("main.blood — src/main.blood", gone=True)
    app.send("x")  # the caret is after the space that follows the file
    assert app.editor() == "look at src/main.blood x now", app.editor()
    app.send(b"\x03")
    # A folder goes in without a space and the search goes on inside it;
    # Enter on the list takes the row and does not send.
    app.send("@sr", settle=0.4)
    app.wait("src/ — src")
    app.send("\t")
    assert app.editor() == "src/", app.editor()
    app.wait("src/ — src", gone=True)
    app.send("m", settle=0.4)
    app.wait("menu.blood — src/ui/menu.blood")
    app.send(b"\x1b[B")
    app.send("\r", settle=0.4)
    assert app.editor() == "src/ui/menu.blood", app.editor()
    assert not sessions(home), "Enter on the list must not send"
    app.send(b"\x03")
    # A path with a space is quoted.
    app.send("@my", settle=0.4)
    app.wait("my notes.md — docs/my notes.md")
    app.send("\t")
    assert app.editor() == '"docs/my notes.md"', app.editor()
    app.send(b"\x03")
    # Escape closes the list and keeps the text; Tab asks again.
    app.send("@ma", settle=0.4)
    app.wait("Makefile — Makefile")
    app.send(b"\x1b", settle=0.4)
    app.wait("Makefile — Makefile", gone=True)
    assert app.editor() == "@ma", app.editor()
    app.send("\t", settle=0.4)
    app.wait("Makefile — Makefile")
    app.send(b"\x1b", settle=0.4)
    app.send(b"\x03")
    # A file made while the app runs is found: the disk is read when `@` is typed.
    work.joinpath("fresh-notes.txt").write_text("")
    app.send("@fresh", settle=0.4)
    app.wait("fresh-notes.txt — fresh-notes.txt")
    app.send(b"\x1b", settle=0.4)
    app.send(b"\x03")
    # Tab without `@` completes the path under the caret: the only match goes
    # straight in, several are listed with folders first and follow the typing.
    app.send("cat ./sr")
    app.send("\t", settle=0.4)
    assert app.editor() == "cat ./src/", app.editor()
    app.send("\t", settle=0.4)
    listed = app.wait("main.blood")
    rows = [line.strip().lstrip("›").strip() for line in listed.split("\n")]
    assert "ui/" in rows and "main.blood" in rows and rows.index("ui/") < rows.index("main.blood"), listed
    app.send("m", settle=0.4)
    listed = app.text()
    assert "ui/" not in [line.strip().lstrip("›").strip() for line in listed.split("\n")], listed
    app.send("\t", settle=0.4)
    assert app.editor() == "cat ./src/main.blood", app.editor()
    app.send(b"\x03")
    # Tab lists a folder as it is, whatever .gitignore says.
    app.send("ls bu")
    app.send("\t", settle=0.4)
    assert app.editor() == "ls build/", app.editor()
    print(app.text())
    app.send(b"\x03")
    code = app.close()
    assert code == 0, code


FAKE_EDITOR = """#!/bin/sh
# Stands in for an editor: notes how it was called and what the terminal was
# like, then rewrites the file as the file beside it says.
for last; do :; done
here=$(dirname "$0")
printf '%s\\n' "$*" > "$here/args"
cat "$last" > "$here/saw"
if [ -t 0 ] && [ -t 1 ]; then stty -a > "$here/tty"; else echo no-terminal > "$here/tty"; fi
ls -ld "$(dirname "$last")" "$last" > "$here/modes"
case "$(cat "$here/mode")" in
  fail) exit 3 ;;
  *) printf 'edited by the editor\\nsecond line\\n' > "$last" ;;
esac
"""


def editor(binary, home):
    """Ctrl+G opens the prompt in the external editor, which has the terminal, and loads what it saved."""
    tools = Path(home, "tools")
    tools.mkdir()
    script = tools / "ed.sh"
    script.write_text(FAKE_EDITOR)
    script.chmod(0o755)
    tools.joinpath("mode").write_text("ok")
    tmp = Path(home, "t")
    tmp.mkdir()
    app = App(binary, home, env={"EDITOR": f"{script} --wait", "TMPDIR": str(tmp)})
    app.wait("Enter sends")
    app.send("draft text")
    app.send(b"\x1b[200~" + "".join(f"line {i}\r" for i in range(12)).encode() + b"\x1b[201~")
    assert app.editor() == "draft text[paste #1 +13 lines]", app.editor()
    app.send(b"\x07", settle=0.5)  # Ctrl+G
    app.wait("edited by the editor")
    assert app.editor().split("\n") == ["edited by the editor", "second line"], app.editor()
    # The editor was given the whole text in a file of the user's own, and a
    # terminal in its ordinary state; the folder is gone afterwards.
    saw = tools.joinpath("saw").read_text()
    assert saw.startswith("draft textline 0\nline 1\n") and "[paste" not in saw, saw
    args = tools.joinpath("args").read_text().strip()
    assert re.fullmatch(r"--wait \S+/bloodpie-editor-[0-9a-f]{16}/prompt\.md", args), args
    tty = tools.joinpath("tty").read_text()
    assert re.search(r"(?<!-)\bicanon\b", tty) and re.search(r"(?<!-)\becho\b", tty), tty
    modes = tools.joinpath("modes").read_text().splitlines()
    assert modes[0].startswith("drwx------") and modes[1].startswith("-rw-------"), modes
    assert not list(tmp.glob("bloodpie-editor-*")), list(tmp.iterdir())
    raw = bytes(app.raw)
    assert b"Launching external editor: " in raw and b"Bloodpie will resume when the editor exits." in raw
    # Undo gives the draft back; the edited text can be sent.
    app.send(b"\x1f")
    assert app.editor().startswith("draft text"), app.editor()
    app.send(b"\x03")
    # An editor that fails leaves the prompt as it was and says so.
    tools.joinpath("mode").write_text("fail")
    app.send("keep me")
    app.send(b"\x07", settle=0.5)
    app.wait("External editor exited with code 3; prompt unchanged")
    assert app.editor() == "keep me", app.editor()
    # The `externalEditor` setting comes before the environment.
    agent_dir(home).joinpath("settings.json").write_text('{"externalEditor": "/nonexistent/editor-program"}')
    app.send(b"\x07", settle=0.5)
    app.wait("Failed to launch external editor: /nonexistent/editor-program")
    assert app.editor() == "keep me", app.editor()
    agent_dir(home).joinpath("settings.json").unlink()
    tools.joinpath("mode").write_text("ok")
    app.send(b"\x07", settle=0.5)
    app.wait("edited by the editor")
    app.send("\r")
    wait_saved(app, "edited by the editor")
    assert "edited by the editor\\nsecond line" in session_text(home), session_text(home)[-400:]
    print(app.text())
    code = app.close()
    assert code == 0, code
    # The terminal was asked for xterm's key reports, again after each return
    # from the editor, and told to stop at the end.
    raw = bytes(app.raw)
    assert raw.count(b"\x1b[>4;2m") >= 2 and raw.rfind(b"\x1b[>4;0m") > raw.rfind(b"\x1b[>4;2m"), "modifyOtherKeys"
    # $VISUAL comes before $EDITOR.
    app = App(binary, home, env={"VISUAL": str(script), "EDITOR": "false", "TMPDIR": str(tmp)})
    app.wait("Enter sends")
    app.send(b"\x07", settle=0.5)
    app.wait("edited by the editor")
    app.send(b"\x03")
    code = app.close()
    assert code == 0, code


def suspend(binary, home):
    """Ctrl+Z gives the terminal back to the shell and stops; `fg` brings the app back as it was."""
    app = App(binary, home, shell=True)
    app.wait("shell>")
    app.send(f"{binary}\r", settle=0.5)
    app.wait("Enter sends")
    app.send("half a thought")
    app.send(b"\x1a", settle=1.0)
    app.wait("Stopped")
    # The shell has an ordinary terminal: what is typed is echoed and run.
    app.send("echo back-in-$((40+2))\r", settle=0.5)
    app.wait("back-in-42")
    app.send("fg\r", settle=1.0)
    app.wait("Enter sends")
    assert app.editor() == "half a thought", app.editor()
    app.send(" more")
    assert app.editor() == "half a thought more", app.editor()
    print(app.text())
    app.send(b"\x03", settle=0.1)
    app.send(b"\x03", settle=0.5)
    app.wait("shell>")
    assert app.close(b"exit\r") == 0


def frame(binary, home):
    """The editor's frame: the real cursor at the caret, and rows out of view counted."""
    def cursor_shown():
        marks = [s for s in app.screen.sent if s in (b"\x1b[?25h", b"\x1b[?25l")]
        return bool(marks) and marks[-1] == b"\x1b[?25h"

    # The caret is a reversed cell and the terminal's own cursor is hidden,
    # unless it is asked for (Pi `showHardwareCursor`, PI_HARDWARE_CURSOR=1).
    app = App(binary, home)
    app.wait("Enter sends")
    app.send("hello there")
    assert not cursor_shown(), app.screen.sent[-12:]
    app.send(b"\x03")  # the exit key leaves only an empty editor
    code = app.close()
    assert code == 0, code
    app = App(binary, home, env={"PI_HARDWARE_CURSOR": "1"})
    app.wait("Enter sends")
    app.send("hello there")

    def under_cursor(back=0):
        row = app.screen.grid[app.screen.row]
        return "".join(row[max(0, app.screen.col - back):app.screen.col])

    # The terminal's own cursor is shown and sits where the next letter goes,
    # which is where an input-method window opens.
    assert cursor_shown(), app.screen.sent[-12:]
    assert under_cursor(5) == "there", (app.screen.row, app.screen.col, app.text())
    app.send(b"\x1bb")  # Alt+B: a word left
    assert under_cursor(6) == "hello ", (app.screen.row, app.screen.col)
    assert cursor_shown()
    app.send(b"\x03")
    # A draft with more rows than the editor shows says how many are above
    # and below, and the window follows the caret.
    for n in range(14):
        app.send(f"row {n}\\\r", settle=0.05)
    app.send("last row")
    app.wait("↑ 6 more")
    text = app.text()
    assert "last row" in text and "row 6" in text and "row 5" not in text and "↓" not in text, text
    assert under_cursor(8) == "last row", (app.screen.row, app.screen.col)
    for _ in range(14):
        app.send(b"\x1b[A", settle=0.05)
    app.wait("↓ 6 more")
    text = app.text()
    assert "row 0" in text and "row 8" in text and "row 9" not in text and "↑" not in text, text
    for _ in range(4):
        app.send(b"\x1b[B", settle=0.05)
    assert "↓ 6 more" in app.text() and "↑" not in app.text(), app.text()
    app.send(b"\x03")
    app.wait("↓ ", gone=True)
    assert "↑ " not in app.text(), app.text()
    # The border is drawn again, in the shell colour, when a `!command`
    # begins, and again in its own when the `!` goes; not for other letters.
    time.sleep(0.6)  # the clear key twice within half a second would leave
    app.send("a")
    before = len(app.raw)
    app.send("b")
    assert "╭".encode() not in bytes(app.raw[before:]), bytes(app.raw[before:])
    app.send(b"\x7f\x7f")
    before = len(app.raw)
    app.send("!")
    assert "╭".encode() in bytes(app.raw[before:]), bytes(app.raw[before:])
    shell_border = bytes(app.raw[before:])
    before = len(app.raw)
    app.send("l")
    assert "╭".encode() not in bytes(app.raw[before:]), bytes(app.raw[before:])
    before = len(app.raw)
    app.send(b"\x7f\x7f")
    plain_border = bytes(app.raw[before:])
    assert "╭".encode() in plain_border, plain_border

    def colour_before_corner(data):
        at = data.index("╭".encode())
        found = re.findall(rb"\x1b\[[0-9;]*m", data[:at])
        return found[-1] if found else b""

    assert colour_before_corner(shell_border) != colour_before_corner(plain_border), (shell_border, plain_border)
    print(app.text())
    code = app.close()
    assert code == 0, code


def shell(binary, home):
    """`!` commands: the end of each marked, one at a time, and at once beside a reply."""
    app = App(binary, home)
    app.wait("Enter sends")
    # How a command ended is on its row.
    app.send("!echo out-$((2+3)); exit 3\r")
    app.wait("out-5")
    app.wait("(exit 3)")
    wait_saved(app, "out-5")
    app.wait("Escape interrupt", gone=True)
    # Output streams above the editor while the command is still running.
    app.send("!echo live-first; sleep 1.5; echo live-part-$((1+1))\r")
    live = app.wait("live-first")
    assert "Running…" in live and "live-part-2" not in live, live
    app.wait("live-part-2")
    wait_saved(app, "live-part-2")
    app.wait("Escape interrupt", gone=True)
    # One at a time: a second command is refused and stays in the editor.
    app.send("!sleep 30\r")
    app.wait("Escape interrupt")
    app.send("!echo second\r")
    app.wait("A bash command is already running. Press Escape to cancel it first.")
    assert app.editor() == "!echo second", app.editor()
    for _ in range(12):
        app.send(b"\x7f", settle=0.02)
    assert app.editor() == "", app.editor()
    # The interrupt key stops it, and the row and the record say so.
    app.send(b"\x1b")
    app.wait("(cancelled)")
    app.wait("Escape interrupt", gone=True)
    wait_saved(app, "sleep 30")
    assert "cancelled" in session_text(home), session_text(home)[-600:]

    # While a reply streams a command runs at once: its output shows above the
    # editor before the turn is over.
    app.send("tool:bash sleep 5; echo slow-$((40+2))\r")
    app.wait("Escape interrupt")
    app.send("!echo side-$((6*7))\r")
    screen = app.wait("side-42")
    assert "slow-42" not in screen, screen
    assert app.editor() == "", app.editor()
    assert "side-42" not in session_text(home), "not part of the conversation until the turn ends"
    # A second one waits its turn only if the first still runs.
    app.send("!sleep 30\r")
    app.wait("Running…")
    app.send("!echo third\r")
    app.wait("already running")
    for _ in range(11):
        app.send(b"\x7f", settle=0.02)
    # The turn ends: the first command joins the conversation after it.
    wait_saved(app, "slow-42", timeout=30)
    wait_saved(app, "side-42")
    saved = session_text(home)
    assert saved.index("slow-42") < saved.index("side-42"), "the command is recorded after the turn it ran beside"
    # The one still running is stopped by the interrupt key, now that no reply is.
    app.wait("Escape interrupt", gone=True)
    screen = app.wait("to cancel)")
    assert "Running… (Escape to cancel)" in screen, screen
    app.send(b"\x1b")
    app.wait("Running…", gone=True)
    wait_saved(app, "sleep 30")
    assert session_text(home).count("sleep 30") >= 2
    print(app.text())
    code = app.close()
    assert code == 0, code


SCENARIOS = {"queue": queue, "bindings": bindings, "editing": editing, "history": history, "paste": paste,
             "mention": mention, "editor": editor, "suspend": suspend, "frame": frame, "shell": shell}


def main():
    binary = os.path.abspath(sys.argv[1])
    wanted = sys.argv[2:] or list(SCENARIOS)
    for name in wanted:
        with tempfile.TemporaryDirectory(prefix="agent-tuiinput-") as home:
            print(f"=== {name}")
            SCENARIOS[name](binary, home)
            print(f"ok {name}")
    print("tui-input-ok")


if __name__ == "__main__":
    main()
