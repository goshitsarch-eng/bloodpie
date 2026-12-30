# Changelog

What changed in each Bloodpie release, newest first. After an upgrade, Bloodpie shows the entries that are new since the version you last ran; `/changelog` shows all of them.

## [Unreleased]

Parity and hardening work since preview `fd2041b` (not yet tagged or released):

### Added

- Tree-structured session files (`sessiontree.blood`, `session_host.blood`): branch summaries, entry labels, fork and clone on the current branch, incremental turn journal, and Pi v1/v2 session migration.
- Fullscreen and regular terminal modes (`tuiscreen.blood`): fullscreen is the default with mouse tracking on (`BLOODPIE_MOUSE=0` opts out), Kitty/iTerm2 terminal image protocol support (`termimage.blood`, `tuipics.blood`), live `!` shell streaming, `@` mentions with global Git excludes, keybinding action IDs (`tuikeys.blood`), and interactive `/settings`, `/model`, `/scoped-models`, `/thinking`, `/tree`, `/resume`, `/login`, `/logout`, `/trust`, `/mcp`, `/reload`, and `/changelog` pickers.
- Native desktop Carbon layout (`gui/goshui_tokens.blood`, `gui/theme.blood`, `gui/chatview.blood`, `gui/*`): six desktop themes (`white`, `g10`, `g50`, `g75`, `g90`, `g100`) plus `Follow shared`, three densities (`compact`, `standard`, `comfortable`), high contrast, and reduce motion saved in `desktop.json`; sharp surfaces, 1 px hairlines, semantic 3 px left bars, and Carbon attribution in `NOTICE.md`.
- Native desktop panels (`gui/*`): 82-entry settings screen, model and scoped-model pickers, visual `/tree` navigator, `/resume` manager, shared sign-in flow, MCP panel, resources panel, 5-choice project trust prompt, and extension UI dialogs/overlays/banners.
- Lua extension API (`ext.blood`, `extrt.blood`, `extlua.blood`, `frontmatter.blood`): `pi.*`/`ctx.*`/`ctx.ui.*` surface, `schema` builders, 23 example extensions, custom dialogs with timeout countdowns, overlays, widgets, renderers, `#` and autocomplete providers, extension MCP servers, and CLI flag registration.
- `bloodpie config` interactive resource selector (plain listing when non-interactive) for toggling package and top-level extensions, skills, prompt templates, and themes.
- Remote execution protocol (`env_proto.blood`, `env_fs.blood`, `env_search.blood`): 31 daemon operations, fuzzy `@` search index, platform probing, and SSH/ControlMaster/login-shell options on `bloodpie.env.Remote`.
- Provider and wire additions: Codex RFC 6455 WebSocket transport (`codex_ws.blood`, wired in CLI/REPL/RPC via `main.blood` and desktop via `gui/main.blood`; terminal app uses `HttpWithLimits`), Anthropic workload identity federation, `tool_choice`/sampling options, tool-result images across API families, cache retention and `prompt_cache_key` clamping, OpenRouter reported-cost tracking, `reasoning_details` replay, Anthropic and Bedrock strict-tool retry fallbacks, and Vertex ADC placeholder handling.
- JSON Schema draft 2020-12 and draft 7 validator (`schema*.blood`) with upstream test suites, coercion passes, 21 formats, and Lua `schema` builders.
- MCP client updates: streamable HTTP, OAuth (RFC 9728, RFC 7591, PKCE loopback), SSRF endpoint checks, exposure routing, resource tools, and `0600` spill files.
- Packages and trust (`pkgsemver.blood`, `pkggit.blood`, `trust.blood`): SemVer pinning and ranges, normalized git URLs, project-local `.bloodpie/{npm,git}` installs, 4-step glob filters, canonical trust store, and `npm:`/`git:` settings migration.
- Telemetry (`telemetry*.blood`): W3C `traceparent`/`tracestate`, counters/histograms/OTLP JSON metrics, `service Exporter`, schema validators, and print-mode structured spans (`agent.turn`, `pi.ai.request`, `pi.tool.execute`, `BLOODPIE_TRACE_METRICS=1`, `BLOODPIE_TRACE_FORMAT=text`; TUI/RPC/desktop spans pending).
- Terminal and desktop final wiring (`tuiwire`, `hostwire`): `--no-session` and `default_model_id` in TUI, multi-token `/model` search, live `Thinking…` placeholder, compaction `/tree` hint, `/hotkeys` extension shortcuts, device-code Enter-to-open-and-copy confirm, `/copy` skipping aborted replies with `env.copy_text` OSC 52 fallback, OSC 8 Markdown links, OSC 7501 `blocked`/`error`, `BLOODPIE_TUI_WRITE_LOG`, `/export` JSONL and themed HTML plus `/share gist|hf` and `/import` quote stripping, deferred session switches while busy, `/mcp` A-62 demoted-tool warnings, desktop `compaction_count`, plain `@` paths, `argument-hint` in `/` completions, `markdown.showLinkUrls`, active-session delete guard, WSL clipboard image paste, Anthropic OAuth billing banner, UUIDv7 session IDs (E-37), cross-project `--session <id>` lookup (G17), `--no-session --session-id` (D-117), RPC `prompt` preflight (E-214), RPC catalog refresh (D-16), full-history RPC `export_html`, `bloodpie env` daemon flags/subcommands, and `bloodpie eval` CLI/docs/audit wiring.
- Evals harness (`eval_*.blood`, `evals/*`, `scripts/eval-podman.sh`) and 25 offline scenarios in `scripts/eval.sh`.
- Distribution updates: `bloodpie-rpc` symlink and docs/examples added to `scripts/package.py`, `scripts/install.sh`, `scripts/release.sh`, `flake.nix`, and `Dockerfile`.

