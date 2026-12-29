# Bloodpie engineering progress

Work happens on `claude/mission` and is fast-forwarded into `main` (which another agent also edits) once verified; the owner approved that. Last updated 2026-12-29.

## How to work on this

- **Never compile Blood on the owner's laptop.** A `bloodpie` build needed 20.5 GiB and was crashing it. Build on AWS.
- Build machine: `bloodpie-dev`, r8i.4xlarge (16 vCPU, 128 GiB) while the parity work runs in parallel, r8i.xlarge (4 vCPU, 32 GiB) otherwise, `us-west-2`, Ubuntu 26.04, Blood 0.0.25. Scripts live in `~/bloodpie-aws/` on the owner's machine: `box.sh start|run|sync|stop`, `provision.sh`, `gui-setup.sh`, `e2e.sh`, `cross-arm.sh`, `interact.sh` (drives the real window), `shots.sh`.
- Release: `scripts/release-linux.sh` builds and packages in an Ubuntu 22.04 container; `scripts/test-packages.sh` installs the packages in clean distributions.
- Tests that need a built binary: `scripts/test-session-contracts.py`, `scripts/test-providers.py`, `scripts/test-tui.py` (the TUI build).
- Don't run a build on the machine while the end-to-end tests run there: the 25-turn terminal test fails under load.
- AWS only (no GitHub Actions runners). Ask before adding billable machines.

## Done

- AWS build machine with idle shutdown (30 min), 12 h per-boot limit and a CloudWatch stop alarm.
- Baseline at `9a9ba71` (table below).
- One compiled copy of the agent per entry point instead of one per provider setup.
- Linux ARM64 cross-compiled from x86-64, command line and desktop. On real ARM hardware (Fedora, aarch64) the command-line build passed the session, provider and terminal tests, and a trial desktop build rendered a reply with software rendering (the GPU driver was not picked up).
- Desktop toolchain on the build machine: Clang 21, wgpu-native 29.0.1.1, software Vulkan, IBM Plex.
- Transcript, both apps: each tool call shows whether it worked, a summary, an edit's diff or the end of a command's output, and Ctrl+O shows all of it (`toolview.blood`); a resumed session shows the same. Text written before a tool call and the partial reply after Esc stay on screen. A provider's refusal reads as a sentence.
- A turn stopped with Esc is kept in the terminal and desktop apps, with its prompt and finished tool calls. RPC and print mode still discard it.
- The terminal app sets its cursor to the accent colour while it runs and restores it on exit; a light terminal's dark cursor was invisible on the app's dark background.
- The start screen lists what to type (`/login`, `@file`, `!cmd`) and stays up while only notices have appeared, so a first run with no model set up shows it in both apps instead of an empty window.
- `/resume` rows show the session's size and age instead of a filename, newest first, and name the project when it is another one. Both apps head each list with the same words.
- The working line shows how long the turn has run, and the spinner keeps moving while a provider or tool is silent. A ticker in the worker beats only during a job (10 times a second in the terminal, once on the desktop); idle CPU is still zero.
- `@` lists project files as it is typed. Code blocks are highlighted (`syntax.blood`), the desktop shows inline code and bold, and both show the git branch and how full the context is.

## Security fixes

Each has a regression test in `scripts/test-session-contracts.py` that fails on the previous build.

- `./catalog.json` overrode the installed catalog, so a cloned repository could send the user's API key to its own server. The catalog now comes from the agent directory, else from beside the executable.
- A project could act without being trusted: `--repl` started its MCP servers (commands) before asking; `mcp tools|resources|read|login|list --local` started them without asking; `SYSTEM.md` and `APPEND_SYSTEM.md` loaded even when trust was refused; `.pi/skills` and `.pi/settings.json` never prompted. The `trusted` parameter no longer has a default.

Still read from a project without trust, judged low risk: `AGENTS.md`/`CLAUDE.md` context files (as in Pi), `.bloodpie/keybindings.json`, `.bloodpie/codemode-store.json`. The `chord` server loads `chord-plugins/*.lua` from its working directory.

## Measurements (cold build, 4 vCPU)

`9a9ba71` (2026-12-28) and `68fa889` (2026-12-29) built the same way on the same machine, with the compile cache set aside and `blood check` run first.

| Target | Peak memory, before → after | Time, before → after | Size, before → after |
|---|---|---|---|
| `bloodpie` | 20.50 → 9.23 GiB | 127 → 44 s | 13.12 → 10.47 MB |
| `bloodpie-tui` | 2.53 → 2.31 GiB | 12 → 9 s | 9.15 → 9.02 MB |
| `bloodpie-chord` | 0.74 → 0.73 GiB | 4 → 5 s | 2.58 → 2.58 MB |

