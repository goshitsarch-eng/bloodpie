# Bloodpie user guide

**Bloodpie and Blood are experimental. Use at your own risk.** Bloodpie can edit files and run shell commands. Start in a disposable project or a clean checkout. Read the [release audit](RELEASE-AUDIT.md) before connecting an account.

## Install

### Linux packages

`scripts/release-linux.sh` builds `tar.gz`, `deb` and `rpm` packages for x86-64 and ARM64. It needs podman, not a Blood compiler. They run with glibc 2.34 or newer and are not signed, so check them against `SHA256SUMS`.

```sh
sudo apt install ./bloodpie_*_amd64.deb          # Ubuntu, Debian
sudo dnf install ./bloodpie-[0-9]*.x86_64.rpm    # Fedora, RHEL and rebuilds
```

The desktop window is a second package, `bloodpie-desktop`, installed the same way with the first one. See [the desktop guide](gui/README.md).

### Archive from Releases

On Linux ARM64, download the complete `.tar.gz` from [Releases](https://github.com/goshitsarch-eng/bloodpie/releases). Extract it and run `./bloodpie` from that folder to try the terminal interface. The archive includes the model catalog and the Chord server.

To use Bloodpie from any project, run these commands from the extracted folder. They preserve an existing catalog.

```sh
mkdir -p "$HOME/.local/bin" "$HOME/.bloodpie/agent"
cp bloodpie bloodpie-tui bloodpie-chord bloodpie-goal.py bloodpie_memory.py "$HOME/.local/bin/"
ln -sf bloodpie "$HOME/.local/bin/bloodpie-rpc"
test -e "$HOME/.bloodpie/agent/catalog.json" || cp catalog.json "$HOME/.bloodpie/agent/"
export PATH="$HOME/.local/bin:$PATH"
```

Keep docs (`GUIDE.md`, `LICENSE`) out of `~/.local/bin/` so `bloodpie update` recognizes the install type correctly. For a source build, install [Blood](https://github.com/anomalyco/blood) and Clang 16 or newer, then run `./scripts/install.sh` from the repository. The preview was tested with Blood 0.0.25. Keep `~/.local/bin` on your shell's `PATH`.

## Connect a provider

Run `bloodpie` in your project directory. Enter one of these commands in chat.

1. `/login anthropic` opens the Anthropic API key editor.
2. `/login openai` opens the OpenAI API key editor.
3. `/login openai-codex` opens ChatGPT in your browser. Press **Ctrl+Y** to copy the login link if the browser does not open.

For an API key, paste it into the key editor and press **Enter** to save. **Ctrl+R** toggles visibility, **Ctrl+U** clears the field and **Esc** cancels. Keep keys out of chat messages.

For a remote terminal, run `bloodpie auth login openai-codex --no-browser` in the shell. Open the printed link and paste the full redirect URL back into the same terminal. For device-code logins in the terminal app, Bloodpie waits for **Enter** before opening the browser and copying the code.

Bloodpie stores credentials in plaintext in `~/.bloodpie/agent/auth.json` (new files are created with mode `0600`; rewrites resolve symlinks before locking and preserve existing mode bits at least `0600`). Use `/logout` to remove a saved credential. Keys set in the environment may still be active. OAuth logins work directly in `/login` in the terminal and desktop apps as well as `bloodpie auth login`.

## Choose a model

Open `/model`, type to filter, then press **Enter**. Check the provider and model in the footer. The first part of a model path selects the provider. For example, `openai/gpt-5.4` uses OpenAI directly, while `openrouter/openai/gpt-5.4` uses OpenRouter.

If the footer shows `faux/faux-1`, the offline test provider is active. Check that a provider is connected, then select a model. If you set `BLOODPIE_HTTP=0`, unset it and restart Bloodpie to allow online requests.

## Work in chat

**Enter** sends a message or queues your next message. **Esc** interrupts a running turn; what had already arrived stays on screen, and the model keeps your message and any finished tool calls. **Up** and **Down** move through a long message and then recall earlier prompts, **Tab** completes commands and **Page Up** and **Page Down** scroll the transcript.

**What the model did:** each tool call shows whether it worked and, where it helps, what came of it: the changed lines of an edit, or the last lines of a command's output. **Ctrl+O** shows all of every call's output and hides it again (`expand-tools` in `keybindings.json`).

**Point at a file:** type `@` and part of a name. **Enter** or **Tab** fills in the highlighted file without sending your message.

**Slash shortcuts:** Type `/mode` or `/mo` and press **Enter** to open the model picker. Enter runs the highlighted suggestion, including the first one. Use **↑/↓** to change the selection or **Tab** to fill the command without running it.

**Copy part of a reply:** drag across visible text, then use your terminal's Copy shortcut (**Ctrl+Shift+C** on most Linux terminals, **Cmd+C** on macOS) or its right-click menu. Use `/copy` to copy the entire last reply when a clipboard tool is available. Plain **Ctrl+C** is a Bloodpie shortcut, not Copy.

Fullscreen mode is the default, with mouse tracking on so the wheel scrolls the transcript. Hold **Shift** while dragging to select text in most terminals, or launch with `BLOODPIE_MOUSE=0` to leave the mouse to the terminal and scroll with **PgUp**/**PgDn**. Set `"tuiMode": "regular"` in `settings.json` (or pass `--tui-mode regular`) to keep the conversation in your terminal's normal scrollback buffer.

**Pick up where you left off:** `bloodpie -c` continues the last session in this folder and `bloodpie -r` lets you choose one. `--session FILE`, `--session-id`, `--fork`, `--name`, `--model`, `--provider` and `--thinking` also open the terminal app. Any other flag, such as `--no-tools` or `--repl`, opens the plain line mode, which honours all of them.

Use `/compact` to summarize older context in a long chat. Use `/new` to start another session and `/resume` to return to a saved one: type to narrow the list, **Enter** opens the highlighted session and **Ctrl+D** deletes it. `/session` shows the current one's model, usage and file. Sessions live in `~/.bloodpie/agent/sessions` by default. Type `/quit` to exit.

## Use the shell

Try the built-in echo provider without an account. It echoes the prompt so you can check the installation.

```sh
bloodpie --echo --no-session -p "hello"
```

`--offline` is a different switch: as in Pi, it turns off the automatic network activity at startup (the same as `PI_OFFLINE=1`) and still uses your real models.

After connecting a provider, list available models or run a single prompt. JSON mode emits one event per line.

```sh
bloodpie --list-models
bloodpie -p "Explain how this project starts"
bloodpie --mode json -p "List the test suites"
```

To drive bloodpie from another program, `--mode rpc` (or the `bloodpie-rpc` symlink) reads JSON commands on standard input. The conversation is saved after each one; `--continue`, `--session <file>`, `--fork <file>` and `--name` work as in print mode, and `--no-session` keeps nothing.

## Settings

Global settings live in `~/.bloodpie/agent/settings.json`. Use `/settings` in the terminal or desktop app to browse and edit all 82 entries (the first 38 match Pi's `/settings` screen, followed by Warnings, Notices, and Advanced).

In a trusted project, `.pi/settings.json` and then `.bloodpie/settings.json` are merged over the global file group by group. Untrusted projects contribute no settings, including `sessionDir` (stricter than Pi, which reads `sessionDir` before resolving trust). These keys are always global-only: `defaultProjectTrust`, `deviceId`, `httpProxy`, `cacheWarming`, `selfUpdateCommand`, `extensions`, `skills`, `prompts`, `themes`, and `packages`.

Saves patch only the key you changed, keeping unknown keys, key order, formatting, and any byte-order mark. Malformed JSON files are never overwritten; a value of the wrong type keeps its default and is reported with the file and key name. Earlier Bloodpie snake_case keys still load.

Key defaults (matching Pi):

| Setting | Default | Notes |
|---|---|---|
| `httpIdleTimeoutMs` | `300000` | 5-minute idle stream timeout |
| `retry.provider.maxRetries` | `0` | No automatic silent provider retries (`retry.maxRetries` controls agent-level turn retries, default `3`) |
| `codemode.mode` | `"on"` | `"on"` or `"only"` (offer only `codemode` to the model) |
| `tuiMode` | `"fullscreen"` | `"fullscreen"` or `"regular"` |
| `theme` | `"system"` | Follows `COLORFGBG`/appearance unless set to a theme name |
| `cacheWarming` | `"idle"` | `"off"`, `"streaming"`, or `"idle"` (global-only) |

Limitation: `httpProxy` is parsed and stored in `settings.json`, but Blood's `pkg/http` has no proxy transport yet, so `httpProxy` and `HTTP_PROXY`/`HTTPS_PROXY` are not applied to outbound requests.

## Manage resources with bloodpie config

Run `bloodpie config` to toggle extensions, skills, prompt templates, and themes from installed packages and user/project folders:

```sh
bloodpie config [-l] [--approve|--no-approve]
```

- On a terminal, opens an interactive selector.
- When stdin or stdout is not a terminal, prints the current resource list instead.
- `-l` / `--local` edits project `.bloodpie/settings.json` (requires trust or `--approve`).
- `--approve` (`-a`) and `--no-approve` (`-na`) override project trust for this command only.

## Remote execution with bloodpie env

`bloodpie env` runs commands and file operations over SSH without passing arguments through a local shell:

```sh
bloodpie env <exec|read|write|ls|grep|find|complete> [--daemon] [user@]host [--] [args...]
bloodpie env <hello|stat|mkdir|rm|mv|realpath|search|files> [user@]host [args...]
bloodpie env write [user@]host <path> [content...]
bloodpie env <scan|forget> [user@]host
bloodpie env accept [user@]host <fingerprint>...
bloodpie env serve [--token <hex>] | --version
```

Host keys are stored separately from `~/.ssh/known_hosts`, in `~/.bloodpie/known_hosts` (mode `0600`), with `StrictHostKeyChecking=yes` and `ClearAllForwardings=yes`:

```sh
bloodpie env scan user@host
bloodpie env accept user@host SHA256:...
bloodpie env exec user@host -- ls -la
printf 'hello\n' | bloodpie env write user@host /tmp/hello.txt
bloodpie env rm user@host -rf /tmp/scratch
bloodpie env forget user@host
```

- `scan` prints the host's current keys without trusting them; compare the fingerprint out of band before running `accept`.
- `write` reads from standard input (up to 64 MiB) when no `[content...]` arguments are given, so content stays out of process lists.
- `--daemon` runs `exec`, `read`, `write`, or `ls` over `bloodpie env serve` (JSON-lines over SSH stdio). `hello`, `stat`, `mkdir`, `rm` (`-r`/`-f`/`-rf`), `mv`, `realpath`, `search` (alias of `grep`), `files`, `grep`, `find`, and `complete` always talk to the daemon.
- `bloodpie env serve --token <hex>` validates the hex token (exit code `2` on invalid usage or bad token); `bloodpie env --version` prints the daemon version.
- Everything after `--` (and after the host once `--daemon` is consumed) goes to the remote host unchanged, so remote commands keep their own `--help` or `--daemon` flags.

Current limitations: extra SSH options (port, identity file, config file, `ControlPath`, `disable_control_master`, login-shell launch) exist on `bloodpie.env.Remote` in library code but are not yet wired as CLI flags. Interactive PTYs, filesystem watching, concurrent mid-exec cancel, streaming event frames, binary framing, keepalive timers, Windows remote execution, and the Radius/Durable relay agent are not implemented.

## Diagnostics and telemetry env vars

- **Terminal write log:** `BLOODPIE_TUI_WRITE_LOG` (or `PI_TUI_WRITE_LOG`) points to a file or directory and appends raw output bytes from `tuiscreen.blood` (`STATUS_ASK`, regular frames, outbox, and farewell writes). Fullscreen diff flushes inside `pkg/tui` are not wrapped.
- **Print-mode telemetry:** set `BLOODPIE_TRACE_FILE=/path/to/trace.jsonl` and/or `OTEL_EXPORTER_OTLP_ENDPOINT` to emit structured `agent.turn`, `pi.ai.request`, and `pi.tool.execute` spans (metadata only, no prompt/argument/output bodies). Incoming W3C `TRACEPARENT` and `TRACESTATE` headers are honored. Add `BLOODPIE_TRACE_METRICS=1` to write metrics to `$BLOODPIE_TRACE_FILE.metrics.jsonl` (or `/v1/metrics`), and `BLOODPIE_TRACE_FORMAT=text` for text output.

## Drive bloodpie from another program

`bloodpie --mode rpc` speaks Pi's RPC protocol. Each line you write is one command, a JSON object with a `type` and an optional `id`. Each line you read is one JSON object: the response to a command (`"type":"response"`, with the same `id`, the `command`, `success`, and then `data` or `error`), or an event such as `message_update`, `tool_execution_start` or `agent_settled`.

```sh
python3 scripts/rpc_client.py --bloodpie ./bloodpie --arg=--no-session "Explain this repository"
```

`scripts/rpc_client.py` is a small reference client that needs only Python. Run it as above for one prompt, or use its `RpcClient` class: `send(command, **members)` returns a response's `data`, `prompt_and_wait(text)` returns when the agent has no work left, and `on_dialog` answers the dialogs an extension opens.

Read commands (`get_state`, `get_messages`, `get_tools` and the like) are answered at once, also while the agent works. A `prompt` sent while the agent works is refused unless it carries `"streamingBehavior":"steer"` or `"followUp"`; wait for `agent_settled` between prompts. The session ends when you close its input, or on SIGTERM (exit code 143) or SIGHUP (129): the work in progress stops and extensions hear `session_shutdown`.

Each tool call is reported with `tool_execution_start` and `tool_execution_end`. The end carries the `result` (`content`, the tool's `details`, and `structuredContent` when the tool declares an output schema), `isError`, and `durationMs` for a call that ran. Tool calls of one reply end in the order they finish; their results then follow as messages in the order of the calls. If the `maxToolRounds` setting stops a run, a `tool_round_limit` event with the `limit` comes before the closing reply.

Beyond Pi's commands, these give a host what Pi offers through its SDK:

| Command | Members | `data` in the response |
| --- | --- | --- |
| `list_sessions` | `all` (every folder, not only this one), `includeText` | `sessions`: `path`, `id`, `cwd`, `name`, `parentSessionPath`, `created`, `modified`, `messageCount`, `firstMessage`, and `allMessagesText` when asked; most recently used first |
| `import_session` | `path`, `cwd` (the folder to work in, if the recorded one is gone) | `cancelled`. The file is copied into the session folder, numbered if its name is taken, and opened |
| `export_jsonl` | `outputPath` (default `session-<time>.jsonl`) | `path` of the file written |
| `get_system_prompt` | | `systemPrompt` |
| `get_tools` | | `tools`: `name`, `description`, `parameters`, `active` |
| `get_active_tools` | | `toolNames` |
| `set_active_tools` | `toolNames` | `toolNames` now offered to the model, from the next prompt on. Unknown names are ignored, and so are tools ruled out with `--exclude-tools`, `--no-builtin-tools` or `--no-tools` |
| `reload` | | none. Extensions, prompt templates, skills, context files and settings are read again; refused while the agent works |
| `emit_event` | `channel`, `data` (any JSON) | none. The message goes to every extension's `on_bus` |

A Lua extension can take part in the protocol:

- **Slash commands.** `function extension_commands() return '[{"name":"deploy","description":"Ship it"}]' end` lists them, and `on_event("command", '{"name":"deploy","args":"now"}')` runs one. `get_commands` lists them first, with `"source":"extension"`. A `prompt` of `/deploy now` runs the command at once and answers `"disposition":"handled"`; nothing goes to the model.
- **Dialogs.** `ui_confirm(title, message, timeout_ms)`, `ui_input(title, placeholder, timeout_ms)` and `ui_select(title, "a,b,c", timeout_ms)` reach the host as `extension_ui_request` events, which it answers with `extension_ui_response`. With a time limit in milliseconds, a dialog nobody answers resolves itself: `false` for a confirmation, an empty string otherwise. `ui_notify(text, type)` takes `info`, `warning` or `error`, and `ui_set_widget(key, lines, placement)` takes `aboveEditor` or `belowEditor`.
- **Event bus.** `events_emit(channel, data_json)` sends a message. When the handler that sent it returns, every extension's `on_bus(channel, data_json)` hears it and the host reads `{"type":"extension_event","channel":…,"data":…}`. The host sends with `emit_event`.

## Code mode

The `codemode` tool lets the model write a Lua script that calls Bloodpie's other tools and runs classifier and image models. Only the script's output reaches the model, so a script can run several calls at once and cut large results down before the model sees them. Turn it on with `--tools +codemode`. It also turns on by itself when a connected MCP server keeps its tools for scripts, which is the default `exposure` of a server in `mcp.json`, unless `"autoEnableCodemode": false` is set there. With `"codemode": {"mode": "only"}` in `settings.json` the model is offered `codemode` alone and reaches every other tool through scripts.

### Scripts

The tool input is Lua 5.1 source, not JSON and not a code fence. A top-level `return` works. The sandbox has `string`, `table` and `math`, and no `io`, `os`, `require` or `coroutine`: a script reaches files, commands and the network only through tools and `models`.

A script may start with an options line. It must be the first line (`// @options:` is read too):

```lua
-- @options: {"max_output_tokens": 2000, "timeout_ms": 60000}
```

- `max_output_tokens` (default 10000) limits the output. Longer output keeps its start and end, and the whole text is written to a temporary file that the result names. A script fails when its output passes 16777216 characters or 100000 `text()`, `image()` and `console` calls.
- `timeout_ms` is a deadline for the whole script. It is unset by default.

The result starts with `Script completed` or `Script failed`, the wall time and the output. With more than one text item each starts with a `==> text N/M <==` line. `console` calls follow in one `<console_output>` block. A failed script keeps its output so far, followed by `Script error:` and the error. Tool calls are real: calls made before a failure are not undone.

### What a script has

| Global | Purpose |
|---|---|
| `tools.<name>(args)` | Call a tool with one table of arguments. |
| `text(value)` | Add a text item to the output: strings as they are, other values as JSON. |
| `image(value)` | Add an image: a base64 `data:` URL, a table `{ image_url = ... }`, or an image block `{ type = "image", data = ..., mimeType = ... }` as `tools.read` and `models.generateImages` return. PNG, JPEG, GIF and WebP. The image is also saved to a temporary file. |
| `console.log(...)`, `print(...)` | Add a line to the `<console_output>` block. `console.info`, `warn`, `error` and `debug` do the same. |
| `return value` | Adds the value like `text()`. |
| `exit()` | End the script successfully. |
| `store(key, value)`, `load(key)` | Keep small JSON values across `codemode` calls in the session. `store(key, nil)` deletes a key. One value may have 262144 characters of JSON, all together 1048576. Values are kept only when the script succeeds. |
| `parallel({ { "name", args }, ... })` | Run independent tool calls at once. Returns one `{ status = "fulfilled", value = ... }` or `{ status = "rejected", reason = ... }` per call, in order. |
| `json.encode(value)`, `json.decode(text)` | Turn a value into JSON text and back. |
| `api(...)` | Look up tool APIs (below). |
| `ALL_TOOLS` | Every tool a script can call, as `{ name, description }`. |
| `searchTools(query, { limit = 8, namespace = ... })` | The best matching tools, as `{ name, description }`. |
| `describeTool(name)` | A tool's description and declaration, or `nil`. |
| `describeNamespace(name)` | `{ name, description, instructions, tools }` for a namespace such as an MCP server, or `nil`. |
| `models` | List and run classifier and image models (below). |

### Call tools

Every tool the session may call is a member of `tools`. Characters a Lua name cannot hold become `_`, so the MCP tool `mcp__dev-radius__search` is `tools.mcp__dev_radius__search`. A name that differs from exactly one tool's only in case and punctuation calls that tool. A script's call goes the same way as the model's own: extensions' `before_tool` hooks see it, its arguments are checked against the tool's schema, and a tool that is not active cannot be called.

A tool that says what it gives programs returns that value as a table. Any other tool returns its text.

- `bash` returns `{ output, truncated, full_output_path, full_output_error, exit_code, wall_time_seconds }`, also for a non-zero exit code. `output` holds up to 1 MiB; when more was printed, `truncated` is true and `full_output_path` names the file with all of it. A command stopped at its time limit raises an error instead.
- `read` returns the file's text, or for an image `{ type = "image", data, mimeType, note }`.
- MCP tools return the server's result: `{ content = { { type = "text", text = ... } }, structuredContent = ..., isError = ... }`, also when `isError` is true.
- `list_mcp_resources`, `list_mcp_resource_templates` and `read_mcp_resource` return `{ resources = ... }`, `{ resourceTemplates = ... }` and `{ server, uri, contents = ... }`. They are offered the way their servers' tools are: a server whose `exposure` is `codemode` (the default) keeps them for scripts, `direct` declares them to the model, `deferred` leaves them to `tool_search`.
- An extension's tool with an `outputSchema` returns its structured content.

A call that fails, is refused, or has invalid arguments raises an error with the tool's error text: catch it with `pcall`, or use `parallel` to keep the results of the calls that worked. Scripts cannot start other `codemode` scripts.

### Find tools

`api(...)` answers with declarations. Each argument is a namespace (`"mcp__github"`), a tool by name (`"bash"`), `{ query = "what you want to do", namespace = ..., limit = ... }` to search, or any other string, which is searched for. Ask for everything in one call: `return api("mcp__github", { query = "latest release" })`. "…" marks text cut short.

### Models

`models.getModelsOfType(type, provider)` lists the models of type `"chat"`, `"classifier"` or `"image"`; `models.getAvailableOfType` lists those whose provider has a stored login or a key in `models.json`, or is a local server; `models.getModelOfType(type, provider, id)` returns one model or `nil`. A model is a table with `type`, `provider`, `id`, `name`, `api`, `input` and `cost`, never a key.

`models.classify(model, context)` asks a classifier model typed questions:

```lua
local judge = models.getModelOfType("classifier", "typesafe", "jev-latest")
local r = models.classify(judge, {
  state = { message = "the build is broken again" },
  questions = {
    mood = { type = "choice", instructions = "How does the writer feel?", criteria = { calm = "no urgency", upset = "frustrated" } },
    urgency = { type = "score", instructions = "How urgent is it?", criteria = { "can wait", "today", "now" } },
    broken = { type = "bool", instructions = "Is something broken?", criteria = { ["true"] = "yes", ["false"] = "no" } },
  },
})
if r.stopReason == "stop" then text(r.answers.mood.choice) end
```

`r.answers` has one table per question: `{ type = "choice", choice, probabilities, confidence }` with `probabilities` a table from label to share, `{ type = "score", score, confidence }` with `score` counted from 0 at the first level, or `{ type = "bool", probability }`. A provider's failure is not raised: the result has `stopReason = "error"` and `errorMessage`. Images go in `context.images` as image blocks, for models that take them.

`models.generateImages(model, context, options)` generates images: `context` is `{ input = { { type = "text", text = "a prompt" } } }`, optionally with image blocks as references; `options` may hold `aspectRatio` and `size`. The result's `output` is a list of blocks; show each image block with `image(block)`, or the model sees none of them.

### Limits

- A script may run 100,000,000 interpreter steps and use 256 MB of memory. A loop that calls no tool is stopped only by the step limit, not by `timeout_ms` or Esc.
- Each `codemode` call runs in its own interpreter; nothing but `store()` values carries over.
- Runtime errors carry no line number; syntax errors do.

## Open Roam

Run `bloodpie-chord` and open the link it prints (`http://127.0.0.1:8734/?token=…`). The link signs your browser in; without it the host answers nothing. Create a document, edit it and press **Ctrl+S** or **⌘S** to save. If another tab saves first, copy your changes before reloading.

Chord stores documents in `chord-store.json` in the directory where you start it. Set `CHORD_STORE` to choose a different file or `CHORD_PORT` to change the port.

The host makes a new secret each time it starts and keeps it beside the store, in `chord-store.json.token`, readable only by you. A script sends it with each request: `curl -H "Authorization: Bearer $(cat chord-store.json.token)" http://127.0.0.1:8734/docs`. To federate with another host, `POST /federate` takes `{"peer": "<address>", "token": "<that host's secret>"}`; the peer must be an `https://` address or `http://` on this machine.

## Recover a damaged session

Keep the original file. From a source build with the recovery command, run:

```sh
bloodpie recover-session /path/to/damaged.jsonl /path/to/recovered.jsonl
```

Choose an unused destination. Recovery copies the intact prefix before the first unreadable record and reports where it stopped. Records after the break are not included. Inspect the result before resuming with `--session /path/to/recovered.jsonl`. If a write fails because another process changed the file, reopen the current version instead of retrying the entire agent turn. In the terminal UI, `/clone` saves your current conversation separately.

## Large files

The read tool accepts regular text files up to 4 MiB and images up to 8 MiB. Grep skips files above 2 MiB, limits context to 100 lines and truncates results at 256 KiB. Narrow the search or split large inputs when these limits are reached.

## Extensions

An extension is a Lua file that adds tools, slash commands, command-line flags and shortcuts, and that can watch or change what the agent does (ask before a dangerous command, rewrite what you type, add to the system prompt). Bloodpie loads the `.lua` files in the `extensions` folder of your settings folder, those of a trusted project (`.bloodpie/extensions`), and any file named with `-e path/to/file.lua`; `--no-extensions` loads only the files named with `-e`. Extensions run with your rights: load only files you trust.

Twenty-three examples are in [examples/extensions](examples/extensions). Try one with `bloodpie -e examples/extensions/permission-gate.lua`. The [extension reference](EXTENSIONS.md) lists every function, event and hook.

### Schema builders

Lua extensions can declare tool `parameters` and `outputSchema` with the built-in `schema` table (from `schema_builders.blood`):

```lua
parameters = schema.obj({
  text = schema.str({ description = "Note text" }),
  pin = schema.opt(schema.bool()),
}, { open = true })
```

Available builders and helpers:

- Scalars and literals: `schema.str(options)`, `schema.num(options)`, `schema.int(options)`, `schema.bool(options)`, `schema.nul(options)`, `schema.unknown(options)`, `schema.lit(value, options)`, `schema.oneOf(values, options)`
- Composites: `schema.obj(properties, options)`, `schema.opt(inner)` (marks an optional property of `schema.obj`), `schema.arr(items, options)`, `schema.tuple(items, options)`, `schema.map(value, options)`, `schema.union(schemas, options)`, `schema.nullable(inner, options)`, `schema.recursive(id, build)`
- JSON helpers: `schema.list(table)` (encodes `{}` as `[]`), `schema.null` (encodes JSON `null`), `schema.json(value)` (serializes to JSON text)

`schema.obj` requires every property not wrapped in `schema.opt` and sets `additionalProperties: false` unless `{ open = true }` is passed. Keys and `required` lists are sorted alphabetically. Pi's `bigint`, `bytes`, and `unsafe` have no counterpart in JSON/Lua.

## Background goals (experimental, Linux)

Use a **trusted checkout** with a clean commit or backup. The agent can edit files. The verifier runs with your user permissions. Use a reviewed verifier the agent cannot modify. The limits below are resource controls, not a sandbox. Keep the Python 3.10+ helper `bloodpie-goal.py` and `bloodpie_memory.py` beside the executable. A running systemd user manager (v254+), cgroup v2 with delegated memory and CPU controllers, and a connected model are required. Use `/login` to store credentials; don't put keys in the checklist, command line, or verification output. The user service does not inherit arbitrary terminal environment variables.

### From the terminal UI

In either `bloodpie` or `bloodpie-tui`, type `/goal` for help or use Tab to complete a subcommand. The line REPL accepts the same commands. Select a connected model with `/model` before starting. `/goal start` uses the selected model unless you pass `--model provider/id`. Quote paths and verification commands containing spaces.

```text
/goal start AUDIT-ROADMAP.md --dry-run
/goal start TASKS.md --verify "python3 scripts/test-goal-memory.py" --memory-mib 1536 --budget-usd 1
/goal status
/goal pause
/goal resume
/goal stop
```

These are local controls, not chat prompts. The worker runs independently of your conversation. Closing the UI does not stop it. Use `/goal status` to refresh the progress report, or `bloodpie goal status` from the same directory. `/goal start --help` lists the limits. Keep `bloodpie`, `bloodpie-tui`, `bloodpie-goal.py`, and `bloodpie_memory.py` together.

### From the CLI

Run these commands from the **same project directory**. First preview the next item without launching a model:

```sh
./bloodpie goal start AUDIT-ROADMAP.md --dry-run
./bloodpie goal start TASKS.md --verify 'python3 scripts/test-goal-memory.py' --memory-mib 1536 --cpu-percent 100 --seconds 1800 --max-steps 4 --budget-usd 1
./bloodpie goal status --json
./bloodpie goal pause
./bloodpie goal resume
./bloodpie goal stop
```

`start` selects unchecked Markdown tasks in file order, skipping fenced code blocks. `--model provider/id` overrides the configured model. One goal runs per working directory. The legacy Blood default `blood test` is now refused before any agent call. Supply `--verify` explicitly. The example above is only for a checklist testing the goal memory policy, not the project audit. It is parsed as arguments, not a shell expression. Use a reviewed script for a multi-command check. The verifier must actually exercise the task, including any fresh builds needed. The worker trusts its exit status; a passing test suite is not independent proof of every requirement. Never use an unconditional success command for real work.

The worker uses a fresh noninteractive turn with file and search tools only. Shell, code mode, extensions, MCP and automatic session persistence are disabled. It asks the agent not to edit the checklist. Only a normal `GOAL_READY:` reply followed by a successful verifier allows the worker to check off the item. Edits to the checklist detected during work block progress rather than being intentionally merged. The worker doesn't undo agent changes. Failed verification can feed the final 3,000 diagnostic characters back to the model on a retry, so avoid sensitive output. An explicit `GOAL_BLOCKED:` reply stops the loop.

Defaults: 1,536 MiB RAM for the service and its children, 512 MiB swap, 100% CPU (one core), 30 minutes, ten agent steps, two attempts per task, 4 MiB output per command and a **$1 reported-cost threshold**. Change these with `--memory-mib`, `--cpu-percent`, `--seconds`, `--max-steps`, `--attempts` and `--budget-usd`. Memory cannot exceed 5 GiB and CPU cannot exceed 200%. Billing is checked **between agent steps**, not at the provider. A single step can include multiple requests and exceed the threshold; interrupted or unreported usage may not be counted. Set a provider-side budget for a hard spending cap. Missing prices block the run unless you explicitly use `--allow-unpriced`, intended for local models.

`pause` takes effect at the next attempt boundary. `stop` terminates the service and its descendants; unfinished edits may remain. `resume` continues a paused goal or acknowledges a blocked/interrupted one after review. Exhausted budgets require a new `start`. Only a confirmed non-OOM verifier crash may rerun verification without repeating a model call. Keep the verifier idempotent. A crash during a model call requires review, not automatic replay. The transient user service can outlive the terminal while the user manager runs; it does not install a permanent boot service. After logout or reboot, check status and resume if needed.

`status` reports the active task, counters, reason and private checkpoint path under `$XDG_STATE_HOME/bloodpie/goals` (default `~/.local/state/bloodpie/goals`). The same folder contains `verify.log` and verification receipts. `--json` is available on each subcommand. To test goal control without an external account on a supported Linux host, run `python3 scripts/test-goal.py ./bloodpie`.


### Changing verification on resume

Use `resume --verify` to replace the command for all remaining tasks in a paused, blocked or interrupted goal. The CLI and TUI use the same checkpoint. Quoted arguments are supported; no shell is invoked automatically. The executable must be on PATH or be an executable file. For example, preview a lightweight static check:

```text
./bloodpie goal resume --dry-run --verify "blood check"
/goal resume --dry-run --verify "blood check"
```

A resume preview checks the remaining budget, time, executable and current memory policy. It does **not** run the verifier, start the worker, or save the proposed change. The normal `start --dry-run` still only previews the checklist. To actually resume, repeat the command without `--dry-run` and include `--reviewed` when the worker requires incident review. For example, after inspecting the edits, billing and verification requirements, use `./bloodpie goal resume --reviewed --verify "python3 path/to/reviewed_tests.py"` with a real, reviewed test script. In the TUI use `/goal resume` with the same flags.

The new command takes effect only on a real resume. The model, cumulative steps, spending, remaining time, limits and historical receipts carry over. Omitting `--verify` retains the saved command. A replacement cannot override a memory refusal, reset exhausted budgets, or authorize a stopped goal. Choose a verifier covering every remaining item: a successful verifier can mark a task done. `blood check` alone is **not** adequate for runtime performance, native correctness or release verification.

### Goal memory safety and recovery

- A start preview is not an admission check; a resume preview checks current conditions but does not reserve resources. Before launching, before each turn and before verification, the supervisor checks Linux `MemAvailable`, 10-second memory pressure (host and cgroup PSI), and remaining memory under the tightest `memory.high` or `memory.max` in the cgroup hierarchy. It keeps 5 GiB for the host, does not count swap as RAM, and refuses work at 5% partial or 1% full PSI. The 512 MiB worker swap cap is unchanged.
- Native Blood builds, `blood test` (including VM invocations), and unknown Blood subcommands are refused inside goals. There is **no automatic downgrade**. `scripts/blood-limited.sh check` is a lightweight manual diagnostic, not proof of native correctness. A user-selected verifier only proves what it actually checks. Do not mark native or release tasks complete based on static checks.
- The wrapper and worker share a per-user nonblocking compiler lock, one job/thread/worker and a 64 MiB query cache. Blood commands in a worker stay in the existing service, not a sibling scope. Review scripts: the PATH guard is not a sandbox. Absolute compiler paths inside third-party scripts, overwritten PATH, unrelated tools and direct service-manager APIs are not reliably intercepted. Do not use a verifier that bypasses the guard. Other processes can consume memory after admission.
- A new `memory.events` OOM counter or systemd `oom-kill` result blocks the goal. The worker records the phase, a redacted command label, memory evidence and limits. A killed compiler or a swallowed refusal does not qualify as a verification pass. A bare signal or exit 137 is not proof of OOM. A restarted supervisor checks the stop record before doing work. Missing confirmation prevents automatic verification replay.
- Inspect `bloodpie goal status` or `/goal status` and the private checkpoint. The run's `*-memory.json` records safety incidents; `--json` omits raw verifier arguments. The private checkpoint still needs the configured verifier argv for resumption. Never put credentials there. Review partial edits, the last receipt and provider billing. Only after review, `bloodpie goal resume --reviewed` or `/goal resume --reviewed` acknowledges the incident. This does not override limits or allow a prohibited verifier. Do not retry a blocked native verifier. Plan separate supervised native verification instead.
- `python3 -B scripts/test-goal-memory.py` runs offline tests with simulated counters, fake commands and temporary checkpoints. It does not compile the application or connect to providers.
