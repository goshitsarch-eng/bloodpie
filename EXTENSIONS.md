# Bloodpie extensions

An extension is a Lua file that adds tools, slash commands, keyboard shortcuts, command-line flags,
providers and event handlers to Bloodpie. The API follows Pi's extension API (`pi.*`, `ctx.*`,
`ctx.ui.*`, the same event names and results), written in Lua instead of TypeScript.

Working examples are in [`examples/extensions/`](examples/extensions): each is a port of the Pi
example of the same name and has a test in `ext_examples_tests.blood`.

```lua
-- ~/.bloodpie/agent/extensions/hello.lua
pi.registerTool({
  name = "hello",
  description = "A simple greeting tool",
  parameters = { type = "object", properties = { name = { type = "string" } }, required = { "name" } },
  execute = function(toolCallId, params, signal, onUpdate, ctx)
    return { content = { { type = "text", text = "Hello, " .. params.name .. "!" } }, details = { greeted = params.name } }
  end,
})

pi.registerCommand("hello", {
  description = "Say hello",
  handler = function(args, ctx) ctx.ui.notify("Hello, " .. args .. "!", "info") end,
})

pi.on("tool_call", function(event, ctx)
  if event.toolName == "bash" and string.find(event.input.command or "", "rm -rf", 1, true) then
    return { block = true, reason = "Not in this project" }
  end
end)
```

## Contents