### Changed

- `--offline` now matches Pi (no automatic startup network activity; real models stay active). Use `--echo` or `BLOODPIE_HTTP=0` for the built-in echo provider.
- `settings.json` uses Pi's key names and defaults (`httpIdleTimeoutMs: 300000`, `retry.provider.maxRetries: 0`, `codemode.mode: "on"`, `tuiMode: "fullscreen"`, `theme: "system"`), merges trusted project overrides group by group, patches only changed keys on save, and keeps snake_case migration support.
- `auth.json` rewrites resolve symlinks before locking and preserve existing POSIX mode bits at least `0600` (new files are created `0600`).
- Built-in tools match Pi's wording, path handling (leading `@` stripped, `bash` `PATH` fallback), EXIF pixel rotation for JPEG/WebP reads, and `limit <= 0` clamping.
- `models.json` is loaded from the agent directory only (project `.bloodpie/models.json` is no longer read).
- `bloodpie env` uses hardened SSH options, `--` before hosts, owner-only `~/.bloodpie/known_hosts` with `scan`/`accept`/`forget`, stdin-fed `write`, and no local shell.
- Chord (`bloodpie-chord`) requires a per-start bearer/cookie secret (`<store>.token`), checks `Host`/`Origin`/`Sec-Fetch-Site`, sends CSP and security headers, restricts `/federate` to HTTPS or loopback with the peer's token, passes `/call` bodies as Lua globals, and locks the store file.

### Fixed

- Fixed desktop MCP OAuth sign-in (`gui/panels.blood`, `gui/mcp_panel.blood`): added a real loopback callback listener (`desktop.await_mcp_callback`), cancel support, listening status notes, and redirect URL paste fallback.
- Fixed HTML export XSS (E-91): `session_export.blood` strictly escapes output, rejects SVG data URIs, escapes embedded script JSON, avoids `innerHTML`, and adds the themed Pi-style viewer with tree sidebar and `H`/`T`/`O` toggles.
- Eliminated Lua source string splicing in extension hooks and Chord `/call`; extension load failures fail closed (blocking tool calls and `!` commands, exiting 1 in CLI modes, and showing an error banner in the desktop app).
- Gated project `.bloodpie/keybindings.json` on project trust.
- Fixed `integer_overflow` in `env.invoked_name` when `argv[0]` has no slash.
- Fixed tool-call JSON repair, unmapped stop reasons, Google `promptFeedback`, completions cache-token accounting, and stale remote catalog overwrites.
- Fixed `codemode` demoted `direct` MCP tool routing, 8 KiB HTTP error-body cap in `mcp_http.blood`, whole-login `--timeout` and cancellation in `mcp_auth.blood`, and symlinked `auth.json.renew.lock` resolution.
- Prevented private temporary keys from being written under fixed names in the working directory.

## [0.1.0]

First preview of Bloodpie, a terminal coding agent based on [Pi](https://github.com/earendil-works/pi) and written in [Blood](https://github.com/anomalyco/blood). Bloodpie and Blood are experimental; read the [release audit](RELEASE-AUDIT.md) before connecting accounts.

### Added

- The agent: a line prompt (`bloodpie`), a full-screen terminal interface (`bloodpie-tui`), one-shot prompts (`-p`), JSON events (`--mode json`) and an RPC mode for other programs.
- A desktop app for Linux that shares sessions, settings and sign-ins with the terminal program. See the [desktop guide](gui/README.md).
- Tools to read, write and edit files, search a codebase and run commands.
- Saved sessions: `/resume`, `/new`, `/name`, branching, compaction and export.
- Providers: sign in with `/login` or `bloodpie auth login`, choose a model with `/model`, and add your own models and providers.
- Packages of extensions, skills, prompt templates and themes: `bloodpie install`, `remove`, `list` and `update`.
- MCP servers: `bloodpie mcp add`, `remove`, `list`, `login` and `logout`.
- `bloodpie update` reports a newer release and the exact commands that install it. Bloodpie never replaces itself.
- `bloodpie bug-report` and `/bug` write an archive for a bug report: versions, settings with credentials removed, failed model replies and recent crashes. The conversation is included only when you ask for it, and nothing is uploaded.
- After a failure that ends the line prompt, the next start says so and `/bug` attaches the details.
- Background goals on Linux with systemd (experimental). See the [user guide](GUIDE.md#background-goals-experimental-linux).
