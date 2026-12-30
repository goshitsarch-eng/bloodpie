# Bloodpie engineering progress

Integration branch `claude/mission` is merged into `main` after suite verification. Last updated 2026-12-29 at `9347391`.

## Build and test workflow

- **Never compile Blood on the owner's laptop.** Full `bloodpie` builds previously peaked at 20.5 GiB and crashed it. All Blood compilation and tests run on AWS (`bloodpie-dev`, `us-west-2`, Ubuntu 26.04, Blood 0.0.25) via `~/bloodpie-aws/agentrun.sh`.
- Release packaging uses `scripts/release-linux.sh` (Ubuntu 22.04 container, glibc 2.34) and `scripts/test-packages.sh`.
- AWS only (no GitHub Actions runners). Ask before adding billable machines.

## Pi parity programme (through `9347391`)

Goal: coding-agent feature parity with Pi v1.12.0 across CLI, terminal app, and desktop app.

**Out of scope:** Chord as a product, Pi Roam, and hosted Durable sessions.

All three planned waves plus final wiring sweeps are merged on `claude/mission` and `main` at `9347391`:

- **Wave 1 (20/20 merged):** `hardening` (`3d73308`), `modelsjson` (`3d73308`), `skills` (`3d73308`, follow-up `1ca5a11`), `cliflags` (`d0fa781`), `settings` (`ee0e802`), `agentloop` (`5ec0f6f`/`c6b3577`), `schema` (`6264047`), `compaction` (`f411843`), `tuiterm` (`d99a526`), `tools` (`69f8c36`, plus memory fix `021e2ef`), `mcpclient` (`8bd69aa`), `providers` (`08dfe7b`), `guichat` (`658a189`), `sessiontree` (`e2ace8e`), `extapi` (`693489c`), `tuiview` (`1dcb752`), `codemode` (`e6d0fd5`), `clicmds` (`aba9cd9`), `events` (`3056d95`), `tuiinput` (`b0b2ff7`).
- **Wave 2 (11/11 merged):** `distribution` (`0f28265`), `packages` (`fecac11`), `telemetry` (`d1e7e32`), `corewire` (`072366c`), `guipanels` (`d3e5d77`), `runtime` (`263be32`), `tuipickers` (`0290c54`), `envremote` (`dd0ccb8`), `evals` (`9cbeea4`), `aiwire` (`b8b2a0f`), `extui` (`f4e7bfc`).
- **Wave 3 (4/4 merged):** `exporthtml` (`437e74b`), `catalogfix` (`e487919`), `toolsfix` (`c7985e5`), `providersfix` (`50ab7b6`).
- **Final sweep (3/3 merged):** `docs` (`c44eb92`), `tuiwire` (`06a0b21`), `hostwire` (`9347391`).

See [PARITY.md](PARITY.md) for the row-by-row parity status and remaining gaps, and [CHANGELOG.md](CHANGELOG.md) for user-visible changes since preview `fd2041b`.

## Latest recorded test counts

| Check | Result | Source / note |
|---|---|---|
| Unit tests (`blood test`) | 1,147/1,147 | `hostwire` (`507977c`, same code as `9347391`) |
| Desktop tests (`build-gui.py --test`) | 85/85 | `hostwire` (`507977c`) |
| Session contracts (`scripts/test-session-contracts.py`) | 53/53 | `hostwire` (`507977c`) |
| End-to-end suite (`e2e.sh`, incl. `scripts/eval.sh`) | 8/8 (`eval`: 25/25) | `claude/mission` (`9347391`); `eval` 25/25 also in `hostwire` |
| Provider scenarios (`scripts/test-providers.py`) | 40/40 | `hostwire` (`507977c`) |
| Model and login checks | `test-models.py` and `test-login.py` pass | `hostwire` (`507977c`) |
| Extra PTY scripts | 5/5 (`test-screen.py`, `test-tuiview.py`, `test-tui-input.py`, `test-tui-pickers.py`, `test-extui.py`) plus `test-tui.py` | `hostwire` (`507977c`) |
| Desktop interaction script (`interact.sh`) | All checks pass | `claude/mission` (`9347391`) |
| Lint and persistence ratchet | `new findings: 0`; `No new swallowed errors or discarded persistence results` | `hostwire` (`507977c`), `tuiwire` (`b5be78e`) |
| Linux CLI packaging (`scripts/test-packages.sh`) | 7/7 pass (x86-64 `deb`/`rpm`/`tar.gz` + checksums) | `distribution` (`50f829e`); desktop/ARM64 package re-run pending |

## Key security fixes landed

- Catalog no longer loads `./catalog.json` from the working directory.
- Project trust gates MCP startup, `SYSTEM.md`/`APPEND_SYSTEM.md`, `.pi/`/`.bloodpie/` settings, skills, prompts, themes, extensions, and `keybindings.json` (R105). Project `sessionDir` is trusted-only (stricter than Pi).
- `models.json` is loaded from the agent directory only.
- Eliminated Lua source string splicing in extension hooks and Chord `/call`; extension load failures fail closed.
- Chord host requires a per-start bearer/cookie secret (`<store>.token`, `0600`), checks `Host`/`Origin`/`Sec-Fetch-Site`, sends CSP/security headers, restricts `/federate` to HTTPS or loopback with peer token, and locks the store file.
- `bloodpie env` uses hardened SSH options, `--`, owner-only `~/.bloodpie/known_hosts` with `scan`/`accept`/`forget`, stdin-fed `write`, and no local shell.
- MCP OAuth enforces SSRF endpoint checks (`mcp_auth.blood:check_endpoint`), symlink-resolved `auth.json.renew.lock` (B-33), whole-login deadline (B-129), 8 KiB HTTP error-body cap, and `0600` spill files.
- `auth.json` rewrites resolve symlinks before locking (B-33) and preserve existing POSIX mode bits at least `0600` (C-96; new files `0600`).
- HTML export XSS (E-91) fixed with strict escaping, raster-only image URIs (SVG rejected), script-safe JSON, and zero `innerHTML`.
- Private temporary keys are no longer written under fixed names in the working directory.