Type check 15 s / 1.6 GiB. Unit tests: 114 at the baseline, 158 now, plus 19 for the desktop app. Session contracts, provider scenarios, 24 offline scenarios, model picker, login and a 1,003-turn terminal session all pass.

`BLOOD_JOBS=1 BLOOD_THREADS=1 BLOOD_WORKERS=1` built `bloodpie` with a 5.8 GiB peak at `29024b9`, at more than twice the time. What is left is inherent size: 26k functions, with only `agent.run_tools` and `agent.run_hosted_traced` still compiled twice.

### Runtime (offline provider, full model catalog), before → after

| Measure | Result |
|---|---|
| `--version` | 0.5 ms |
| One print-mode turn | 13.5 → 13.7 ms |
| RPC idle memory | 17.4 → 17.0 MiB; 0 ms CPU over 10 s; `get_state` median 0.03 ms |
| RPC after 500 turns | 19.3 → 17.9 MiB |
| TUI idle | 17.5 → 17.2 MiB, no CPU, nothing written |

## Desktop app (`gui/`)

A native window over the same core as the terminal UI. Clicks and keys become terminal events handled by `tuiapp.handle_event`, and worker messages go through `tuiapp.step`, so commands, pickers, steering and sign-in are not written twice. Build with `python3 scripts/build-gui.py` (assembles a workspace under `dist/`; the root package stays standalone).

The release packages carry IBM Plex in `fonts/` beside the program. Without it, a system without Plex drew the tool marks and list arrows as empty boxes. The window has no colour fonts, so emoji are shown as plain marks; copying gives the original.

The sidebar shows how long ago each session was used and lists other projects. `/open DIR` opens a folder in a new window with its own trust decision.

### Projects, settings and session management

The first build a person tested had no way to change project or settings except typed commands. Added, each as its own screen in place of the conversation (`gui/pages.blood`, logic in `gui/actions.blood`, styles in `gui/theme.blood`):

- **Projects** (header button, Ctrl+Shift+O, `/open`): recent folders and a folder browser, since `ui.desktop` has no file dialog. Opening a folder starts a window on it and closes this one, because the process's working directory, trust and worker belong to one project; while a reply runs it asks first. Started from a menu (home folder, no terminal), the app returns to the last folder, and the first time opens on this screen.
- **Settings** (header button, Ctrl+,, `/settings`): General (theme, text size, session list, thinking, tool output, compaction, retries, steering and queue modes, cache warming, trust for new folders), Models (model and thinking level, searchable), Accounts (API keys and ChatGPT sign-in for every provider), Project (trust, instruction files, MCP servers, prompt commands), Shortcuts, About. Each control writes the same `settings.json` and `auth.json` as the terminal app; what only the window has goes in `desktop.json` (`gui/prefs.blood`).
- **Sessions**: search, and a menu per session to rename, delete, export, duplicate or compact. `tuiapp.rename_session` and `tuiapp.delete_session` are new; the terminal's Ctrl+D in `/resume` now uses the latter, which reports success only if the file is really gone (it used to count any run of `trash` as success). A rename of the open session during a reply waits for the reply to be saved, since the save refuses a file that changed under it.
- **Composer buttons**: Add file, Commands, Send, and Stop and Queue while a reply runs.
- **Trust**: a folder with its own tools and no decision gets a panel above the composer instead of a terminal prompt (`boot_state` takes `ask_trust: false` from the window).
- Light theme and four text sizes; every size in the window goes through `Look.pt`.

Checked by `rich-drive.sh` (24 checks with real clicks under Xvfb: each control against the file it writes, key saved to `auth.json` at mode 600 and absent from sessions, rename, delete, project switch, trust, Stop, Send) and the older `interact.sh` (22), both passing, plus screenshots of every screen in dark, light, narrow and largest text.

The built-in model list called Claude Sonnet 4.5 "Muse"; corrected.

The conversation sits in a column at most 880 wide. In a narrow window the header drops the name, then the folder, and the status bar drops the key hints. With no usable graphics adapter the app exits with a reason instead of retrying forever.

`tuiapp.blood` changed only by moving code into `boot_state`, `step` and `handle_event`. It was reindented, so merge with `git merge -Xignore-space-change`.

## RPC sessions

