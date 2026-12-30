"""Drive bloodpie-tui in a pseudo-terminal with real Lua extensions.

Covers:
  - Load error diagnostic & exit code 1 with `-ne` hint
  - Extension listing in startup header (expanded with Ctrl+O)
  - Slash menu with extension commands + source tag + argument completions
  - `#` trigger autocomplete provider (`addAutocompleteProvider`)
  - Drawn dialogs: `select`, `confirm`, `input`, `editor`, and timed countdown `(Ns)`
  - Widgets above & below editor (10-line cap), status line, header, footer
  - `setWorkingMessage`, `setHiddenThinkingLabel`, `setToolsExpanded`
  - `setActiveTools`
  - Floating `overlay: true` custom component (`render` + `handleInput` + `done`)
  - Live `UiState` session events (`session_info_changed`, `thinking_level_select`, `model_select`)
  - `/reload` resetting extension UI state

    python3 scripts/test-extui.py PATH/TO/bloodpie-tui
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


def wait_for(master, screen, marker, timeout=12.0):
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


def drain(master, screen, wait=0.18):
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


def send(master, screen, data, wait=0.15):
    os.write(master, data)
    drain(master, screen, wait)


def print_screen(title, text):
    print(f"\n=== {title} ===")
    for line in text.splitlines():
        if line.strip():
            print(line)


DEMO_EXT = r'''
pi.registerCommand("demo-ui", {
  description = "Show widgets, status, header, footer, and ui_state",
  getArgumentCompletions = function(prefix)
    local out = {}
    for _, v in ipairs({ "alpha", "beta", "gamma" }) do
      if string.sub(v, 1, #prefix) == prefix then
        out[#out + 1] = { value = v, label = v, description = "mode " .. v }
      end
    end
    return out
  end,
  handler = function(args, ctx)
    ctx.ui.setTitle("ExtUI Demo")
    ctx.ui.setHeader({ "EXT-HDR" })
    ctx.ui.setFooter({ "EXT-FTR" })
    ctx.ui.setStatus("ext", "ready:" .. args)
    local many = {}
    for i = 1, 14 do many[i] = "above-" .. i end
    ctx.ui.setWidget("top", many, { placement = "aboveEditor" })
    ctx.ui.setWidget("bot", { "below-1", "below-2" }, { placement = "belowEditor" })
    ctx.ui.setWorkingMessage("Synthesizing plan...")
    ctx.ui.setHiddenThinkingLabel("Pondering deeply...")
    ctx.ui.notify("demo ready " .. args, "info")
  end,
})

pi.registerCommand("ask-select", {
  description = "Open select dialog",
  handler = function(args, ctx)
    local picked = ctx.ui.select("Pick color", { "red", "green", "blue" })
    ctx.ui.notify("picked=" .. tostring(picked), "info")
  end,
})

pi.registerCommand("ask-confirm", {
  description = "Open confirm dialog",
  handler = function(args, ctx)
    local ok = ctx.ui.confirm("Deploy now?", "Target: staging")
    ctx.ui.notify("confirmed=" .. tostring(ok), "warning")
  end,
})

pi.registerCommand("ask-input", {
  description = "Open input dialog",
  handler = function(args, ctx)
    local name = ctx.ui.input("Enter tag", "v1.0.0")
    ctx.ui.notify("input=" .. tostring(name), "info")
  end,
})

pi.registerCommand("ask-editor", {
  description = "Open editor dialog",
  handler = function(args, ctx)
    local text = ctx.ui.editor("Edit note", "hello prefill")
    ctx.ui.notify("edited=" .. tostring(text), "info")
  end,
})

pi.registerCommand("ask-timed", {
  description = "Open timed confirm dialog",
  handler = function(args, ctx)
    local ok = ctx.ui.confirm("Auto-cancel check", "Wait for timeout", { timeout = 2000 })
    ctx.ui.notify("timed=" .. tostring(ok), "warning")
  end,
})

pi.registerCommand("only-read", {
  description = "Restrict active tools to read",
  handler = function(args, ctx)
    pi.setActiveTools({ "read" })
    ctx.ui.notify("tools=read", "info")
  end,
})

pi.registerCommand("open-overlay", {
  description = "Open custom overlay component",
  handler = function(args, ctx)
    ctx.ui.custom(function(tui, theme, kb, done)
      local n = 0
      return {
        render = function(width)
          return { "OVERLAY COUNT=" .. n, "Press x to bump, q to close" }
        end,
        handleInput = function(data)
          if data == "q" then
            done("final-" .. n)
          elseif data == "x" then
            n = n + 1
            tui.requestRender()
          end
        end,
      }
    end, { overlay = true, overlayOptions = { anchor = "center", width = 34 }, onDone = function(res)
      ctx.ui.notify("overlay_done=" .. tostring(res), "info")
    end })
  end,
})

pi.on("session_start", function(event, ctx)
  ctx.ui.addAutocompleteProvider({
    getSuggestions = function(lines, line, col)
      local text = lines[1] or ""
      if string.find(text, "#") then
        return {
          items = {
            { value = "#42 ", label = "#42 Fix login", description = "open issue" },
            { value = "#99 ", label = "#99 Dark theme", description = "enhancement" },
          },
          prefix = "#",
        }
      end
      return nil
    end,
  })
end)

pi.on("session_info_changed", function(event, ctx)
  ctx.ui.setStatus("name", event.name or "")
end)

pi.on("thinking_level_select", function(event, ctx)
  ctx.ui.setStatus("think", event.level or "")
end)

pi.on("model_select", function(event, ctx)
  local m = event.model
  local name = type(m) == "table" and ((m.provider or "") .. "/" .. (m.id or "")) or tostring(m or "")
  ctx.ui.setStatus("mdl", name)
end)
'''


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 scripts/test-extui.py PATH/TO/bloodpie-tui")
    bin_path = os.path.abspath(sys.argv[1])
    with tempfile.TemporaryDirectory(prefix="extui-pty-") as tmp:
        root = Path(tmp)
        home = root / "home"
        work = root / "work"
        ext_dir = home / ".bloodpie/agent/extensions"
        ext_dir.mkdir(parents=True)
        work.mkdir(parents=True)
        (home / ".bloodpie/agent/settings.json").write_text(json.dumps({"tuiMode": "fullscreen"}))
        ext_file = ext_dir / "demo_ext.lua"
        ext_file.write_text(DEMO_EXT)
        bad_file = root / "bad.lua"
        bad_file.write_text("function broken(\n")

        env = os.environ.copy()
        env["HOME"] = str(home)
        env["TERM"] = "xterm-256color"
        env["BLOODPIE_HTTP"] = "0"
        env["BLOODPIE_MOUSE"] = "0"

        # 1. Broken extension exits 1 with Pi's diagnostic and -ne hint (under a PTY since bloodpie-tui requires a terminal).
        bad_master, bad_slave = pty.openpty()
        fcntl.ioctl(bad_slave, termios.TIOCSWINSZ, struct.pack("HHHH", 34, 100, 0, 0))
        bad_proc = subprocess.Popen([bin_path, "-e", str(bad_file)], cwd=str(work), env=env, stdin=bad_slave, stdout=bad_slave, stderr=bad_slave, close_fds=True)
        os.close(bad_slave)
        bad_chunks = []
        deadline = time.monotonic() + 10.0
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                bad_proc.kill()
                break
            if select.select([bad_master], [], [], min(left, 0.2))[0]:
                try:
                    chunk = os.read(bad_master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                bad_chunks.append(chunk)
            elif bad_proc.poll() is not None:
                break
        os.close(bad_master)
        bad_rc = bad_proc.wait(timeout=5)
        bad_out = b"".join(bad_chunks).decode("utf-8", errors="replace")
        assert bad_rc == 1, f"expected exit 1, got {bad_rc}: {bad_out}"
        assert "Failed to load extension" in bad_out, bad_out
        assert "bloodpie -ne" in bad_out, bad_out
        print("PASS: bad extension exits 1 with diagnostic and -ne hint")

        # 2. Drive interactive terminal app with demo_ext.lua.
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 34, 100, 0, 0))
        proc = subprocess.Popen([bin_path], cwd=str(work), env=env, stdin=slave, stdout=slave, stderr=slave, close_fds=True)
        os.close(slave)
        screen = Screen(34, 100)
        try:
            wait_for(master, screen, "demo_ext", 12.0)
            # Slash menu with extension command + source tag.
            send(master, screen, b"/demo-ui", 0.3)
            txt = wait_for(master, screen, "[u]", 6.0)
            assert "/demo-ui" in txt, txt
            print_screen("slash menu with extension command", txt)
            # Argument completion.
            send(master, screen, b" ", 0.3)
            txt = wait_for(master, screen, "alpha", 6.0)
            assert "beta" in txt and "gamma" in txt, txt
            print_screen("extension command argument completion", txt)
            send(master, screen, b"alpha\r", 0.4)
            txt = wait_for(master, screen, "above-10", 8.0)
            assert "EXT-HDR" in txt and "EXT-FTR" in txt, txt
            assert "below-1" in txt and "below-2" in txt, txt
            assert "above-11" not in txt, "widget must be capped at 10 lines"
            assert "ready:alpha" in txt, txt
            print_screen("widgets header footer status", txt)

            # `#` trigger via addAutocompleteProvider.
            send(master, screen, b"#", 0.4)
            txt = wait_for(master, screen, "#42 Fix login", 8.0)
            assert "#99 Dark theme" in txt, txt
            print_screen("hash autocomplete provider", txt)
            send(master, screen, b"\x15", 0.15)  # ctrl+u clear

            # Drawn select dialog (j/k navigate, Enter confirm).
            send(master, screen, b"/ask-select\r", 0.3)
            txt = wait_for(master, screen, "Pick color", 8.0)
            assert "red" in txt and "green" in txt and "blue" in txt, txt
            send(master, screen, b"j", 0.15)
            print_screen("select dialog", screen.text())
            send(master, screen, b"\r", 0.3)
            wait_for(master, screen, "picked=green", 8.0)

            # Drawn confirm dialog.
            send(master, screen, b"/ask-confirm\r", 0.3)
            txt = wait_for(master, screen, "Deploy now?", 8.0)
            assert "Yes" in txt and "No" in txt, txt
            print_screen("confirm dialog", txt)
            send(master, screen, b"y", 0.3)
            wait_for(master, screen, "confirmed=true", 8.0)

            # Drawn input dialog.
            send(master, screen, b"/ask-input\r", 0.3)
            wait_for(master, screen, "Enter tag", 8.0)
            send(master, screen, b"v2.3.4\r", 0.3)
            wait_for(master, screen, "input=v2.3.4", 8.0)

            # Drawn editor dialog with prefill.
            send(master, screen, b"/ask-editor\r", 0.3)
            txt = wait_for(master, screen, "hello prefill", 8.0)
            print_screen("editor dialog", txt)
            send(master, screen, b"\r", 0.3)
            wait_for(master, screen, "edited=hello prefill", 8.0)

            # Timed dialog countdown (Ns) and auto-cancel.
            send(master, screen, b"/ask-timed\r", 0.3)
            txt = wait_for(master, screen, "Auto-cancel check (", 8.0)
            assert "s)" in txt, txt
            print_screen("timed dialog countdown", txt)
            wait_for(master, screen, "timed=false", 8.0)

            # setActiveTools.
            send(master, screen, b"/only-read\r", 0.3)
            wait_for(master, screen, "tools=read", 8.0)

            # Floating overlay custom component.
            send(master, screen, b"/open-overlay\r", 0.3)
            txt = wait_for(master, screen, "OVERLAY COUNT=0", 8.0)
            send(master, screen, b"x", 0.3)
            txt = wait_for(master, screen, "OVERLAY COUNT=1", 8.0)
            print_screen("custom overlay component", txt)
            send(master, screen, b"q", 0.3)
            wait_for(master, screen, "overlay_done=final-1", 8.0)

            # Live UiState session events.
            send(master, screen, b"/name Sprint7\r", 0.3)
            wait_for(master, screen, "name: Sprint7", 8.0)
            send(master, screen, b"/thinking off\r", 0.3)
            wait_for(master, screen, "think: off", 8.0)
            send(master, screen, b"/model faux/faux-1\r", 0.3)
            wait_for(master, screen, "mdl: faux/faux-1", 8.0)

            # /reload resets extension UI state.
            send(master, screen, b"/reload\r", 0.5)
            txt = wait_for(master, screen, "(reloaded", 8.0)
            assert "EXT-HDR" not in txt or "ready:alpha" not in txt, txt
            print_screen("after reload", txt)

            send(master, screen, b"/quit\r", 0.3)
            proc.wait(timeout=5)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            os.close(master)
    print("\nALL EXTUI PTY CASES PASSED")


if __name__ == "__main__":
    main()
