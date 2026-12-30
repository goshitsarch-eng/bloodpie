# Continue Bloodpie QA & Engineering

Handover guide for starting a fresh session without losing state. Always verify git, installed binaries, and AWS box status before acting on anything below.

## 1. Current State

- **Last verified code, QA, and installed release commit:** `ec54a8bf847426ddecef0cca2834e8b689c6f847` (short: `ec54a8b`)
  - *This file (`continue.md`) is a docs-only commit on top of `ec54a8b`; no code changed after `ec54a8b`.*
- **GitHub:** `https://github.com/goshitsarch-eng/bloodpie` — strictly `main`-only locally and on `origin`. No GitHub release has been published.
- **Stack:** Pure Blood `0.0.25` (`ui` / `tui`). No Rust, GPUI, Godot, Electron, or Tauri. GoshUI Carbon tokens (Apache-2.0) and bundled IBM Plex Sans/Mono TTFs. `wgpu-native 29.0.1.1`, glibc `>= 2.34`.
- **QA Verdict on `ec54a8b`:** `INCOMPLETE` strictly due to 2 unavailable physical display setups and 3 documented Blood `0.0.25` Linux `ui` limits (plus non-Linux OSes). **0 `FAIL`, 0 `PENDING`, 0 open functional/visual bugs.**
  - `109` unique cases: **`104 PASS`** (all on `ec54a8b`), **`5 BLOCKED`**.
  - `18` defects (`BUG-001`–`BUG-018`) fixed and retested `PASS` on `ec54a8b`.
- **Local Fedora ARM64 install:** `~/apps/bloodpie-0.1.0-linux-aarch64` and `~/apps/bloodpie-desktop-0.1.0-linux-aarch64` at `ec54a8b`, symlinked into `~/.local/bin/` (`SHA256SUMS` 8/8 OK). Previous `de5e83c` install backed up at `/home/gosh/bloodpie-releases/previous-install-de5e83c`.
- **AWS build box:** `i-0e6b0a1c4232681ac` (`r8i.4xlarge`) — scratch dirs cleaned and **stopped**.

## 2. First Five Minutes (Verify Live State)

```bash
# 1. Repository & branch state
cd /home/gosh/bloodpie-work
git status -sb
git branch -a
git log --oneline -n 8
git ls-remote --heads origin

# 2. Local ARM64 install
bloodpie --version
ls -la ~/.local/bin/bloodpie*

# 3. AWS build box state (re-run `aws login` only if credentials expired)
/home/gosh/bloodpie-aws/box.sh status

# 4. QA ledger summary
cat /home/gosh/bloodpie-research/qa-ledger/checkpoint.md
```

## 3. Rules & Environment Gotchas

- **Never compile Blood on this laptop.** All builds, tests, Xvfb, and PTY suites run on the AWS build box via `/home/gosh/bloodpie-aws/box.sh`.
- **Branch discipline:** Strictly `main`-only locally and on `origin`. Never force-push or rewrite history. Never publish/sign a GitHub release without explicit authorization.
- **Pure Blood only:** Keep `bloodpie-desktop` on Blood's native `ui` library.
- **Disposable QA profiles only:** Never touch `~/.bloodpie/agent/` or `/home/gosh/bloodpie`.
- **Stop AWS when idle:** Run `/home/gosh/bloodpie-aws/box.sh stop` after builds/QA finish. Ask before creating anything new that costs money on AWS.
- **AWS script gotchas:**
  - `pull.sh` requires `/home/ubuntu/...` (never `~/...`).
  - Pass complex bash scripts to `box.sh run` using `base64 -w0` (avoids quoting breakage).
  - Write multi-suite runners to a file (`bash /tmp/script.sh`) instead of piping `base64 -d | bash` — child commands can consume `stdin` and skip later suites.
  - Use `set -eo pipefail` for builds, and `set -u` around `xdotool`/`grep` checks that can legitimately return non-zero.
  - Never use `pkill -f` matching the outer `bash -lc` command; kill explicit PIDs.
  - Outside the container, use default `clang` (do **not** export `BLOOD_CC=clang-19`).
  - Build CLI/TUI with `blood build bloodpie.main -o ...` and `blood build bloodpie.tuiapp.main -o ...` (not `main.blood`).
  - Build desktop with `python3 scripts/build-gui.py --test -o ...`.
  - Release packages (inside `~/rel` on AWS):
    ```bash
    FULL_SHA=$(cd ~/work && git rev-parse HEAD)
    cd ~/rel && git fetch ~/work "$FULL_SHA" && git checkout -qf FETCH_HEAD
    podman run --rm --platform linux/amd64 --security-opt label=disable \
      -e BLOODPIE_COMMIT="$FULL_SHA" \
      -v "$PWD:/src" \
      -v "bloodpie-release-store-amd64:/root/.blood" \
      -w /src \
      bloodpie-release:amd64 sh scripts/build-release.sh
    ```