`--mode rpc` wrote a session only for `clone`: everything else was lost on exit. It now saves after each command, opens the session named by the usual flags, and resumes with tool calls and command output intact. One existing contract (`test_clone_creates_distinct_snapshots`) assumed turns after a clone were not saved; it now expects them in the clone, which is what Pi does, and still checks that a later clone leaves an earlier file alone.

## Long conversations

- After an automatic compaction the REPL and RPC modes kept the whole conversation, so **every later turn paid for another summary**. Print mode did the same on `--continue`. All modes now resume through `resume_context` (cli.blood), which drops what a checkpoint summarised.
- RPC ignored `compaction.enabled = false`.
- With compaction off, 1,000 RPC turns of 1.8 KB take 5.9 s, peak 50 MB, and leave a 4.0 MB session.

## Providers

Every earlier test used the offline echo provider, so the real wire formats had barely run. `scripts/test-providers.py BINARY` now serves all of them from a local server that misbehaves on purpose (40 scenarios). Fixed:

- **Google and Vertex: every tool call failed.** Streamed arguments were never read, and reasoning text was shown as part of the reply.
- **Two tool calls in one reply were merged** (OpenAI-compatible chat, Mistral, Bedrock): the model saw `unknown tool: bashbash`.
- A stream cut off part-way, an error sent mid-stream, an empty body or an HTML page passed for a finished reply with exit 0.
- Reaching the token limit went unreported (OpenAI chat, Anthropic, Google, Bedrock).
- A retried request printed the partial reply again. Print mode now writes only the final reply when its output is piped.

- A conversation too long for the model ended the turn, and every turn after it, until `/compact`. Older history is now summarized and the request sent again, within the window.

- Esc could not stop a request to a server that had stopped sending; the app stayed busy until the idle timeout, which can be an hour. The terminal and desktop apps also gave no sign that a reply was cut off at the token limit.

- In the desktop app, Chinese, Japanese and Korean text showed as empty boxes, and italics and links appeared as raw markup. The CJK fix picks one font by the locale: under a non-Korean locale, Hangul still shows as boxes if that font lacks it (Droid Sans Fallback does). This is a limit of the UI library's single fallback font, worth reporting upstream.

- When a session could not be saved (another process had changed it, or the file was not writable), RPC clients were told only on stderr and print mode dropped the finished reply. RPC now emits `session_save_failed`; print mode writes the reply and exits 1. The process that lost the race still saves nothing further to that file; `/clone` keeps its conversation.

- A long message scrolled sideways in the terminal's input, pasted line breaks were lost, the mouse wheel recalled earlier prompts over the draft, and in both apps Up on a wrapped message did the same. The input wraps, keeps pasted lines, and the arrows move by the rows shown.
- The terminal and desktop apps rewrote a session's header as id `h`, folder `.`, so `-c` and `--session-id` could never find what they had written. They now keep it.
- Any argument made `bloodpie` open the plain line mode, and `bloodpie-tui` ignored its arguments. The terminal app now opens for `-c`, `-r`, `--session`, `--session-id`, `--fork`, `--name`, `--model`, `--provider` and `--thinking`; other flags keep line mode.

- The terminal and desktop apps saved by rewriting the file from the messages in memory, which dropped labels and usage records and rewrote every id and time. They now add to an existing file with the same records line mode writes.

A session is still written whole, without those records, when `/fork` or `/tree` starts a new file and on the first save after a failed one.

Not exercised against the real services, and Bedrock's and Google Interactions' framing have unit tests only.

## File and shell tools

Probed with a scripted model making awkward calls. Fixed:

- Writing into a folder that did not exist ended the run with `bloodpie: io error`.
- Editing through a symlink replaced the link with a plain file and left the real file unchanged.
- A single long line was sent to the model whole (3 MB in the probe), and shell output was limited by lines only. Both now stop at 50 KB; shell output keeps its end, where errors are.
- Edits failed on files with Windows line endings, and `~` paths failed.

## Setup, configuration and RPC input

- With no API key, a first prompt came back as `faux(faux-1): …` from the built-in echo model. One-shot runs now fail and say what to set; interactive modes warn and keep working so `/login` is reachable.
- A damaged `settings.json`, `models.json` or `auth.json` was ignored in silence. It is now named.
- RPC: a cut-off JSON command ran anyway; a prompt with no message reported success; a line over 1 MiB (a prompt with an image) or with invalid UTF-8 closed the session silently.

## MCP

The stdio client treated its own 50 ms read timeout as a broken connection, so a server that took longer than that to start or to run a tool failed (anything launched with `npx` or `uvx`). The fixture answered instantly, so the test passed. Also fixed: a server that exited was reported as a timeout, a late reply could answer the next request, and server logging accumulated in memory. Tool calls now get 5 minutes and other requests 30 s.

