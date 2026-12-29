"""Drive the terminal app in a pseudo-terminal and check how it uses the screen.

Runs the app in its regular and fullscreen modes, under a plain xterm and
inside a fake tmux, and asserts on the control sequences it writes and on
what a terminal would show, during the run and after it has gone.

usage: test-screen.py BINARY [case ...]
"""
import codecs
import fcntl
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
import tempfile
import termios
import time

ROWS, COLS = 16, 72


class Term:
    """As much of a terminal as the app needs: two screens, a history, a cursor."""

    def __init__(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.main = [[" "] * cols for _ in range(rows)]
        self.alt = [[" "] * cols for _ in range(rows)]
        self.history = []
        self.in_alt = False
        self.r = self.c = 0
        self.saved = (0, 0)
        self.kept = (0, 0)
        self.wrap = True
        self.pending = False
        self.top, self.bottom = 0, rows - 1
        self.last = " "
        self.cursor_shown = True
        self.title = None
        self.titles = []
        self.clipboard = None
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.rest = ""

    def grid(self):
        return self.alt if self.in_alt else self.main

    def scroll_up(self, count):
        grid = self.grid()
        for _ in range(count):
            gone = grid.pop(self.top)
            if not self.in_alt and self.top == 0:
                self.history.append("".join(gone).rstrip())
            grid.insert(self.bottom, [" "] * self.cols)

    def scroll_down(self, count):
        grid = self.grid()
        for _ in range(count):
            grid.pop(self.bottom)
            grid.insert(self.top, [" "] * self.cols)

    def line_feed(self):
        if self.r == self.bottom:
            self.scroll_up(1)
        elif self.r < self.rows - 1:
            self.r += 1

    def reverse_feed(self):
        if self.r == self.top:
            self.scroll_down(1)
        elif self.r > 0:
            self.r -= 1

    def put(self, ch):
        if self.pending:
            if self.wrap:
                self.c = 0
                self.line_feed()
            self.pending = False
        self.grid()[self.r][self.c] = ch
        self.last = ch
        if self.c == self.cols - 1:
            self.pending = True
        else:
            self.c += 1

    def csi(self, private, params, final):
        nums = [int(p) if p.isdigit() else 0 for p in params.split(";")] if params else []
        first = nums[0] if nums else 0
        count = max(1, first)
        grid = self.grid()
        if final in "ABCDGHfdr":
            self.pending = False
        if private == "?" and final in "hl":
            on = final == "h"
            for mode in nums:
                if mode == 1049 and on != self.in_alt:
                    if on:
                        self.kept = (self.r, self.c)
                        self.alt = [[" "] * self.cols for _ in range(self.rows)]
                    else:
                        self.r, self.c = self.kept
                    self.in_alt = on
                elif mode == 7:
                    self.wrap = on
                elif mode == 25:
                    self.cursor_shown = on
        elif private:
            return
        elif final == "A":
            self.r = max(0, self.r - count)
        elif final == "B":
            self.r = min(self.rows - 1, self.r + count)
        elif final == "C":
            self.c = min(self.cols - 1, self.c + count)
        elif final == "D":
            self.c = max(0, self.c - count)
        elif final == "G":
            self.c = min(self.cols - 1, count - 1)
        elif final == "d":
            self.r = min(self.rows - 1, count - 1)
        elif final == "r":
            low = nums[1] if len(nums) > 1 and nums[1] else self.rows
            self.top, self.bottom = max(1, first) - 1, min(self.rows, low) - 1
            self.r = self.c = 0
        elif final == "S":
            self.scroll_up(count)
        elif final == "T":
            self.scroll_down(count)
        elif final == "X":
            end = min(self.cols, self.c + count)
            grid[self.r][self.c:end] = [" "] * (end - self.c)
        elif final == "b":
            for _ in range(count):
                self.put(self.last)
        elif final in "Hf":
            col = nums[1] if len(nums) > 1 else 1
            self.r = min(self.rows - 1, max(1, first) - 1)
            self.c = min(self.cols - 1, max(1, col) - 1)
        elif final == "J":
            if first == 0:
                grid[self.r][self.c:] = [" "] * (self.cols - self.c)
                for row in range(self.r + 1, self.rows):
                    grid[row] = [" "] * self.cols
            elif first == 2:
                for row in range(self.rows):
                    grid[row] = [" "] * self.cols
            elif first == 3 and not self.in_alt:
                self.history = []
        elif final == "K":
            if first == 0:
                grid[self.r][self.c:] = [" "] * (self.cols - self.c)
            elif first == 1:
                grid[self.r][: self.c + 1] = [" "] * (self.c + 1)
            else:
                grid[self.r] = [" "] * self.cols

    def osc(self, body):
        code, _, text = body.partition(";")
        if code in ("0", "2"):
            self.title = text
            self.titles.append(text)
        elif code == "52":
            self.clipboard = text

    def feed(self, data):
        text = self.rest + self.decoder.decode(data)
        self.rest = ""
        i = 0
        while i < len(text):
            ch = text[i]
            if ch == "\x1b":
                if i + 1 >= len(text):
                    self.rest = text[i:]
                    return
                kind = text[i + 1]
                if kind == "[":
                    m = re.compile(r"\x1b\[([<=>?]?)([0-9;:]*)([ -/]*)([@-~])").match(text, i)
                    if not m:
                        self.rest = text[i:]
                        return
                    if not m.group(3):
                        self.csi(m.group(1), m.group(2), m.group(4))
                    i = m.end()
                elif kind in "]P_^X":
                    end = len(text)
                    stop = None
                    for mark in ("\x07", "\x1b\\"):
                        at = text.find(mark, i + 2)
                        if at >= 0 and at < end:
                            end, stop = at, mark
                    if stop is None:
                        self.rest = text[i:]
                        return
                    if kind == "]":
                        self.osc(text[i + 2 : end])
                    i = end + len(stop)
                elif kind == "7":
                    self.saved = (self.r, self.c)
                    i += 2
                elif kind == "8":
                    self.r, self.c = self.saved
                    self.pending = False
                    i += 2
                elif kind == "M":
                    self.pending = False
                    self.reverse_feed()
                    i += 2
                else:
                    i += 2
            elif ch == "\r":
                self.c = 0
                self.pending = False
                i += 1
            elif ch == "\n":
                self.pending = False
                self.line_feed()
                i += 1
            elif ch == "\b":
                self.c = max(0, self.c - 1)
                i += 1
            elif ch < " ":
                i += 1
            else:
                self.put(ch)
                i += 1

    def screen_lines(self):
        return ["".join(row).rstrip() for row in self.grid()]

    def all_lines(self):
        return self.history + ["".join(row).rstrip() for row in self.main]


class App:
    def __init__(self, binary, home, term, env_extra, args=(), prefill=()):
        self.out = bytearray()
        self.term = Term(ROWS, COLS)
        for line in prefill:
            self.term.feed((line + "\r\n").encode())
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))
        env = dict(HOME=home, PWD=home, PATH=os.environ["PATH"], TERM=term,
                   BLOODPIE_HTTP="0", PI_OFFLINE="1")
        env.update(env_extra)
        self.proc = subprocess.Popen([binary, *args], cwd=home, env=env, stdin=slave,
                                     stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        self.fd = master
        self.answered = 0

    def answer(self):
        # A terminal answers what it is asked: synchronized output is there to
        # be switched on, and the device attributes end a round of questions.
        tail = bytes(self.out[self.answered:])
        asks = [(b"\x1b[?2026$p", b"\x1b[?2026;2$y"), (b"\x1b[c", b"\x1b[?62;22c")]
        if getattr(self, "ground_reply", None):
            asks.insert(0, (b"\x1b]11;?\x1b\\", self.ground_reply))
        if getattr(self, "status_reply", False):
            asks.insert(0, (b"\x1b]7501;?\x1b\\", b"\x1b]7501;?state=idle\x1b\\"))
        for ask, reply in asks:
            for _ in range(tail.count(ask)):
                os.write(self.fd, reply)
        self.answered = len(self.out)

    def pump(self, seconds):
        deadline = time.monotonic() + seconds
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return
            if not select.select([self.fd], [], [], left)[0]:
                return
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                return
            if not data:
                return
            self.out.extend(data)
            self.term.feed(data)
            self.answer()

    def wait_screen(self, text, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if any(text in line for line in self.term.screen_lines()):
                return
            self.pump(0.05)
        raise AssertionError(f"never saw {text!r} on screen:\n" + "\n".join(self.term.screen_lines()))

    def wait_out(self, marker, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if marker in self.out:
                return
            self.pump(0.05)
        raise AssertionError(f"never wrote {marker!r}; last bytes {bytes(self.out[-300:])!r}")

    def send(self, data):
        os.write(self.fd, data)

    def ask(self, prompt, reply_part):
        self.send(prompt.encode() + b"\r")
        self.wait_screen(reply_part)
        self.pump(0.3)

    def quit(self):
        self.send(b"\x04")
        deadline = time.monotonic() + 10
        while self.proc.poll() is None and time.monotonic() < deadline:
            self.pump(0.05)
        assert self.proc.poll() == 0, f"exit status {self.proc.poll()}"
        self.pump(0.2)


def make_home(settings):
    home = tempfile.mkdtemp(prefix="bloodpie-screen-")
    folder = Path(home, ".bloodpie/agent")
    folder.mkdir(parents=True)
    (folder / "settings.json").write_text(json.dumps(settings))
    return home


def show(title, lines):
    print(f"--- {title}")
    for line in lines:
        print("  | " + line)


def case_regular(binary, term="xterm", env=None):
    """The conversation stays on the terminal's own screen and in its history."""
    home = make_home({"tuiMode": "regular"})
    shell = ["$ echo before", "before", "$ bloodpie"]
    app = App(binary, home, term, env or {}, prefill=shell)
    try:
        app.wait_screen("Enter sends")
        app.pump(0.5)
        assert b"\x1b[?1049h" not in app.out, "the regular screen must not enter the alternate screen"
        assert b"\x1b[?1000h" not in app.out and b"\x1b[?1003h" not in app.out, "the regular screen leaves the mouse to the terminal"
        assert b"\x1b[?2026h" in app.out and b"\x1b[?2026l" in app.out, "frames are synchronized"
        assert b"\x1b[2J" not in app.out, "the first frame must not clear the screen"
        assert app.term.title and app.term.title.startswith("bloodpie - "), app.term.title
        assert app.term.all_lines()[:3] == shell, app.term.all_lines()[:3]
        for n in range(1, 8):
            app.ask(f"question number {n}", f"question number {n}")
        app.pump(0.5)
        show("regular screen while running", app.term.screen_lines())
        assert not app.term.in_alt
        assert len(app.term.history) > 0, "a long conversation scrolls into the terminal's history"
        app.quit()
        lines = app.term.all_lines()
        show("regular screen after exit (history and screen)", lines)
        text = "\n".join(lines)
        assert lines[:3] == shell, "what was on the terminal before stays"
        at = -1
        for n in range(1, 8):
            found = text.find(f"question number {n}", at + 1)
            assert found > at, f"question {n} is missing or out of order after exit"
            at = found
        assert "To resume this session:" in text
        assert "bloodpie --session " in text
        assert b"\x1b[?1049" not in app.out
        assert app.term.cursor_shown, "the cursor is given back"
        # The shell's prompt lands below everything the app wrote.
        below = app.term.main[app.term.r]
        assert "".join(below).strip() == "", f"cursor row is not empty: {''.join(below)!r}"
    finally:
        if app.proc.poll() is None:
            app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def case_fullscreen(binary, term="xterm", env=None, muxed=False):
    """The alternate screen, with the mouse, and the conversation printed at exit."""
    home = make_home({})
    shell = ["$ bloodpie"]
    app = App(binary, home, term, env or {}, prefill=shell)
    try:
        app.wait_screen("Enter sends")
        app.pump(0.5)
        assert b"\x1b[?1049h" in app.out, "fullscreen is the default and uses the alternate screen"
        assert b"\x1b[?7l" in app.out, "lines are cut, not wrapped"
        assert b"\x1b[?1006h" in app.out, "the mouse is reported in the SGR form"
        if muxed:
            assert b"\x1b[?1002h" in app.out and b"\x1b[?1003h" not in app.out, "a multiplexer gets button movement only"
        else:
            assert b"\x1b[?1003h" in app.out, "the mouse is on by default"
        assert app.term.title and app.term.title.startswith("bloodpie - "), app.term.title
        for n in range(1, 8):
            app.ask(f"question number {n}", f"question number {n}")
        app.pump(0.5)
        assert b"\x1b[?2026h" in app.out, "frames are synchronized once the terminal says it can"
        show("fullscreen while running", app.term.screen_lines())
        assert app.term.in_alt
        before = "\n".join(app.term.screen_lines())
        assert "question number 1" not in before, "the start of a long conversation is off screen"
        # The wheel scrolls the transcript back. With Pi's startup header and
        # per-message spacing, stop once the first question enters view.
        for _ in range(25):
            app.send(b"\x1b[<64;10;5M")
            app.pump(0.05)
            if "question number 1" in "\n".join(app.term.screen_lines()):
                break
        app.pump(0.5)
        show("fullscreen after the wheel turned back", app.term.screen_lines())
        assert "question number 1" in "\n".join(app.term.screen_lines()), "the wheel scrolls back"
        app.quit()
        assert b"\x1b[?1049l" in app.out
        assert not app.term.in_alt
        if muxed:
            assert b"\x1b[?1002l" in app.out
        lines = app.term.all_lines()
        show("fullscreen after exit (history and screen)", lines)
        text = "\n".join(lines)
        assert lines[0] == shell[0]
        at = -1
        for n in range(1, 8):
            found = text.find(f"question number {n}", at + 1)
            assert found > at, f"question {n} is missing or out of order after exit"
            at = found
        assert "To resume this session:" in text
        assert app.term.wrap and app.term.cursor_shown
    finally:
        if app.proc.poll() is None:
            app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def case_resume_hint(binary):
    """fullscreenExitOutput: resume-hint leaves only how to come back."""
    home = make_home({"fullscreenExitOutput": "resume-hint"})
    app = App(binary, home, "xterm", {}, prefill=["$ bloodpie"])
    try:
        app.wait_screen("Enter sends")
        app.ask("question number 1", "question number 1")
        app.quit()
        text = "\n".join(app.term.all_lines())
        show("fullscreen with resume-hint after exit", app.term.all_lines())
        assert "question number 1" not in text
        assert "To resume this session:" in text
    finally:
        if app.proc.poll() is None:
            app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def case_flag(binary):
    """--tui-mode on the command line wins over the setting."""
    home = make_home({"tuiMode": "regular"})
    app = App(binary, home, "xterm", {}, args=["--tui-mode", "fullscreen"])
    try:
        app.wait_screen("Enter sends")
        assert b"\x1b[?1049h" in app.out
        app.quit()
    finally:
        if app.proc.poll() is None:
            app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def find_cell(app, text):
    for row, line in enumerate(app.term.screen_lines()):
        if text in line:
            return row, line.index(text)
    raise AssertionError(f"{text!r} is not on screen:\n" + "\n".join(app.term.screen_lines()))


def mouse(app, code, col, row, release=False):
    app.send(f"\x1b[<{code};{col + 1};{row + 1}{'m' if release else 'M'}".encode())
    app.pump(0.08)


def copied(app):
    """The text of the last copy the app sent to the terminal's clipboard."""
    import base64
    assert app.term.clipboard, "nothing was sent to the clipboard"
    return base64.b64decode(app.term.clipboard.split(";", 1)[1]).decode()


def case_fullscreen_keys(binary):
    """Scrolling by key, the jump marker, the scrollbar, selection and search."""
    home = make_home({})
    app = App(binary, home, "xterm", {"PI_CLIPBOARD_OSC52": "1"})
    try:
        app.wait_screen("Enter sends")
        for n in range(1, 8):
            app.ask(f"question number {n}", f"question number {n}")
        app.pump(0.5)
        screen = lambda: "\n".join(app.term.screen_lines())
        assert "Jump to latest message" not in screen()

        # PageUp scrolls back, a marker offers the way down, a scrollbar shows.
        app.send(b"\x1b[5~")
        app.pump(0.4)
        show("after PageUp", app.term.screen_lines())
        assert "↓ Jump to latest message · Ctrl+End" in screen()
        assert "┃" in screen(), "the scrollbar shows while the transcript moves"
        app.pump(1.4)
        assert "┃" not in screen(), "the scrollbar goes away after a second"
        # Ctrl+Home goes to the start (the startup header stays at the top, as in Pi), Ctrl+End to the end.
        app.send(b"\x1b[1;5H")
        app.pump(0.4)
        assert "◆ bloodpie" in screen() and "question number 7" not in screen()
        app.send(b"\x1b[1;5F")
        app.pump(0.4)
        assert "Jump to latest message" not in screen()
        assert "question number 7" in screen()
        # Ctrl+Up goes to the prompt before the first row on screen.
        top_before = app.term.screen_lines()
        app.send(b"\x1b[1;5A")
        app.pump(0.4)
        assert app.term.screen_lines() != top_before
        assert "Jump to latest message" in screen()
        # A click on the marker goes back to the latest message.
        row, col = find_cell(app, "Jump to latest")
        mouse(app, 0, col, row)
        mouse(app, 0, col, row, release=True)
        app.pump(0.4)
        assert "Jump to latest message" not in screen()

        # A drag selects and the release copies.
        row, col = find_cell(app, "question number 7")
        mouse(app, 0, col, row)
        mouse(app, 32, col + 7, row)
        mouse(app, 0, col + 7, row, release=True)
        app.pump(0.4)
        show("after a drag over a word", app.term.screen_lines())
        assert copied(app) == "question", copied(app)
        assert "Copied!" in screen()
        app.pump(1.3)
        assert "Copied!" not in screen(), "the message goes away"
        # A drag over rows copies them line by line.
        lines = app.term.screen_lines()
        mouse(app, 0, col + 9, row)
        mouse(app, 32, 3, row + 2)
        mouse(app, 0, 3, row + 2, release=True)
        app.pump(0.4)
        want = lines[row][col + 9:] + "\n" + lines[row + 1] + "\n" + lines[row + 2][:4]
        assert copied(app) == want, (copied(app), want)
        # A double click takes the word, a triple click the line.
        mouse(app, 0, col + 10, row)
        mouse(app, 0, col + 10, row, release=True)
        mouse(app, 0, col + 10, row)
        mouse(app, 0, col + 10, row, release=True)
        app.pump(0.3)
        assert copied(app) == "number", copied(app)
        mouse(app, 0, col + 10, row)
        mouse(app, 0, col + 10, row, release=True)
        app.pump(0.3)
        assert copied(app) == lines[row].rstrip(), copied(app)
        # Escape lets go of the selection.
        app.send(b"\x1b")
        app.pump(0.4)

        # Ctrl+Shift+F searches the transcript.
        app.send(b"\x1b[102;6u")
        app.wait_screen("Find in transcript")
        app.send(b"number 3")
        app.wait_screen("1/2")
        show("searching", app.term.screen_lines())
        assert "question number 3" in screen(), "the match is brought into view"
        app.send(b"\r")
        app.wait_screen("2/2")
        app.send(b"\r")
        app.wait_screen("1/2")
        app.send(b"zzz")
        app.wait_screen("No matches")
        app.send(b"\x1b")
        app.pump(0.5)
        assert "No matches" not in screen() and "╭──" not in "\n".join(app.term.screen_lines()[:3])
        app.quit()
    finally:
        if app.proc.poll() is None:
            app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def case_host(binary):
    """Progress, status reports, links and the cursor, as the terminal is told."""
    home = make_home({"terminal": {"showTerminalProgress": True}})
    link = b"\x1b]8;;https://example.com/docs\x1b\\"
    for mode in ("fullscreen", "regular"):
        app = App(binary, home, "xterm", {"PI_PROGRAM_STATUS": "1", "PI_HYPERLINKS": "1"}, args=["--tui-mode", mode])
        try:
            app.wait_screen("Enter sends")
            assert b"\x1b]7501;?" not in app.out, "the terminal is not asked when the answer is given"
            app.wait_out(b"\x1b]7501;state=idle:app=bloodpie\x1b\\")
            app.ask("read https://example.com/docs. then stop", "then stop")
            app.pump(0.5)
            assert b"\x1b]9;4;3\x07" in app.out, "progress runs with the turn"
            assert b"\x1b]9;4;0\x07" in app.out, "progress ends with the turn"
            assert b"\x1b]7501;state=working:app=bloodpie" in app.out
            assert b"\x1b]7501;state=done:app=bloodpie" in app.out
            assert link in app.out, f"{mode}: the address is a link, without the full stop"
            # The cursor is drawn in the frame; the terminal's own stays hidden.
            assert not app.term.cursor_shown
            app.quit()
            assert b"\x1b]7501;state=clear\x1b\\" in app.out, "the status is cleared at exit"
            assert app.term.cursor_shown, "the cursor is given back"
        finally:
            if app.proc.poll() is None:
                app.proc.kill()
    shutil.rmtree(home, ignore_errors=True)
    # Without the override the terminal is asked, and its answer starts the reports.
    home = make_home({"showHardwareCursor": True})
    app = App(binary, home, "xterm", {})
    app.status_reply = True
    try:
        app.wait_screen("Enter sends")
        assert b"\x1b]7501;?\x1b\\" in app.out
        app.wait_out(b"\x1b]7501;state=idle:app=bloodpie\x1b\\")
        assert b"\x1b]9;4;" not in app.out, "no progress unless the setting asks"
        assert b"\x1b]8;;" not in app.out, "a plain xterm is not sent links"
        app.pump(0.3)
        assert app.term.cursor_shown, "showHardwareCursor keeps the terminal's cursor"
        app.quit()
    finally:
        if app.proc.poll() is None:
            app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def theme_json(name, accent, appearance="dark"):
    """A valid theme: every token the app requires, in grey, with one accent."""
    source = Path(__file__).resolve().parent.parent.joinpath("tui.blood").read_text()
    listed = re.search(r"pub fn theme_tokens\(\) -> Vec<str> \{\n\s*\[(.*?)\]\n", source, re.S).group(1)
    colors = {token: "#808080" for token in re.findall(r'"([A-Za-z0-9]+)"', listed)}
    colors["accent"] = accent
    # Editor border uses thinkingOff at default Off level (Pi theme token).
    colors["thinkingOff"] = accent
    return json.dumps({"name": name, "appearance": appearance, "colors": colors})


def colours(data):
    return set(re.findall(rb"38;2;\d+;\d+;\d+", bytes(data)))


def started(binary, home, args=(), ground=None, env=None):
    app = App(binary, home, "xterm", dict({"COLORTERM": "truecolor"}, **(env or {})), args=args)
    app.ground_reply = ground
    app.wait_screen("Enter sends")
    app.pump(0.4)
    return app


def case_theme(binary):
    """Themes: the terminal's background, the picker's preview, edits to the file."""
    home = make_home({})
    themes = Path(home, ".bloodpie/agent/themes")
    themes.mkdir(parents=True)
    (themes / "file-one.json").write_text(theme_json("ocean", "#ff00ff"))
    magenta, green = b"38;2;255;0;255", b"38;2;0;255;127"
    apps = []
    try:
        dark = started(binary, home, ["--use-theme", "dark"])
        apps.append(dark)
        light = started(binary, home, ["--use-theme", "light"])
        apps.append(light)
        dark_set, light_set = colours(dark.out), colours(light.out)
        assert dark_set and light_set and dark_set != light_set, (dark_set, light_set)
        light.quit()

        # No theme setting means system: the terminal is asked and its answer decides.
        on_light = started(binary, home, ground=b"\x1b]11;rgb:ffff/ffff/ffff\x1b\\")
        apps.append(on_light)
        assert b"\x1b]11;?\x1b\\" in on_light.out and b"\x1b[?2031h" in on_light.out
        assert colours(on_light.out) == light_set, "a light terminal gets the light theme from the first frame"
        on_light.quit()
        assert b"\x1b[?2031l" in on_light.out
        on_dark = started(binary, home, ground=b"\x1b]11;rgb:1e1e/1e1e/2e2e\x1b\\")
        apps.append(on_dark)
        assert colours(on_dark.out) == dark_set
        # The terminal turns light while the app runs.
        mark = len(on_dark.out)
        on_dark.send(b"\x1b[?997;2n")
        on_dark.pump(0.8)
        assert colours(on_dark.out[mark:]) & (light_set - dark_set), "the theme follows the terminal's report"
        on_dark.quit()
        # A terminal that says nothing is read from COLORFGBG.
        by_env = started(binary, home, env={"COLORFGBG": "0;15"})
        apps.append(by_env)
        assert colours(by_env.out) == light_set
        by_env.quit()
        # A light/dark pair picks by the terminal as well.
        pair = started(binary, home, ["--use-theme", "ocean/dark"], ground=b"\x1b]11;rgb:ffff/ffff/ffff\x1b\\")
        apps.append(pair)
        assert magenta in pair.out
        pair.quit()

        # The picker shows the highlighted theme at once and Escape takes it back.
        app = dark
        app.send(b"/settings\r")
        app.wait_screen("Settings")
        app.send(b"theme")
        app.wait_screen("/ theme")
        app.send(b"\r")
        app.wait_screen("ocean")
        show("the theme picker", app.term.screen_lines())
        assert magenta not in app.out
        app.send(b"ocean")
        app.wait_out(magenta)
        mark = len(app.out)
        app.send(b"\x1b")
        app.pump(0.8)
        after = colours(app.out[mark:])
        assert magenta not in after and after & dark_set, "Escape puts the old theme back"
        assert json.loads(Path(home, ".bloodpie/agent/settings.json").read_text()).get("theme") is None
        # Enter keeps it, from that moment and in the settings.
        app.send(b"/settings\r")
        app.wait_screen("Settings")
        app.send(b"theme")
        app.wait_screen("/ theme")
        app.send(b"\r")
        app.wait_screen("ocean")
        app.send(b"ocean")
        app.pump(0.3)
        mark = len(app.out)
        app.send(b"\r")
        app.wait_screen("theme: ocean")
        assert "applies on restart" not in "\n".join(app.term.screen_lines())
        assert json.loads(Path(home, ".bloodpie/agent/settings.json").read_text())["theme"] == "ocean"
        # An edit to the theme's file shows without a restart.
        (themes / "file-one.json").write_text(theme_json("ocean", "#00ff7f"))
        app.wait_out(green, timeout=6)
        # A broken edit keeps the last good colours and says so.
        mark = len(app.out)
        (themes / "file-one.json").write_text('{"name": "ocean", "colors": {}}')
        app.wait_screen("not reloaded", timeout=6)
        show("after a broken edit", app.term.screen_lines())
        assert magenta not in app.out[mark:]
        app.quit()
    finally:
        for app in apps:
            if app.proc.poll() is None:
                app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


def resize(app, rows, cols):
    import signal
    app.term = Term(rows, cols)
    fcntl.ioctl(app.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    os.killpg(os.getpgid(app.proc.pid), signal.SIGWINCH)
    app.pump(1.0)


def case_resize(binary):
    """A new window size redraws fullscreen and replays the regular screen."""
    for mode in ("fullscreen", "regular"):
        home = make_home({})
        app = App(binary, home, "xterm", {}, args=["--tui-mode", mode])
        try:
            app.wait_screen("Enter sends")
            for n in range(1, 4):
                app.ask(f"question number {n}", f"question number {n}")
            mark = len(app.out)
            resize(app, 20, 90)
            show(f"{mode} after a resize to 90 by 20", app.term.screen_lines())
            lines = app.term.screen_lines()
            assert any(line.startswith("╭" + "─" * 88 + "╮") for line in lines), "the editor takes the new width"
            assert any("question number 3" in line for line in lines)
            if mode == "regular":
                assert b"\x1b[2J\x1b[H\x1b[3J" in app.out[mark:], "the regular screen starts over at a new size"
                assert any("question number 1" in line for line in app.term.all_lines())
            app.ask("after the resize", "faux(faux-1): after the resize")
            app.quit()
        finally:
            if app.proc.poll() is None:
                app.proc.kill()
            shutil.rmtree(home, ignore_errors=True)


def case_signal(binary):
    """SIGTERM and SIGHUP leave the terminal as it was found."""
    import signal
    for sig, env in ((signal.SIGTERM, {}), (signal.SIGHUP, {}), (signal.SIGTERM, TMUX)):
        home = make_home({})
        app = App(binary, home, "xterm", env)
        try:
            app.wait_screen("Enter sends")
            assert app.term.in_alt
            os.kill(app.proc.pid, sig)
            deadline = time.monotonic() + 10
            while app.proc.poll() is None and time.monotonic() < deadline:
                app.pump(0.05)
            app.pump(0.3)
            assert app.proc.poll() is not None, f"still running after {sig.name}"
            tail = bytes(app.out[-400:])
            assert not app.term.in_alt, f"{sig.name}: the alternate screen is left; last bytes {tail!r}"
            assert app.term.cursor_shown, f"{sig.name}: the cursor is given back; last bytes {tail!r}"
            if env:
                assert b"\x1b[?1002l" in app.out and b"\x1b[?1000l" in app.out, f"{sig.name}: the mouse is given back under tmux"
            else:
                assert b"\x1b[?1003l" in app.out and b"\x1b[?1006l" in app.out, f"{sig.name}: the mouse is given back"
            assert app.term.wrap, f"{sig.name}: lines wrap again"
            assert b"\x1b[?2031l" in app.out, f"{sig.name}: theme reports are switched off"
        finally:
            if app.proc.poll() is None:
                app.proc.kill()
            shutil.rmtree(home, ignore_errors=True)


def case_bindings(binary):
    """keybindings.json moves the fullscreen actions to other keys."""
    home = make_home({})
    Path(home, ".bloodpie/agent/keybindings.json").write_text(json.dumps({
        "tui.altScreen.top": "ctrl+t", "tui.altScreen.bottom": "ctrl+b", "tui.altScreen.halfPageUp": "ctrl+u"}))
    app = App(binary, home, "xterm", {})
    try:
        app.wait_screen("Enter sends")
        for n in range(1, 8):
            app.ask(f"question number {n}", f"question number {n}")
        screen = lambda: "\n".join(app.term.screen_lines())
        app.send(b"\x1b[1;5H")
        app.pump(0.4)
        assert "Jump to latest" not in screen(), "Ctrl+Home is no longer the key for the top"
        app.send(b"\x15")
        app.pump(0.4)
        assert "↓ Jump to latest message · Ctrl+B" in screen(), "half a page up, and the marker names the new key"
        assert "question number 1" not in screen()
        app.send(b"\x14")
        app.pump(0.4)
        assert "◆ bloodpie" in screen() and "question number 7" not in screen()
        app.send(b"\x02")
        app.pump(0.4)
        assert "Jump to latest" not in screen()
        app.quit()
    finally:
        if app.proc.poll() is None:
            app.proc.kill()
        shutil.rmtree(home, ignore_errors=True)


TMUX = {"TMUX": "/tmp/tmux-1000/default,1234,0", "TMUX_PANE": "%0"}
CASES = {
    "regular-xterm": lambda b: case_regular(b),
    "regular-tmux": lambda b: case_regular(b, "tmux-256color", TMUX),
    "fullscreen-xterm": lambda b: case_fullscreen(b),
    "fullscreen-tmux": lambda b: case_fullscreen(b, "tmux-256color", TMUX, muxed=True),
    "fullscreen-keys": case_fullscreen_keys,
    "resize": case_resize,
    "signal": case_signal,
    "bindings": case_bindings,
    "host": case_host,
    "theme": case_theme,
    "resume-hint": case_resume_hint,
    "flag": case_flag,
}


def main():
    binary = sys.argv[1]
    names = sys.argv[2:] or list(CASES)
    for name in names:
        print(f"=== {name}")
        CASES[name](binary)
        print(f"ok {name}")
    print("ALL SCREEN CASES PASSED")


if __name__ == "__main__":
    main()