- [Where extensions load from](#where-extensions-load-from)
- [The Lua environment](#the-lua-environment)
- [Errors](#errors)
- [`pi`: the API object](#pi-the-api-object)
- [Tools](#tools)
- [Commands, shortcuts and flags](#commands-shortcuts-and-flags)
- [Events](#events)
- [`ctx`: the context passed to handlers](#ctx-the-context-passed-to-handlers)
- [`ctx.ui`: talking to the user](#ctxui-talking-to-the-user)
- [Providers, virtual models and MCP servers](#providers-virtual-models-and-mcp-servers)
- [Rendering](#rendering)
- [The older global-function form](#the-older-global-function-form)
- [Differences from Pi](#differences-from-pi)

## Where extensions load from

| Place | Loaded |
|---|---|
| `~/.bloodpie/agent/extensions/` | always |
| `<project>/.bloodpie/extensions/` | only when the project is trusted |
| paths in the `extensions` setting | always (a `.lua` file, or a folder searched like the two above) |
| installed packages | their extension files |
| `-e <path>` / `--extension <path>` | that file, for this run |

Inside a folder, these are extensions:

- every `*.lua` file directly in it;
- `<sub>/index.lua` of each subfolder;
- or, when a subfolder has a `package.json` with `"bloodpie": { "extensions": ["./src/a.lua", …] }`
  (`"pi"` is read as well), the listed `.lua` files instead of `index.lua`. Paths that leave the
  subfolder are ignored.

`--no-extensions` (`-ne`) skips all of these except the files named with `-e`. Discovered extensions
load first, then the `-e` files in the order given.

A file that registers nothing and listens to nothing is treated as a helper module, not an
extension. Use `require("name")` to load `name.lua` or `name/init.lua` from the extension's own
folder (`require("lib.util")` loads `lib/util.lua`). Nothing outside that folder can be required.

Extensions run with your rights: they can read and write files and run programs. A project's
extensions are therefore not loaded until you have trusted the project.

A file that cannot be loaded is reported at start-up as `Failed to load extension "<path>": <error>`;
a path given with `-e` that does not exist is reported as `Extension path does not exist: <path>`.
An extension that failed to load blocks every tool call and `!` command (its permission gate may be
the thing that failed) until it is fixed or Bloodpie is started with `-ne`.

Each extension file is evaluated once at start-up to learn what it registers, and once more for
each session. Keep top-level code to registrations; do work in `session_start`.

## The Lua environment

- Lua 5.1 with `string`, `table`, `math`, `pcall`, `error`, `setmetatable`, `tostring`, `tonumber`,
  `ipairs`, `pairs`, `next`, `select`, `type`, `unpack`. There are no coroutines and no `io`, `os`,
  `load`, `loadstring`, `dofile` or `debug`. Use `pi.fs`, `pi.exec`, `pi.now` and `require` instead.
- One Lua state per extension per session: local variables and upvalues keep their values between
  handlers for as long as the session lasts. A file that changed on disk is loaded again the next
  time it is called, with fresh state.
- Each call into an extension may run 5,000,000 VM steps. A handler that exceeds this is stopped,
  the failure is reported, and the extension's state is rebuilt on its next call.
- Nothing in a handler can wait: there is no `await`. Dialogs (`ctx.ui.select` and the others) block
  until the user answers and return the answer. Timers run between calls.
- `print(...)` inside a tool is added to the top of the tool's result. Elsewhere it goes to standard
  error (nowhere in the terminal app).
- JSON values are Lua tables. An empty Lua table encodes as `{}`; use `pi.json.array(list)` where an
  empty list must be `[]`. `null` in an object decodes to `nil` (the key is absent); inside an array
  it decodes to `pi.json.null`.
- The built-in tools are callable as functions: `tools_read`, `tools_write`, `tools_edit`,
  `tools_bash`, `tools_grep`, `tools_find`, `tools_ls` (each takes the tool's arguments as a JSON
  text or a table and returns the result text, raising on error) and `tool_call(name, args_json)`.
  These calls pass the `tool_call` and `tool_result` handlers of the *other* loaded extensions.
  `store_get(key)` / `store_set(key, value)` is the store shared with code mode scripts.
- `schema` builds JSON Schema tables for a tool's `parameters` and `outputSchema`, as Pi's examples
  use TypeBox: `schema.obj(properties, options)`, `schema.str(options)`, `schema.num(options)`,
  `schema.int(options)`, `schema.bool(options)`, `schema.nul(options)`, `schema.unknown(options)`,
  `schema.lit(value, options)`, `schema.oneOf(values, options)`, `schema.union(schemas, options)`,
  `schema.nullable(inner, options)`, `schema.arr(items, options)`, `schema.tuple(items, options)`,
  `schema.map(value, options)`, `schema.opt(inner)` (an optional property of `schema.obj`),
  `schema.recursive(id, build)`, `schema.list(table)`, `schema.null` and `schema.json(value)` (the
  JSON text). `schema.obj` forbids properties it does not name unless `options.open` is true;
  `Type.Object` in Pi allows them, so a port writes `schema.obj({ … }, { open = true })`.

## Errors

An extension cannot take Bloodpie down. A Lua error in a handler is caught, reported as an
`extension_error` event (`{"extensionPath": …, "event": …, "error": …}`, shown as
`Extension error (<path>): <error>`), and the other handlers and extensions still run.

There is one deliberate exception, the same as in Pi: **a failing gate blocks**.

- A `tool_call` handler (or `before_tool` function) that raises an error blocks that tool call. The
  model is told `Extension failed, blocking execution: <error>`; raise `error({ message = "…" })` to
  give the exact text.
- A `user_bash` handler that raises an error, or returns something that is not a valid result,
  stops the `!` command.
- An extension that did not load blocks tool calls and `!` commands, as above.

A tool's `execute` that raises an error produces an error result for the model
(`isError = true`, the error text as content); the run continues.

## `pi`: the API object

`pi` is a global table. Functions that register something may be called at top level or later
(from a handler or a command); later registrations take effect in the same session.

### Registration

| Function | Returns | Meaning |
|---|---|---|
| `pi.on(event, handler)` | function | Calls `handler(event, ctx)` for the [event](#events). Several handlers per event are allowed and run in order. The returned function removes the handler. |
| `pi.registerTool(definition)` | | A tool for the model. See [Tools](#tools). Registering the same name again replaces it. |
| `pi.registerCommand(name, options)` | | A slash command. `options` is `{ description, handler(args, ctx), getArgumentCompletions(prefix) }` or just the handler. |
| `pi.registerShortcut(key, options)` | | A key shortcut. `options` is `{ description, handler(ctx) }` or just the handler. |
| `pi.registerFlag(name, options)` | | A command-line flag `--name`. `options` is `{ description, type = "boolean" \| "string", default }`. |
| `pi.getFlag(name)` | value or `nil` | The flag's value for this run: `true`/`false` for a boolean flag, text for a string flag, the default when it was not given, `nil` for a flag this extension did not register. |
| `pi.registerMessageRenderer(customType, fn)` | | See [Rendering](#rendering). |
| `pi.registerEntryRenderer(customType, fn)` | | See [Rendering](#rendering). |
| `pi.registerToolRenderer(toolName, renderer)` | | See [Rendering](#rendering). |
| `pi.registerMarkdownTransformer(fn)` | | See [Rendering](#rendering). |
| `pi.registerProvider(name, config)` / `pi.unregisterProvider(name)` | | See [Providers](#providers-virtual-models-and-mcp-servers). |
| `pi.registerVirtualModel(model)` / `pi.unregisterVirtualModel(provider, id)` | | A model that routes each request to a real model. |
| `pi.registerMcpServer(name, config)` / `pi.unregisterMcpServer(name)` | | An MCP server definition. |
| `pi.getMcpServers()` | list | `{ { name, config } }` registered by this extension. |
| `pi.registerPendingNamespace(namespace, ready)` | function | Declares a tool namespace whose tools arrive later. `namespace` is a name or `{ name, … }`; `ready` is an optional function returning `true` once the tools are registered. The returned function marks it ready. |
| `pi.getPendingNamespaces()` | list | `{ { name, namespace } }` still pending. |

### Session and messages

| Function | Returns | Meaning |
|---|---|---|
| `pi.sendUserMessage(content, options)` | | Sends a message as the user. `content` is text or a list of `{ type = "text", text }` blocks. When the agent is idle it starts a turn. While the agent is working `options.deliverAs` must be `"steer"` (delivered before the next model call of the running turn) or `"followUp"` (after the turn); without it the call raises `Agent is already processing. Specify streamingBehavior ('steer' or 'followUp') to queue the message.` |
| `pi.sendMessage(message, options)` | | Adds a custom message `{ customType, content, display, details }` to the session (text alone is accepted). With `options.triggerTurn = true` when idle, or while the agent is working (unless `options.deliverAs = "nextTurn"`), its content is delivered to the model like `sendUserMessage` (`deliverAs` `"steer"` by default). |
| `pi.appendEntry(customType, data)` | | Adds a custom entry to the session file (not sent to the model). Read it back with `ctx.sessionManager.getEntries()`. |
| `pi.appendUsage(usage)` | | Records usage the extension caused: `{ kind, provider, model, input, output, cacheRead, cacheWrite }`. |
| `pi.setSessionName(name)` | | Names the session. |
| `pi.getSessionName()` | text or `nil` | The session's name. |
| `pi.setLabel(entryId, label)` | | Labels an entry; `nil` or `""` removes the label. |
| `pi.getCommands()` | list | Every slash command: `{ name, description, source = "extension" \| "prompt" \| "skill", sourceInfo = { source, path } }`. Extension commands first, then prompt templates and skills (the terminal app lists extension commands only). |

### Tools, model, settings

| Function | Returns | Meaning |
|---|---|---|
| `pi.getActiveTools()` | list of names | The tools the model may call now. |
| `pi.getAllTools()` | list | `{ name, description, parameters, sourceInfo }` for every tool. |
| `pi.setActiveTools(names)` | | Changes the active set. |
| `pi.setModel(model)` | boolean | Switches model. `model` is a table with `provider` and `id` (as `ctx.modelRegistry.find` returns) or `"provider/id"`. `false` when no model was named. |
| `pi.getThinkingLevel()` | text | `"off"`, `"minimal"`, `"low"`, `"medium"`, `"high"` or `"xhigh"`. |
| `pi.setThinkingLevel(level)` | | Changes it. |
| `pi.getSettings()` | table | The settings the host published (empty when it published none). |

`setActiveTools`, `setModel`, `setThinkingLevel`, `setSessionName` and the `ctx` session commands
are requests: the host carries them out when the handler has returned, then sends the matching
event (`model_select`, `thinking_level_select`, `session_info_changed`).

### Running programs, files, time

| Function | Returns | Meaning |
|---|---|---|
| `pi.exec(command, args, options)` | `{ stdout, stderr, code, killed }` | Runs a program with an argument list (no shell). `options.cwd` (default: the session's working directory), `options.timeout` in milliseconds. `code` is 127 when the program could not be started; `killed` is `true` after a timeout. |
| `pi.fs.readFile(path)` | text or `nil` | |
| `pi.fs.writeFile(path, text)` | boolean | Replaces the file. |
| `pi.fs.appendFile(path, text)` | boolean | |
| `pi.fs.exists(path)` | boolean | |
| `pi.fs.readdir(path)` | list | `{ name, type = "file" \| "dir" \| "symlink" \| "other" }`, sorted by name; empty when the folder cannot be read. |
| `pi.fs.mkdir(path)` | boolean | Creates the folder and its parents. |
| `pi.now()` | number | Milliseconds since 1970-01-01 UTC. |
| `pi.isoTime(ms)` | text | `ms` (default: now) as `2026-01-31T12:00:00Z`. |
| `pi.setTimeout(fn, ms)` / `pi.setInterval(fn, ms)` | id | Runs `fn` once after / every `ms` milliseconds. Timers run when Bloodpie next calls into the extension (any event, or the host's idle tick), never in the middle of a handler. |
| `pi.clearTimeout(id)` / `pi.clearInterval(id)` | | Cancels a timer. |
| `pi.getAgentDir()` | text or `nil` | The user's agent folder (`~/.bloodpie/agent`). |
| `pi.CONFIG_DIR_NAME` | | `".bloodpie"`. |

Relative paths in `pi.fs` are relative to the session's working directory. `pi.fs` and `pi.exec`
act directly, like Node's `fs` and `child_process` in a Pi extension: other extensions' `tool_call`
gates do not see them. Use `tools_write`, `tools_bash` or `ctx.executeTool` when they should.

### Helpers

| Name | Returns | Meaning |
|---|---|---|
| `pi.json.encode(value)` | text | |
| `pi.json.decode(text)` | value or `nil` | `nil` when the text is not JSON. |
| `pi.json.array(list)` | table | Marks a list so that it encodes as `[]` when empty. |
| `pi.json.null` | | The value standing for `null` inside arrays. |
| `pi.truncateHead(text, options)` / `pi.truncateTail(text, options)` | table | Keeps whole lines from the start / the end within `options.maxLines` (default 2000) and `options.maxBytes` (default 51200). Returns `{ content, truncated, truncatedBy = "lines" \| "bytes" \| nil, totalLines, totalBytes, outputLines, outputBytes }`. |
| `pi.DEFAULT_MAX_LINES`, `pi.DEFAULT_MAX_BYTES` | | 2000 and 51200. |
| `pi.formatSize(bytes)` | text | `"512B"`, `"2.0KB"`, `"1.5MB"`. |
| `pi.withFileMutationQueue(path, fn)` | what `fn` returns | Runs `fn`. Extension tools already run one at a time, so writes to one file never overlap. |
| `pi.store.get(key)` / `pi.store.set(key, value)` | value / | A JSON store of this extension's own, kept in `<project>/.bloodpie/extension-store.json` between sessions. `set(key, nil)` removes the key. |
| `pi.events.on(channel, handler)` | function | Listens on the bus shared by all extensions of the session; `handler(data)`. The returned function stops listening. |
| `pi.events.emit(channel, data)` | | Delivers `data` to every listener, in this extension at once and in the others right after the current handler returns. |
| `pi.tui.visibleWidth(text)` | number | Width in columns, ignoring colour codes. |
| `pi.tui.truncateToWidth(text, width, ellipsis)` | text | Cuts to `width` columns; `ellipsis` defaults to `"..."`. |
| `pi.tui.wrapText(text, width)` | list of lines | Wraps at spaces. |
| `pi.tui.matchesKey(data, key)` | boolean | Whether terminal input `data` is the key: `"enter"`, `"escape"`, `"tab"`, `"shift+tab"`, `"backspace"`, `"delete"`, `"space"`, `"up"`, `"down"`, `"left"`, `"right"`, `"home"`, `"end"`, `"pageup"`, `"pagedown"`, `"ctrl+<letter>"`, or a single character. |
| `require(name)` | the module's value | See [Where extensions load from](#where-extensions-load-from). |

## Tools

`pi.registerTool` takes a table:

| Field | Meaning |
|---|---|
| `name` | Required. A tool with a built-in's name replaces the built-in. |
| `description` | Shown to the model. |
| `parameters` | JSON Schema as a table (plain, or built with `schema`), or JSON text. Default: an object with no properties. |
| `execute(toolCallId, params, signal, onUpdate, ctx)` | Required. Returns the result (below). |
| `label` | Name shown to the user. |
| `promptSnippet` | One line for the "Available tools" part of the system prompt (print mode, line mode, RPC and the terminal app build the prompt with it). |
| `promptGuidelines` | Lines added to the system prompt's guidelines while the tool is offered. |
| `prepareArguments(args)` | Called before `execute`; returns the arguments to use (for accepting older argument shapes). |
| `executionMode` | `"sequential"` or `"parallel"`. |
| `outputSchema` | JSON Schema of `structuredContent`. |
| `exposure`, `namespace`, `annotations`, `defaultActive` | Passed to the host with the declaration. |

`params` is the decoded arguments table. `signal` is `{ aborted = false }`. `onUpdate(partial)`
sends a progress update (`{ content, details }`, or plain text) that the interface shows while the
tool runs (`tool_execution_update`). `ctx` is the [context](#ctx-the-context-passed-to-handlers)
with `ctx.toolCallId` set.

The result is a table (plain text is accepted too):

| Field | Meaning |
|---|---|
| `content` | List of `{ type = "text", text }` and `{ type = "image", data, mimeType }` blocks. |
| `details` | Any table: kept with the result for renderers and for the extension's own state; not sent to the model. |
| `isError` | `true` marks the result as an error. |
| `terminate` | `true` ends the agent's turn after this tool batch without another model call. |
| `structuredContent` | Machine-readable result, checked against `outputSchema`. |
| `usage` | Usage the tool caused (as `pi.appendUsage`). |

## Commands, shortcuts and flags

**Commands.** `pi.registerCommand("deploy", { description = "…", handler = function(args, ctx) … end })`
adds `/deploy`. `args` is the text after the command name. When two extensions register the same
name, the commands are offered as `/deploy:1` and `/deploy:2` in load order. A command handler may
use the session functions of `ctx` (`newSession`, `fork`, `navigateTree`, `switchSession`,
`reload`). `getArgumentCompletions(prefix)` returns a list of `{ value, label, description }` (or
`nil`); the terminal app requests argument completions through `tuiextui.blood`. Commands run in every host: typed in line mode or
the terminal app, given as the prompt in print mode (`bloodpie -p "/deploy prod"`), or sent as an
RPC `prompt`; RPC `get_commands` lists them first, with `"source": "extension"`.

**Shortcuts.** `pi.registerShortcut("ctrl+shift+p", { description = "…", handler = function(ctx) … end })`.
Only the terminal app has keys to press. Its own keys (`ctrl+c`, `ctrl+d`, `ctrl+l`, `shift+tab`,
`ctrl+p`, `ctrl+t`, `escape`, `enter`, `alt+enter`) cannot be taken; the conflict is shown at
start-up (`Extension shortcut 'ctrl+c' from <path> conflicts with built-in shortcut. Skipping.`).
When two extensions register the same key, the one loaded later wins, with a warning. A shortcut
runs when the app is idle.

**Flags.** `pi.registerFlag("plan", { description = "Start in plan mode", type = "boolean", default = false })`
makes `bloodpie --plan` valid and lists it in `--help` under "Extension CLI Flags". A string flag
takes `--name value` or `--name=value`; without a value the program stops with `Extension flag
"--name" requires a value`. As in Pi, a word that follows a boolean flag is taken as that flag's
value and dropped, so put the prompt before it or use `-p`. An option no extension registered
stops the program (`Unknown option: --name`). Read a flag with `pi.getFlag("plan")`, usually in
`session_start`. The flags of a project's extensions count once the project is trusted.

## Events

`pi.on(event, handler)`; the handler receives `(event, ctx)`. `event.type` is the event's name.
Unless a result is listed, what a handler returns is ignored. Handlers run in the order extensions
were loaded, and within an extension in the order they were registered.

A handler may be registered for any name; the table lists the events Bloodpie sends.

### Session

| Event | Fields | Result |
|---|---|---|
| `session_start` | `reason`: `"startup"`, `"new"`, `"resume"`, `"fork"`, `"reload"` | |
| `session_shutdown` | `reason` | |
| `session_info_changed` | `name` | |
| `session_before_switch` | `reason` (`"new"`, `"resume"`), `targetSessionFile` | `{ cancel = true }` stops the switch |
| `session_before_fork` | `entryId` | `{ cancel = true }` stops the fork |
| `session_before_compact` | `preparation`, `customInstructions`, `firstKeptEntryId`, `tokensBefore` as the host has them | `{ cancel = true }`, or `{ compaction = { summary, firstKeptEntryId, tokensBefore, details } }` to supply the summary |
| `session_before_tree` | `preparation` | `{ cancel = true }`, or `{ summary = { summary, details }, customInstructions, replaceInstructions, label }` |
| `session_tree` | `newLeafId`, `oldLeafId`, `targetId`, and the summary entry when one was written | |
| `session_compact`, `session_compact_failed` | | (also complete `ctx.compact`'s callbacks) |
| `resources_discover` | `cwd`, `reason` (`"startup"`, `"reload"`) | `{ skillPaths, promptPaths, themePaths }`: more places to load skills, prompt templates and themes from; all extensions' answers are joined |
| `project_trust` | `cwd` | `{ trusted = "yes" \| "no", remember = true }`; the first answer decides |

### Agent and model

| Event | Fields | Result |
|---|---|---|
| `input` | `text`, `images`, `source` (`"interactive"`, `"rpc"`, `"extension"`), `streamingBehavior` | `{ action = "continue" }` (default); `{ action = "transform", text, images }` (the next handler sees the new text); `{ action = "handled" }` (nothing is sent to the model) |
| `before_agent_start` | `prompt`, `images` (always empty today), `systemPrompt` | `{ systemPrompt = "…" }` replaces the system prompt for this run (the next handler sees it); `{ message = { customType, content, display, details } }` adds a custom message: it is sent with the prompt as a user message and stored in the session as a custom message entry (after the turn's entries). Both may be given. |
| `agent_start`, `agent_end` | | |
| `agent_before_settle` | | |
| `turn_start`, `turn_end` | `turnIndex` | |
| `prepare_turn` | `turn`, `model`, `thinkingLevel`, `tools` | Before each model request of a run: `{ systemPrompt, model, thinkingLevel, tools, messages, appendUser }` changes what that request uses. `model` is a table or `"provider/id"`; `tools` is the list of active tool names; `messages` are extra user messages (text or `{ role, content }`). |
| `context` | `messages`: each `{ index, role, content }` (`role` is `"user"`, `"assistant"` or `"toolResult"`; a tool result also has `toolCallId`, `toolName`, `isError`) | `{ messages = … }` replaces the messages sent to the model (not the stored session). Changing `event.messages` in place works too. A message that keeps its `index` is the same message, with new `content` if given; one without `index` is new; one left out is not sent. |
| `context_with_system` | `messages`, `systemPrompt` | as `context` |
| `finish_turn` | `turn`, `message`, `toolResults` | `{ action = "continue" }` asks for one more model request; `{ action = "end" }` ends the run; the first answer decides |
| `message_start` | `message` | |
| `message_end` | `message` | `{ message = … }` replaces the content of the assistant's message (what is stored, shown and sent on); it must keep the same `role` |
| `model_select` | `model`, `previousModel` (tables with `provider`, `id`), `source` (`"set"`, `"cycle"`, `"restore"`) | |
| `thinking_level_select` | `level`, `previousLevel` | |
| `cache_warming_decision` | as the host has them | `{ action = "warm" \| "stop" }`; the last answer wins |

### Tools and `!` commands

| Event | Fields | Result |
|---|---|---|
| `tool_call` | `toolName`, `toolCallId`, `parentToolCallId`, `input` | `{ block = true, reason = "…" }` stops the call and gives the model the reason (default `Tool execution was blocked`); add `terminate = true` to end the turn. Changing `event.input` in place changes the arguments. A handler that raises an error blocks the call. |
| `tool_result` | `toolName`, `toolCallId`, `input`, `content`, `details`, `isError` | `{ content, details, isError, usage, structuredContent, terminate }`: each field given replaces that part of the result; the next handler sees the changed result |
| `tool_execution_start`, `tool_execution_end` | `toolName`, `toolCallId` and what the host has | (`tool_start` and `tool_end` name the same events) |
| `user_bash` | `command`, `cwd`, `excludeFromContext` | `nil` runs the command as usual. `{ result = { output, exitCode, cancelled, truncated } }` uses that result instead of running it. `{ operations = { exec = function(command, cwd, options) … end } }` runs the command through `exec` (call `options.onData(text)` with output; return `{ exitCode }`). Anything else, or an error, stops the command. |

`tool_call` and `tool_result` handlers see every tool call: the model's, those made inside a code
mode script, and those another extension makes with `tools_*`, `tool_call` or `ctx.executeTool`.
An extension's handlers do not see the calls that extension itself makes.

Not sent by Bloodpie today: `before_provider_request`, `before_provider_headers`,
`after_provider_response` (the request is built inside the provider layer, which cannot reach the
session's extensions; a handler may be registered and is never called), `agent_settled`,
`message_update`, `tool_execution_update` (as an extension event), `provider_stream_event`,
`ui_prompt_start`, `ui_prompt_end`, `mcp_servers_change`.

### What each host does

| | Print mode (`-p`, `--mode json`) | Line mode | RPC | Terminal app and desktop |
|---|---|---|---|---|
| Extension state | one state for the run | one for the session | one for the session | one for the session |
| `session_start`, flags | before the first prompt | at start-up | at start-up | at start-up, in the background |
| `session_shutdown` | after the last prompt | on `/quit` | not sent | sent via worker |
| `typed` / `input` | each prompt | each line | each `prompt`, `steer`, `follow_up` | each line sent while idle (registered extension slash commands also run while busy) |
| `pi.sendUserMessage` while idle | runs as the next prompt | read as the next line | read as the next `prompt` | sent as if typed |
| How a message from `pi.sendUserMessage` is read | like a typed prompt: extension commands, the `input` event (source `interactive`), templates and skills | the same | like an RPC `prompt` (source `rpc`) | templates and skills; no extension command and no `input` event |
| `pi.setSessionName`, `setModel`, `setThinkingLevel`, `ctx.compact`, `ctx.shutdown`, session commands | not applied | as the typed command (`/name`, `/model`, `/thinking`, `/compact`, `/quit`, `/new`, `/fork`, `/resume`) | as the RPC command | as the typed command |
| `pi.setActiveTools` | from the next request | from the next request | from the next request | applied via worker |
| A tool registered after loading (`registerTool` in a handler) | offered from the next prompt | from the next prompt | from the next prompt | offered via worker |
| Shortcuts | none | none | none | when idle |
| Load failure | every failure, a hint, exit status 1 | the same | the same | terminal exits 1; desktop opens an error banner with `Reload`/`Dismiss` and `-ne` hint |


## `ctx`: the context passed to handlers

| Field | Meaning |
|---|---|
| `ctx.ui` | See [below](#ctxui-talking-to-the-user). |
| `ctx.mode` | `"tui"` (terminal app), `"line"` (line mode), `"rpc"`, `"print"` (no interface: `-p`, JSON mode). |
| `ctx.hasUI` | `true` when dialogs can be answered (every mode but `"print"`). |
| `ctx.cwd` | The session's working directory. |
| `ctx.model` | `{ provider, id, … }` of the current model, or `nil`. |
| `ctx.scopedModels` | The models of `--models`, when the host published them. |
| `ctx.thinkingLevel` | As `pi.getThinkingLevel()`. |
| `ctx.signal` | `{ aborted = false }`. |
| `ctx.toolCallId` | In a tool's `execute`: the id of the call. |
| `ctx.isIdle()` | `false` while the agent is working. |
| `ctx.hasPendingMessages()` | `true` when steering or follow-up messages are waiting. |
| `ctx.isProjectTrusted()` | |
| `ctx.abort()` | Stops the running turn. |
| `ctx.shutdown()` | Asks Bloodpie to exit when the current work is done. |
| `ctx.getContextUsage()` | `{ tokens, contextWindow, percent }` (`tokens` and `percent` are `nil` when unknown), or `nil`. `tokens` is the provider's count for the last reply, or an estimate from the messages; it is as of the start of the current prompt. |
| `ctx.getSystemPrompt()` | The current system prompt. |
| `ctx.getSystemPromptOptions()` | The parts the prompt was built from, when the host published them. |
| `ctx.compact(options)` | Starts compaction. `options.customInstructions`; `options.onComplete(result)` and `options.onError(err)` run when the host reports `session_compact` or `session_compact_failed`. |
| `ctx.executeTool(name, args)` | Runs a tool; returns `{ content = { { type = "text", text } }, isError }`. Other extensions' gates apply. |
| `ctx.tools.<name>(args)` | The same, as `ctx.tools.read({ path = "a.txt" })`. |
| `ctx.sessionManager` | Read-only view of the session (below). |
| `ctx.modelRegistry` | `getAll()`, `getAvailable()`: lists of model tables; `find(provider, id)`: one model or `nil`. |
| `ctx.waitForIdle()` | Returns at once: a command handler already runs between turns. |
| `ctx.newSession(options)` | Starts a new session. `options.parentSession`; `options.withSession(ctx)` runs when the new session has started. Returns `{ cancelled = false }`. |
| `ctx.fork(entryId, options)` | Forks at an entry. `options.position`, `options.withSession`. |
| `ctx.navigateTree(targetId, options)` | Moves to another point of the session tree. `options.summarize`, `customInstructions`, `replaceInstructions`, `label`. |
| `ctx.switchSession(sessionPath, options)` | Opens another session file. `options.withSession`. |
| `ctx.reload()` | Reloads extensions, skills, prompt templates and themes. |

`ctx.sessionManager`:

| Function | Returns |
|---|---|
| `getEntries()` | Every entry of the session file except the header, in Pi's entry format (`{ type = "message", id, parentId, timestamp, message = { role, content, … } }`, `{ type = "custom", customType, data }`, `{ type = "label", targetId, label }`, …). |
| `getBranch(fromId)` | The entries from the root to `fromId` (default: the current leaf). |
| `getLeafId()`, `getLeafEntry()` | The current position. |
| `getEntry(id)` | One entry or `nil`. |
| `getLabel(id)` | The entry's label or `nil`. |
| `getHeader()` | The session header (`{ type = "session", id, cwd, timestamp, … }`). |
| `getTree()` | Every entry, header included. |
| `getSessionFile()`, `getSessionId()`, `getSessionName()`, `getSessionDir()`, `getCwd()` | Text or `nil`. |

State that must follow the conversation (survive a resume, differ between branches) belongs in
entries: write it with `pi.appendEntry` or a tool result's `details`, and rebuild it in
`session_start` from `ctx.sessionManager.getBranch()`.

## `ctx.ui`: talking to the user

Dialogs return the answer. Without an interface (`ctx.hasUI == false`) they return at once with
`nil` (`false` for `confirm`).

| Function | Returns | Meaning |
|---|---|---|
| `ctx.ui.select(title, options, opts)` | the chosen text or `nil` | `options` is a list of texts. |
| `ctx.ui.confirm(title, message, opts)` | boolean | |
| `ctx.ui.input(title, placeholder, opts)` | text or `nil` | |
| `ctx.ui.editor(title, prefill)` | text or `nil` | Multi-line text. |
| `ctx.ui.notify(message, type)` | | `type` is `"info"` (default), `"warning"` or `"error"`. |
| `ctx.ui.setStatus(key, text)` | | A status item; `nil` removes it. |
| `ctx.ui.setWidget(key, content, options)` | | Lines above the editor, or below with `options.placement = "belowEditor"`; `nil` removes it. |
| `ctx.ui.setHeader(content)` / `ctx.ui.setFooter(content)` | | Replaces the header / footer; `nil` restores the built-in one. |
| `ctx.ui.setTitle(title)` | | The terminal or window title. |
| `ctx.ui.setEditorText(text)` / `ctx.ui.getEditorText()` | / text | The text in the input editor. |
| `ctx.ui.pasteToEditor(text)` | | Inserts at the cursor (replaces the text outside the terminal app). |
| `ctx.ui.setWorkingMessage(text)` | | The text beside the working indicator; `nil` restores the default. |
| `ctx.ui.setWorkingVisible(visible)` | | Shows or hides the working row. |
| `ctx.ui.setWorkingIndicator(options)` | | `{ frames = { … }, intervalMs = n }`; `nil` restores the default. |
| `ctx.ui.setHiddenThinkingLabel(label)` | | The label shown for hidden thinking. |
| `ctx.ui.setToolsExpanded(expanded)` / `ctx.ui.getToolsExpanded()` | / boolean | Whether tool output is shown in full. |
| `ctx.ui.theme` | | Colour and style functions (below). |
| `ctx.ui.getAllThemes()`, `ctx.ui.getTheme(name)`, `ctx.ui.setTheme(name)` | list, theme or `nil`, `{ success, error }` | |
| `ctx.ui.custom(factory, options)` | the component's name or `nil` | A component that takes the screen until it is done (below). |
| `ctx.ui.setEditorComponent(content)` / `ctx.ui.getEditorComponent()` | | Replaces the input editor with a component. |
| `ctx.ui.onTerminalInput(handler)` | function | `handler(data)` sees raw terminal input first: return `{ consume = true }` to swallow it or `{ data = "…" }` to change it. The returned function removes the handler. |
| `ctx.ui.addAutocompleteProvider(provider)` | | `provider.getSuggestions(lines, cursorLine, cursorCol)` returns `{ items = { { value, label, description } }, prefix }` or `nil`. |

`opts` for `select`, `confirm` and `input`: `timeout` in milliseconds (the dialog closes itself and
returns `nil`/`false`; enforced by the RPC client, shown as a countdown where the interface draws
one) and `signal` (a table; when its `aborted` field is already `true` the dialog is not shown).

`ctx.ui.theme`: `fg(colour, text)` and `bg(colour, text)` wrap `text` in the current theme's colour
of that name (`"accent"`, `"dim"`, `"muted"`, `"success"`, `"warning"`, `"error"`, `"text"`,
`"toolTitle"`, …; unknown names and hosts without a theme return the text unchanged), and `bold`,
`dim`, `italic`, `underline`, `inverse`, `strikethrough` take the text alone.

### What each kind of host does with these calls

| Call | Line mode | RPC | Terminal app |
|---|---|---|---|
| `select`, `confirm`, `input`, `editor` | asked on the terminal; a number picks an option | `extension_ui_request` / `extension_ui_response` (Pi's extension UI sub-protocol) | asked in the app |
| `notify` | printed | `notify` request with `notifyType` | shown as a notice |
| `setStatus`, `setWidget` | printed once | `setStatus` / `setWidget` requests | status line and widget areas |
| `setTitle` | terminal title | `setTitle` request | event for the interface |
| `setEditorText`, `pasteToEditor` | becomes the next input | `set_editor_text` request | editor |
| header, footer, custom components, editor component, working row, tools-expanded, autocomplete, terminal input | kept as state; nothing is drawn | not sent (as in Pi) | data and events for the interface; see below |

### Components

Wherever `content` is accepted (`setWidget`, `setHeader`, `setFooter`, `setEditorComponent`) it may
be a list of lines, one text, a component, or a function `(tui, theme)` returning a component.
A component is a table with `render(width)` returning a list of lines, and optionally
`handleInput(data)` and `invalidate()`. `tui.requestRender()` asks for a redraw.

`ctx.ui.custom(function(tui, theme, keybindings, done) … return component end, options)` shows a
component that receives all keys until it calls `done(result)`. Because nothing can wait in Lua,
`custom` returns at once; pass `options.onDone = function(result) … end` to continue when the
component finishes. `options.overlay = true` floats it over the conversation
(`options.overlayOptions` as in Pi). Outside the terminal app the component is never made and
`onDone(nil)` runs at once.

## Providers, virtual models and MCP servers

`pi.registerProvider(name, config)` adds or overrides a provider: `config` may hold `baseUrl`,
`apiKey` (the name of an environment variable, or a literal key), `api` (`"openai-completions"`,
`"anthropic-messages"`, …), `headers`, `authHeader`, and `models`: a list of
`{ id, name, reasoning, input, cost = { input, output, cacheRead, cacheWrite }, contextWindow, maxTokens }`.
With only `baseUrl` the built-in models of that provider are sent to another endpoint.

`pi.registerVirtualModel({ provider, id, name, thinkingLevels, contextWindow, maxTokens, route })`
adds a model that picks a real one per request. `route(request, ctx)` receives
`{ provider, id, thinkingLevel, reason, previousModel, previousThinkingLevel, state, prompt }` and
returns `{ model = "provider/id" or { provider, id }, thinkingLevel, state }`; `state` comes back in
the next request of the conversation.

`pi.registerMcpServer(name, config)` records an MCP server (`{ command, args, env }` or
`{ url, headers }`). The terminal and desktop apps merge these definitions into their MCP pool
(`tuiextui.blood:merged_mcp_configs`, `tuimcp.blood`); print, line, and RPC modes read MCP
configuration before extensions load and do not connect extension-registered servers yet.

## Rendering

These register how something is drawn. Each renderer returns a list of lines (or one text, or a
component whose `render(width)` returns lines); `options` is `{ expanded, width }`; `theme` is
`ctx.ui.theme`.

| Function | Renderer |
|---|---|
| `pi.registerMessageRenderer(customType, fn)` | `fn(message, options, theme)` for custom messages of that type |
| `pi.registerEntryRenderer(customType, fn)` | `fn(entry, options, theme)` for custom entries of that type |
| `pi.registerToolRenderer(toolName, { renderCall, renderResult })` | `renderCall(args, options, theme)` and `renderResult(result, options, theme)` for a tool (built-in tools included) |
| `pi.registerMarkdownTransformer(fn)` | `fn(text)` returns the Markdown to show instead; transformers chain |

In Pi the tool renderers are the `renderCall` and `renderResult` fields of the tool definition;
here they are registered separately so that built-in tools can be given one too. The terminal app
wires dialogs (with timeout countdowns), floating overlays, live components, custom
header/footer/editor/widgets, message/entry/tool renderers, Markdown transformers, `#` and
autocomplete providers, command argument completions, and `onTerminalInput`. The desktop app
renders extension dialogs (with countdowns), overlays, banners, widgets, and `#` completions.

## The older global-function form

Extensions written before `pi` existed keep working. They define global functions and variables:
`decls_json` (tool declarations as JSON text) with `handlers[name](args_json)`,
`virtual_models_json` with `route_virtual(request_json)`, `on_session()`,
`on_event(name, payload_json)`, `before_tool(name, args_json)` (return the arguments to allow,
`nil`/`false` to block, or `{"block":true,"reason":"…"}`), `after_tool(name, args_json, result_json)`,
`on_input(text, source)`, `prepare_turn(turn_json)` (with `TURN_STATE_JSON`),
`on_user_bash(payload_json)`, `on_project_trust(cwd)`, `on_warming_decision(payload_json)`,
`on_resources_discover(payload_json)` and `on_session_before_switch`, `on_session_before_fork`,
`on_session_before_compact`, `on_session_before_tree` (each `(payload_json)`),
`transform_context(json)` (the `context` event with JSON text: `{"messages":[…]}` in and out),
`finish_turn(json)` (returns `{"action":"continue"}` or `{"action":"end"}`) and
`prepare_arguments(json)` (`{"toolName":…,"arguments":{…}}`; a JSON object returned replaces the
arguments of the extension's own tool). They take and return JSON text. In one file both forms may
be used; the old function runs first.

## Differences from Pi

- Lua, not TypeScript; no npm packages (`require` loads sibling Lua files only).
- No `async`: dialogs block and return; `ctx.ui.custom` reports through `options.onDone`;
  `ctx.waitForIdle()` returns at once; session commands (`newSession`, `fork`, `navigateTree`,
  `switchSession`) and the `set…` requests take effect when the handler has returned.
- A message sent with `pi.sendUserMessage` is read like typed input (see the host table): Pi sends
  it without expanding templates or running commands, and marks the `input` event with source
  `extension`.
- `pi.getSettings()` and `ctx.getSystemPromptOptions()` are published by the terminal and desktop
  worker (`tuiextui.blood`). Print, line, and RPC modes still return empty tables.
- A provider registered after loading (`pi.registerProvider` in a handler) is recorded but the
  hosts read provider registrations at start-up only.
- An extension cannot call a model itself (no `complete`, `classify` or image generation from
  Lua), cannot implement a provider's streaming or OAuth login, and cannot watch files or keep a
  child process running between calls. Timers are checked between calls, so an animation needs the
  interface's tick.
- Tool renderers are registered with `pi.registerToolRenderer` instead of being fields of the tool.
- `pi.fs`, `pi.now`, `pi.isoTime`, `pi.json`, `pi.store`, `pi.tui` and `pi.getAgentDir` stand in for
  the Node and Pi modules a TypeScript extension would import.