- **Blood UI gotchas learned during QA:**
  - On Linux, Blood `ui` reports `Ctrl` shortcuts as `cmd: true` — register both `ui.Mods { ctrl: true }` and `ui.Mods { cmd: true }`.
  - Modal `carbon_dialog` sets `blocks_input: true`, so `confirm`/`select` need explicit `v.key(...)` bindings, and `input`/`editor`/inline fields need explicit `cmds.focus(...)` to the exact `ui.Field` ID (including nested `.child("f")`).
  - Bundled IBM Plex TTFs lack `▸`, `▾`, `●`, `○`, `◦`, `✕` (use `>`, `v`, `•`, `·`, `–`, `×`, `›`) and box-drawing chars live in Mono, not Sans.
  - Lua extensions register commands at top level with `pi.registerCommand(name, { description = ..., handler = function(args, ctx) ... end })`.
  - X11 scaling responds to `Xft.dpi` via `xrdb -merge`, **not** `WINIT_X11_SCALE_FACTOR`.

## 4. Verified Results on `ec54a8b`

- **Build & test checks:**
  - `blood check`: `ok: check`
  - `persistence-lint`: OK; `lintnew`: PASS; `test-package`: 5/5 OK
  - `blood test`: **`1,148/1,148` PASS** (host + release container)
  - `build-gui.py --test`: **`91/91` PASS**
  - External suites: **15/15 PASS** (`test-providers`, `test-tui`, `test-screen`, `test-tuiview`, `test-tui-input`, `test-tui-pickers`, `test-extui`, `test-models`, `test-login`, `cpu-tui`, `cursor-check`, `persistence-lint`, `lintnew`, `test-package`, `blood-check`)
  - `interact.sh`: **`21/21` PASS** (`idle: 0 ticks / 10 s`, `201,360 kB` RSS; `idle after use: 0 ticks / 10 s`, `230,204 kB` RSS; `13` fds, `76` threads)
- **Interactive & visual checks verified:**
  - 61/61 headless matrix PNGs (`320×240` through simulated `3840×2160` = `7680×4320`, all Carbon themes, density, high contrast, zoom extremes, secondary views, dark/light).
  - Real X11 WM (`openbox` + `wmctrl`): 3× maximize (`1920×1061`) / restore (`1200×800`, byte-identical), left/right snap (`960×1040`), minimize/restore, live threshold resize sweep, `WM_DELETE_WINDOW` persistence (`1440×860`), `/open` persistence (`1480×880`), `Xft.dpi` `144` (150% → `1536×1050`) and `192` (200% → `1918×1055`).
  - Real Lua `ctx.ui` dialogs (`confirm` via `y` and `Tab`+`Enter`, `select` via `Down`+`Enter`, `input` auto-focus+`Enter`, editable `editor` auto-focus+`Enter`).
  - Live MCP (`Ping / reconnect`, `Disable`, `Exposure: deferred`, `Enable`), `Settings > General` toggles + relaunch persistence, `About > Copy path` clipboard, `Tree` (`Times`, `Ctrl+U`/`D`, `Shift+L` auto-focus+save), `Resume` (`Ctrl+S`/`N`/`P`), `Projects` invalid `Go` error, `Trust` prompt, `!echo` shell, `xterm` TUI thinking expand/collapse + `/model` picker.
  - Native Fedora ARM64 smoke: `bloodpie 0.1.0 (blood 0.0.25)`, `faux(faux-1): arm64 ec54a8b hello`, `CHANGELOG.md` bundled & rendered, `arm64-projects.png`, `arm64-changelog.png`, `arm64-tree.png`.