## Command line

- With no credential configured, print, REPL and RPC modes **answered any model with the offline echo provider, under the real model's name**. It now stands in only for `--offline` or `BLOODPIE_HTTP=0`; otherwise the request fails with `no API key for provider …`.
- Unknown options went to the model as prompt text, `-p` without a prompt opened the REPL, and bad `--mode`/`--thinking` values were ignored. All are errors now.

## Shell commands typed into the apps

`!command` and `!!command` **never ran** in the terminal or desktop apps: the text went to the model as a prompt. Only the line-mode REPL ran them, and the tests called the handler directly, past the check that skipped it. They now run in the background, Esc stops them and the programs they started, prompts typed meanwhile wait their turn, and the result is saved. `scripts/test-tui.py` types them into a real terminal.

## Terminal and shared polish

The composer wraps and keeps pasted line breaks. `/help`, `/hotkeys` and `/session` are labelled tables, `/resume` can be searched, one retry line says what failed and which attempt is running, a server that cannot be reached is named in a sentence, the tab is named for the folder, and `bloodpie-tui` without a terminal says so.

## Window decorations on Linux

pkg/ui draws no title bar. GNOME's compositor (checked on Mutter 50.1, headless) offers none to Wayland apps, so under GNOME the desktop app opens through XWayland; `BLOODPIE_WAYLAND=1` opts out. It runs as a native Wayland client elsewhere (checked on Weston). No run on a physical GNOME or KDE desktop.

## Long sessions, large histories

| Measure | Result |
|---|---|
| Desktop, 400 turns typed into the window | memory 170 → 184 MB; descriptors and threads flat; 0 CPU when idle; about 145 ms CPU per turn, constant |
| Desktop, one wheel step | 34 ms CPU at 30 turns and at 400: the cost of drawing a frame in software |
| Desktop, first frame with 40 sessions of 4 MB | 0.94 s |
| Terminal UI, list 41 such sessions / open one of 1,000 turns | 478 ms / 38 ms, 29 MB |
| CLI, `--continue` into a 4 MB session and run a turn | 30 ms, 40 MB |
| Terminal UI, a turn in a 5,000-message, 3.9 MB session | 34–64 ms, peak 78 MB (rewriting the file took 24–54 ms but lost records) |

## Pi feature parity

Goal: every coding-agent feature of Pi in the command line, the terminal app and the desktop app. Not in scope: Chord as a product, Pi Roam, hosted (Durable) sessions.

