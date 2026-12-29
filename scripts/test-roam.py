"""Browser smoke test. Requires Python Playwright and Chrome or Chromium."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from playwright.sync_api import sync_playwright, expect


def run(binary, tmp, browser):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    store = Path(tmp, "store.json")
    env = dict(CHORD_PORT=str(port), CHORD_STORE=str(store), HOME=tmp)
    proc = subprocess.Popen([binary], cwd=tmp, env=env)
    try:
        page = browser.new_page(viewport={"width": 1024, "height": 640})
        errors = []
        page.on("pageerror", lambda err: errors.append(err))
        page.set_default_timeout(4000)
        for _ in range(50):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.1):
                    break
            except OSError:
                time.sleep(.05)
        # Every request needs the secret the host made at its start: without
        # it there is no page and no data, with the sign-in link there is.
        token_file = Path(str(store) + ".token")
        signin = f"{base}/?token={token_file.read_text().strip()}"
        assert token_file.stat().st_mode & 0o777 == 0o600
        assert page.request.get(base + "/docs").status == 401
        assert page.goto(base).status == 401
        assert page.goto(signin).status == 200
        assert page.url == base + "/"
        page.click("#first")
        name = "Launch notes + café"
        page.fill("#newid", name)
        page.click("#confirm")
        expect(page.locator("#title")).to_have_text(name)
        page.fill("#body", "First draft\n第二行")
        page.keyboard.press("Control+s")
        expect(page.locator("#msg")).to_have_text("Saved")
        assert store.stat().st_mode & 0o777 == 0o600
        page.reload()
        page.fill("#search", "missing")
        expect(page.locator("#list")).to_have_text("No matches")
        page.fill("#search", "café")
        page.click(".item")
        expect(page.locator("#body")).to_have_value("First draft\n第二行")
        page.set_viewport_size({"width": 375, "height": 720})
        page.emulate_media(color_scheme="dark")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        other = browser.new_page()
        other.goto(signin)
        other.click(".item")
        other.fill("#body", "Second draft")
        other.click("#save")
        expect(other.locator("#msg")).to_have_text("Saved")
        page.fill("#body", "Unsaved")
        page.click("#save")
        expect(page.locator("#msg")).to_contain_text("conflict")
        expect(page.locator("#body")).to_have_value("Unsaved")
        assert json.loads(store.read_text())["docs"][0]["body"] == "Second draft"
        assert page.request.put(base + "/docs/bad", data="{").status == 400
        store.rename(store.with_suffix(".bak"))
        store.mkdir()
        other.fill("#body", "Cannot persist")
        other.click("#save")
        expect(other.locator("#save")).to_be_enabled()
        assert page.request.get(base + "/docs/Launch%20notes%20%2B%20caf%C3%A9").json()["body"] == "Second draft"
        assert not errors, errors
    finally:
        proc.terminate()
        proc.wait(timeout=5)
    store.rmdir()
    store.write_text("{broken")
    assert subprocess.run([binary, "list"], cwd=tmp, env=env).returncode != 0


if __name__ == "__main__":
    binary = Path(sys.argv[1] if len(sys.argv) > 1 else "./bloodpie-chord").resolve()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        run(binary, tmp, browser)
        browser.close()
    print("Passed browser editing, mobile layout, conflicts and persistence checks")