## Baseline measurements (historical, pre-parity)

Measured on the 4-vCPU AWS host comparing `9a9ba71` (2026-12-28) to `68fa889` (2026-12-29), cold build:

| Target | Peak memory | Time | Size |
|---|---|---|---|
| `bloodpie` | 20.50 -> 9.23 GiB | 127 -> 44 s | 13.12 -> 10.47 MB |
| `bloodpie-tui` | 2.53 -> 2.31 GiB | 12 -> 9 s | 9.15 -> 9.02 MB |
| `bloodpie-chord` | 0.74 -> 0.73 GiB | 4 -> 5 s | 2.58 -> 2.58 MB |

Runtime (offline provider, `68fa889`): `--version` 0.5 ms; one print-mode turn 13.7 ms; RPC idle 17.0 MiB / 0 ms CPU; RPC after 500 turns 17.9 MiB; TUI idle 17.2 MiB. Desktop (400 turns, software rendering): 170 -> 184 MB, flat descriptors/threads, 0 idle CPU. Re-measure after Wave 3 before citing as current.

## Not verified live

- Live provider API calls (post Wave 1 to Wave 3), Anthropic WIF exchange, and Codex WebSocket against ChatGPT backend.
- Live MCP servers and OAuth flows (including `--timeout` and browser callbacks).
- Live SSH remotes (`bloodpie env`) and real clipboard utilities (`wl-copy`, `xsel`, `clip.exe`).
- Real Kitty/iTerm2/terminal emulators and physical desktop display/GPU sessions (GNOME, KDE, macOS, Windows).
- `scripts/test-roam.py` with Playwright after Chord hardening changes.
- Fresh `scripts/test-packages.sh` run on desktop and ARM64 packages at `9347391`.
- Podman `eval --suite docs` run (`docker.io/library/fedora:45` image is absent on the build host).
- Native macOS and Windows builds, runtime, packaging, signing, and notarization.
- Blood crypto/TLS remains pre-alpha and unaudited upstream.

## Platform status

| Platform | Compiles | Tests | Runs | Packaged | Signed |
|---|---|---|---|---|---|
| Linux x86-64, CLI/TUI | yes | yes (Ubuntu 22.04 and 26.04) | containers: Ubuntu 22.04/24.04, Debian 12, Fedora, Rocky 9 | tar.gz, deb, rpm | no |
| Linux x86-64, desktop | yes | yes (85 tests) | X11 (Xvfb) and Wayland (Weston, Mutter) software rendering; physical GPU unverified | tar.gz, deb, rpm (last built at `fd2041b`) | no |
| Linux ARM64, CLI/TUI | yes (cross) | session/provider/terminal tests on ARM hardware at `fd2041b` | ARM hardware; containers under QEMU | tar.gz, deb, rpm (last built at `fd2041b`) | no |
| Linux ARM64, desktop | yes (cross) | no | Apple M5 under Fedora, headless Mutter (software rendering by default) | tar.gz, deb, rpm (last built at `fd2041b`) | no |
| macOS arm64 / Intel, CLI/TUI | LLVM IR codegen only (needs a Mac) | no | no | no | no |
| Windows x64 / ARM64, TUI | LLVM IR codegen only | no | no | no | no |
| Windows x64 / ARM64, CLI | no (`std.os.Libc.poll` in `rpc_dispatch.blood`) | no | no | no | no |
| macOS and Windows desktop | not tried | no | no | no | no |

## Open follow-ups

- `cli.blood`: wire extra `bloodpie.env.Remote` SSH flags (`port`, `identity_file`, `config_file`, `control_path`, `disable_control_master`, `login_shell`) onto `env_plan`.
- `tuiapp.blood`: currently wires `HttpWithLimits` (`tuiapp.blood:5218`); switch to `HttpWithCodexWs` if live Codex WebSocket is wanted in the terminal app.
- `telemetry`: wire TUI, RPC, and desktop spans beyond print-mode structured telemetry.
- `rpc_dispatch.blood`: replace Unix-only `std.os.Libc.poll` in `watch_controls`/`rpc_await` (deferred because blocked `Stdio.read_in` is not interruptible by `CancelToken` under Blood 0.0.25 structured concurrency).
- `session.blood` / `agent.blood`: persist `Usage.cost_total_micro`/`cost_from_provider`, `Message.configured_model`, D-74 custom header fields, and `tool_search` loaded tools (B-181); re-apply `service_tier` pricing inside `agent.blood` `usage_with_cost`.
- `pkg/tui`: wrap `rt.flush` so `PI_TUI_WRITE_LOG` captures fullscreen diff bytes too.
- `compaction`: populate `firstKeptEntryId` in automatic `compaction_end` during a still-running turn.

## Needs the owner

- Decision on mentioning ISC-licensed `yaml` in `NOTICE.md` (not changed in this docs sweep).
- Apple Developer ID (notarization) and Windows code-signing certificate, if signed releases are wanted.
- Approval before renting a Mac host (24 h minimum, about $16) or an ARM test machine.
- Approval before running authorized live provider/MCP tests with real accounts.