- Eight audits compared upstream Pi (v1.12.0, `d5c6ac0`) with this tree row by row: about 5,200 rows, each marked present, partial or absent. They are kept outside the repository; `PARITY.md` is corrected as each area lands.
- The gaps are split into slices by file ownership. Each slice is built on its own branch, checked on the build machine (`blood check`, `blood test`, new lint findings, `scripts/check-persistence-lint.py`, the three builds) and merged into `claude/mission`, where the full suite runs before `main` moves.
- Twenty slices in the first wave. State on 2026-12-29:
  - **On `main` (full suite passed):** security hardening (chord host sign-in and admission, `bloodpie env` ssh quoting and host keys); models.json (agent directory only, Pi's order, messages and secret rules); skills, prompt templates and the system prompt (first part); the agent loop; command-line flags; the schema validator for tool arguments; compaction and branch summaries.
  - **On `claude/mission`, not yet on `main`:** the terminal screen (fullscreen mode, mouse, themes), the built-in tools, the MCP client (HTTP transport, OAuth sign-in, protocol versions), providers and sign-in (every provider has its own base address or refuses, Radius, GitHub Copilot, one sign-in state machine, token renewal, no private key on disk), the desktop conversation (queue, tool rows with diffs, Markdown, pictures, paste, `@` mentions, editor keys), and settings (catalogue of 82 settings, saves that write one key, project settings only for a trusted project).
  - **Why `main` waits:** two tests in `scripts/test-session-contracts.py` fail on `claude/mission`. The new `grep` read a whole file into memory, and the tests still expect the old size messages. The fix (bounded memory in `grep` and in image reads, the tests asserting peak memory with Pi's messages) is in progress on `pi/tools`. Everything else in the suite passes there.
  - **Not merged yet, each on its branch `wip/NAME`:** JSON and RPC events, the session tree, code mode, the Lua extension interface, subcommands, terminal input, the terminal transcript, and a follow-up to skills.
- **Second wave, not started:** wiring what the first wave built into both apps (pickers and panels for settings, models, sign-in, the session tree, MCP), events the apps need from the core (stream events do not reach the desktop window during a reply yet), provider runtime rules, request-builder options, packages, extension user interface, distribution (installer, macOS and Windows), then a re-audit against the inventories, corrections to `PARITY.md`, and a release.
- **Not verified anywhere in this programme:** a live provider, a live MCP server, a real display or a real terminal emulator. Providers are checked against upstream's request shapes; the apps are driven in a pseudo-terminal and a headless renderer.
- The coordinator keeps, outside the repository, a hand-over document, the implementers' brief, each slice's report and status note, and a list of open items from merged slices (interface wiring first).

## Next

1. Desktop in a physical desktop session, with input. On an Apple M5 under Fedora the released ARM64 app ran in a headless Mutter. Its Vulkan driver reports conformance 0.0.0.0, so wgpu hides the GPU unless `WGPU_ALLOW_UNDERLYING_NONCOMPLIANT_ADAPTER=1` is set (`gui/native/wgpu_env.c` makes wgpu-native read it). With it, a 2560x1600 start and first frame took 0.24 s of CPU against 1.34 s in software, and the picture matched to within one colour step. Deciding whether to allow such a GPU without being asked needs more machines.
2. Desktop memory: about 200 MB resident idle with software rendering (measured by the interaction script at `ce4abf8`), 219 MB after listing a 4 MB session (measured earlier).

## Platform status

| Platform | Compiles | Tests | Runs | Packaged | Signed |
|---|---|---|---|---|---|
| Linux x86-64, command line | yes | yes (Ubuntu 22.04 and 26.04) | containers: Ubuntu 22.04 and 24.04, Debian 12, Fedora, Rocky 9 | tar.gz, deb, rpm | no |
| Linux x86-64, desktop | yes | yes | X11 (Xvfb) and Wayland (Weston, Mutter) with software rendering; one frame in Ubuntu 22.04 and Fedora containers. Not yet on a real GPU | tar.gz, deb, rpm | no |
| Linux ARM64, command line | yes (cross) | session, provider and terminal tests on ARM hardware; no unit tests | ARM hardware; same distributions under QEMU | tar.gz, deb, rpm | no |
| Linux ARM64, desktop | yes (cross) | no | Apple M5 under Fedora, headless Mutter: software rendering by default, the GPU when allowed (see below); one frame in Ubuntu 22.04 and Fedora under QEMU | tar.gz, deb, rpm | no |
| macOS arm64 / Intel, command line and terminal | code generation only (LLVM IR); not linked (needs a Mac) | no | no | no | no |
| Windows x64 / ARM64, terminal | code generation only (LLVM IR); not linked | no | no | no | no |
| Windows x64 / ARM64, command line | no: `poll` in `watch_controls` (`rpc_dispatch.blood`) is Unix-only | no | no | no | no |
| macOS and Windows desktop | not tried | | | | |

Release: `scripts/release-linux.sh`, then `scripts/test-packages.sh dist/release` and `dist/release-arm64`. Binaries need glibc 2.34.

Stopping a reply used to tell the model only `(aborted)`, so a follow-up such as "go on" had nothing to go on from. The words that had arrived are now kept in the conversation, ahead of the mark; a resumed session shows them, and `/copy` leaves the mark out.

Last release: `fd2041b`, x86-64 and ARM64 (2026-12-29): the full suite passed on that commit and the ARM64 packages were installed and run on an Apple M5 under Fedora; `scripts/test-packages.sh` was not run for it. The release before it: `68fa889`, x86-64 and ARM64 (2026-12-29). Unit tests 158 and desktop 19 passed in the release container, eight install checks passed for each architecture (ARM64 under QEMU), 21 checks passed driving the released desktop in a real window and 6 stopping a reply in the released terminal. At the earlier release `ce4abf8`, on ARM hardware the released command line passed 43 session and 40 provider scenarios and the terminal test, and the released desktop rendered a reply off-screen.

## Known limits from Blood 0.0.25 `ui` on Linux

No colour emoji, no screen reader support, no input method under Wayland, no horizontal scrolling, no file dialogs (`ui.desktop` returns `Unsupported`), triangle edges not antialiased.

## Needs the owner

- Apple Developer ID (notarization) and a Windows code-signing certificate, if signed releases are wanted.
- Approval before renting a Mac (24 h minimum, about $16) or an ARM test machine (t4g.small, about $0.017/h).
