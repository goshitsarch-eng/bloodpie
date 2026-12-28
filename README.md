# bloodpie

[Pi](https://github.com/earendil-works/pi) — the minimal, extensible agent harness — rewritten in [Blood](https://github.com/anomalyco/blood).

Bloodpie keeps Pi's shape (multi-provider LLMs, an agent loop with tools, JSONL tree sessions, four CLI modes, skills/prompts/themes/packages) and expresses it with Blood idioms: services (`needs`/`provide`) instead of injected callbacks, typed failures (`fails`) instead of thrown errors, `@derive(std.Json)` instead of hand-written codecs, and Blood's first-party packages (`http`, `tui`, `mcp`, `regex`, `walk`, `otel`, …) instead of hand-rolled helpers.

> Status: **working agent at ≈99% Pi parity** (audit: [PARITY.md](PARITY.md)). Streaming providers (OpenAI/Anthropic/Responses/Google incl. Vertex + Interactions/Bedrock incl. SigV4 + adaptive thinking), full tool loop, MCP client (stdio + HTTP + OAuth), Lua extensions + codemode (with tool bridge), virtual (router) models, `/llama` router management with HuggingFace downloads, persistent branching sessions in Pi format, print/JSON/RPC/REPL + a streaming TUI with custom themes, OAuth (device + PKCE + Google AI Ultra DPoP), a 1,816-model catalog plus 120 classifier (decision) models generated from models.dev and the live OpenRouter/Vercel listings exactly like Pi's, and codemode `models.classify()` decision calls. Remaining gaps (tldraw Roam canvas, terminal images, live-key eval matrix) are itemized in PARITY.md — nothing is silently faked.

## Setup (Blood)

Blood was set up from https://github.com/anomalyco/blood and its skill (`skills/blood/SKILL.md`, v0.0.25) was followed: `blood test` to iterate, `blood check` + `blood lint` as the finish gate.

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
blood --version        # blood 0.0.25
```

Native builds need Clang 16+ (`BLOOD_CC` selects it; on this machine a user-space Fedora clang lives at `~/.local/bin/blood-cc`):

```sh
cd bloodpie
blood check                  # ok: check
blood test                   # 34 passed (native)
blood build bloodpie.main -o ./bloodpie
./bloodpie                   # streaming TUI (bare, in a terminal)
./bloodpie --list-models | head          # 1,816 models with catalog.json present
./bloodpie -p "Summarize this repository"           # faux provider (offline)
./bloodpie -p "tool:bash echo hello-from-bash"      # scripted faux -> real bash tool
./bloodpie auth login github-copilot                # OAuth device flow (or: anthropic = PKCE)
BLOODPIE_HTTP=1 ./bloodpie --model sonnet -p "hi"   # real provider, streamed
printf 'hello\n/model gpt-5-mini\n/quit\n' | ./bloodpie --repl   # line-mode REPL
./scripts/eval.sh ./bloodpie                        # 12 scenario evals
./scripts/install.sh                                # build + install to ~/.local/bin
python3 scripts/gen_catalog.py                      # regenerate catalog.json
```

## Run it like Pi

| Pi | Bloodpie |
|---|---|
| `pi` (interactive TUI) | `bloodpie` (TUI core in `tui.blood`; hosted on Blood `pkg/tui`) |
| `pi -p "…"` | `bloodpie -p "…"` |
| `pi --mode json "…"` | `bloodpie --mode json "…"` (JSONL events, `agent_settled` ends a run) |
| `pi --mode rpc` | `bloodpie --mode rpc` (JSONL commands; see `rpc.blood`) |
| `pi --model sonnet:high` | `bloodpie --model sonnet --thinking high` |
| `pi --list-models` | `bloodpie --list-models` |
| `~/.pi/agent/…`, `.pi/…` | `~/.bloodpie/agent/…`, `.bloodpie/…` (`$BLOODPIE_AGENT_DIR` overrides) |
| TypeScript SDK (`@earendil-works/pi-coding-agent`) | Blood library: depend on this package, call `bloodpie.agent.run_once` under your own `provide` |

## Package map (Pi → Bloodpie)

| Pi package | Bloodpie | Notes |
|---|---|---|
| `@earendil-works/pi-ai` | `ai.blood`, `providers.blood`, `catalog.blood` | 1,368-model generated catalog; streaming + buffered completion for OpenAI Completions/Responses (incl. Azure/Codex), Anthropic, Google (+Vertex ADC), Bedrock Converse (SigV4, eventstream); real tool history, prompt caching, retries, abort |
| `@earendil-works/pi-agent-core` | `agent.blood` | Agent loop with schema-validated parallel tool calls, steering/follow-up queues, abort, LLM compaction with cut-point rules, extension event bus + hooks |
| `@earendil-works/pi-coding-agent` | `cli/coding/tools/session/rpc/ext/config.blood` | CLI/TUI/REPL/JSON/RPC modes, 8 tools, tree sessions + labels, project trust, slash commands, prompt templates, skills, `/share` (gist/HF), bug report |
| `@earendil-works/pi-tui` | `tui.blood`, `tuiapp.blood` | Hosted chat TUI on `pkg/tui`: streaming worker, pickers (model/settings/theme/thinking/resume/tree), @-mention completion, steering, abort |
| `@earendil-works/pi-schema` | `schema.blood` | JSON Schema drafts 7 + 2020-12 subset incl. `$dynamicRef`/`$anchor`, formats, composition/if-then-else |
| `@earendil-works/pi-mcp` | `mcp.blood` | stdio + streamable-HTTP client, resources/prompts, env/headers, full OAuth (discovery + dynamic registration + PKCE) |
| `@earendil-works/pi-telemetry` | `telemetry.blood` | OTLP JSON spans to file and/or `OTEL_EXPORTER_OTLP_ENDPOINT` |
| `@earendil-works/pi-codemode` | `codemode.blood` | Lua on `pkg/lua` (no QuickJS in Blood): `tools.*`/`api` bridge, persistent store, `tools_search`, `models.classifiers()`/`models.classify()` |
| `@earendil-works/pi-durable` | `session.blood`, `durable.blood` | Conversation trees; tasks/timers/documents/signals with persistence |
| `@earendil-works/chord` | `chord.blood`, `chordapp.blood` | Persistent HTTP host: /docs revisions, /contracts, /links, /sync, /federate, /call Lua plugins, Roam web editor, terminal CLI |
| `@earendil-works/pi-env` | `env.blood` | SSH exec/read/write/list + deployed daemon (exec/read/write/ls/grep/find/complete) |
| `@earendil-works/pi-evals` | inline tests + `scripts/eval.sh`, `scripts/eval-podman.sh` | 47 unit tests, 12 scenario evals, container eval suite |

## Feature parity

See [PARITY.md](PARITY.md) for the requirement-by-requirement audit (≈99%:  remaining items are separate products like the tldraw Roam canvas, Blood platform limits like terminal images, or flows that need live provider keys). **Intentionally different:** extensions are Lua files, not TypeScript modules · codemode scripts are Lua, not JavaScript · no permission system, same as Pi · Blood TLS is pre-alpha and unaudited (upstream warning, inherited).

## Everyday commands

```sh
bloodpie                              # interactive TUI
bloodpie -p "fix the flaky test"      # one-shot print mode
bloodpie --repl                       # line-mode REPL
bloodpie --mode rpc                   # JSONL RPC on stdin/stdout
bloodpie --model sonnet --thinking high -p "…"
bloodpie auth login anthropic         # OAuth (loopback callback) or github-copilot (device)
bloodpie --list-models [query]        # --models a,b scopes the set
bloodpie --tools read,grep -p "…"     # tool allowlist (--no-tools disables all)
bloodpie mcp list                     # MCP servers from mcp.json
bloodpie env exec host uptime         # remote env over ssh
bloodpie-chord                        # chord host on :8734 (+ list|get|put|search CLI)
```

Real providers turn on automatically when a provider key is configured (environment or `~/.bloodpie/agent/auth.json` via `/login`); `BLOODPIE_HTTP=1` forces them on, `BLOODPIE_HTTP=0` forces the deterministic offline faux provider (what the eval suites use). In live mode, model lists (`/model`, `--list-models`) show only models of providers you have credentials for, like Pi. Project-local extensions/prompts/skills load only for trusted directories (stored in `~/.bloodpie/agent/trust.json`, or set `default_project_trust`).

## Layout

```
package.blood     Blood manifest (entry bloodpie.main)
main.blood        entry: provide { std.sys.Host, Faux } -> cli.run
ai.blood          pi-ai        agent.blood     pi-agent-core
providers.blood   API payloads tools.blood     read/bash/edit/write/grep/find/ls
cli.blood         modes/flags  coding.blood    system prompt, slash commands
session.blood     JSONL tree   rpc.blood       RPC + JSON events
config.blood      settings     ext.blood       skills/prompts/themes/packages
tui.blood         pi-tui core  schema.blood    pi-schema subset
mcp.blood         pi-mcp       telemetry.blood pi-telemetry
codemode.blood    pi-codemode  oauth.blood      device/PKCE/Copilot auth
catalog.blood     model catalog durable.blood    tasks/timers/documents
env.blood         SSH env       chord.blood      contracts/docs/store core
tuiapp.blood      hosted TUI    smoke_tests.blood end-to-end smoke
catalog.json      1,368 models  scripts/          gen_catalog.py, fake_mcp*.py, eval.sh, eval-podman.sh, install.sh
```

## Verify

```sh
export PATH="$HOME/.blood/bin:$PATH" BLOOD_CC="$HOME/.local/bin/blood-cc"
blood check && blood test   # ok: check; 47 tests pass
blood build bloodpie.main -o ./bloodpie && ./scripts/eval.sh        # 12 scenario evals
./scripts/eval-podman.sh                                            # container eval suite
blood lint    # advisory only (needless-clone hints; public SDK surface reports as unwired_export by design)
```

Pi size reference: 2,946 TS files / ~138k lines across `packages/*/src`. Bloodpie is ~7,774 lines of Blood because Blood's std + `pkg/` absorb most of what Pi implements itself (JSON, HTTP, TUI, MCP, regex, walk, diff, fuzzy, SQLite).

## License

MIT (same as Pi and Blood).