- **Recent fixes in `ec54a8b` (on top of `BUG-001`–`BUG-013`):**
  - `BUG-014` (`eceaffc`, `f04c99f`): `Tree` `Times` showed `"0 messages · just now"` and `"1 entries"` → extracted `session.age_text`, pluralized `"1 entry"`.
  - `BUG-015` (`eceaffc`): Lua `confirm`/`select` ignored keyboard hints → added `DialogMove`/`DialogToggleConfirm` and `v.key` bindings.
  - `BUG-016` (`eceaffc`): Lua `editor` was a static text box and dialogs didn't auto-focus → replaced with editable `input("ext_editor")`, honest `"Enter submit · Esc cancel"` hint, and `focus_ext_dialog` on `.Wake`.
  - `BUG-017` (`f04c99f`, `ec54a8b`): `Ctrl+*` shortcuts on `Tree`, `Resume`, `Scoped`, and `Thinking` missed `cmd: true` on Linux → added matching `cmd: true` bindings (+ `current.clone()`).
  - `BUG-018` (`f04c99f`): `Tree` `Shift+L` label bar missed `.child("f")` focus and left `Enter`/`Esc` bound to `TreeJump`/`BackToChat` → fixed focus ID and gated `Enter`/`Esc`.
- **Frozen `ec54a8b` AWS binary SHA-256s:**
  - `bloodpie`: `8050b125189dba0d1bec67abfa45e7c808a2bc2b44e8eeb66c91a52de2cf4f55`
  - `bloodpie-tui`: `cf65485113a3a8c38e4dfe46e64cbfff9ebf8d77f11f1aca10e9ee3250085f8e`
  - `bloodpie-desktop`: `4d6e80cb06a35f1bd5565e7c3e2404b8944bb876f9a83b9106e443da2d6ee0cb`

## 5. Next Steps (In Priority Order)

1. **Fix persistent extension notification redraw polling (minor perf issue):**
   - In `gui/main.blood:510`, whenever `app.core.ext_notifications` is non-empty, the loop enables `set_idle_wait_ms(250)` and calls `r.invalidate_all()` even when all notifications have `until_ms == 0` (manual dismiss only). Under software rendering (llvmpipe) that used `501 ticks / 5 s` until dismissed (normal idle is `0 ticks / 10 s`).
   - Change the condition to wake/redraw every 250 ms only while `ext_dialogs` is non-empty **or** at least one notification has `until_ms > 0`, and call `r.invalidate_all()` only when `prune_ext_notifications` actually removes an entry or an active dialog countdown changes seconds.
   - Add a regression check verifying idle CPU stays `0 ticks` with an un-dismissed `until_ms == 0` toast, rebuild on AWS, re-run affected suites, update the ARM64 install, and push `main`.
2. **Close remaining platform / hardware QA gaps (when hardware is available):**
   - `C-PROF-P-D5-4K`: test on a physical `3840×2160` HiDPI display.
   - `C-PROF-P-OSDPI`: test moving between physical monitors with mixed DPI scaling (125%–175%).
   - Non-Linux OSes: run the QA pass natively on macOS and Windows.
3. **Track upstream Blood `0.0.25` Linux `ui` limits (do not fake as PASS):**
   - `C-A11Y-SR`: no `atk`/`at-spi` linked (confirmed via `ldd bloodpie-desktop`).
   - `C-IME-WL`: no `ibus`/`fcitx` Wayland IME linked.
   - `C-DND-LINUX`: no Linux file drag-and-drop events exposed.
4. **Release step (only when explicitly authorized by the owner):**
   - Sign, notarize, and publish release artifacts from the exact verified commit, keeping `main` clean.

## 6. Key Local Paths

- **Repo:** `/home/gosh/bloodpie-work`
- **AWS helpers:** `/home/gosh/bloodpie-aws/{box.sh,pull.sh}`
- **Installed ARM64 release:** `/home/gosh/bloodpie-releases/ec54a8b/release-arm64/` (backup: `/home/gosh/bloodpie-releases/previous-install-de5e83c/`)
- **QA ledger & evidence:** `/home/gosh/bloodpie-research/qa-ledger/` (`checkpoint.md`, `results.csv`, `defects.csv`, `cases.csv`, `inventory.csv`, `profiles.csv`, `evidence/frozen-ec54a8b/`)
- **Reusable QA scripts:** `/home/gosh/bloodpie-research/qa-ledger/frozen_{1_matrix,2_wm_dpi,3_deep_workflows,4_interactive}.sh`
- **Prior handover (historical):** `/home/gosh/bloodpie-research/HANDOVER.md`
