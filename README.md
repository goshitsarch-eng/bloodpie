# Bloodpie

Bloodpie is a terminal coding agent based on [Pi](https://github.com/earendil-works/pi), rewritten in [Blood](https://github.com/anomalyco/blood). It explores repositories, edits files, runs commands, manages branching sessions, connects to MCP servers, runs Lua extensions and code mode scripts, and switches models without leaving chat. It ships a line prompt (`bloodpie`), a full-screen terminal interface (`bloodpie-tui`), JSON and RPC modes (`bloodpie-rpc`), a native Linux desktop window (`bloodpie-desktop`), and the local `bloodpie-chord` document host.

**Bloodpie and Blood are experimental. Use at your own risk.** Read the [release audit](RELEASE-AUDIT.md) before connecting accounts.

## Get started

Download a Linux archive or package from [Releases](https://github.com/goshitsarch-eng/bloodpie/releases), or build from source with `./scripts/install.sh` (requires Blood 0.0.25 and Clang 16 or newer).

Try the built-in echo provider without an account:

```sh
bloodpie --echo --no-session -p "hello"
```

`--offline` is a separate flag: like Pi, it disables automatic network calls at startup while keeping your real models.

Use `/login` to connect a provider and `/model` to choose a model. Try asking *Where does this project start, and how do I run its tests?*

Use `/new` to start fresh, `/resume` to reopen a saved chat, `/tree` to navigate branches, `/settings` to change settings, and `/help` to list commands.

## Terminal and CLI

`bloodpie-tui` renders Markdown, tables, links, syntax-highlighted code blocks, and live tool status in the terminal, sharing sessions and settings with `bloodpie` and `bloodpie-desktop`.

![Bloodpie terminal UI showing rendered Markdown, a table, Python code, the composer, and the status bar](docs/screenshots/tui.jpg)

`bloodpie -p` runs one-shot prompts and `--echo --no-session` works without an account.

![Bloodpie CLI running one-shot prompts](docs/screenshots/cli.jpg)

## Desktop app

The same agent runs in a native Linux window sharing sessions, settings, and sign-ins with the terminal program.

![Bloodpie Desktop in dark mode showing a reply, code block, table, and edit diff](gui/screenshots/reply.jpg)

![Bloodpie Desktop in light mode](gui/screenshots/tools.jpg)

![Bloodpie Desktop appearance and settings screen](gui/screenshots/settings.jpg)

Screenshots were captured against a local mock provider. Install the `bloodpie-desktop` package alongside `bloodpie`, or build it using the [desktop guide](gui/README.md).

## Background goals

On Linux with systemd, preview a Markdown checklist with `./bloodpie goal start TODO.md --dry-run`. See [background goals](GUIDE.md#background-goals-experimental-linux) for verification, resource, and billing limits before running an unattended worker.

## Documentation

- [GUIDE.md](GUIDE.md): installation, providers, terminal UI, `bloodpie env`, settings, `bloodpie config`, RPC, code mode, Lua `schema` builders, and background goals.
- [EXTENSIONS.md](EXTENSIONS.md): Lua extension API reference and 23 example ports in `examples/extensions/`.
- [CHANGELOG.md](CHANGELOG.md): release notes and unreleased changes.
- [PARITY.md](PARITY.md): feature-by-feature parity status against Pi, remaining gaps, and unverified areas.
- [PROGRESS.md](PROGRESS.md): engineering progress, wave history, recorded test counts, and platform status.
- [RELEASE-AUDIT.md](RELEASE-AUDIT.md): experimental preview security and verification notes.
- [NOTICE.md](NOTICE.md): upstream Pi (MIT), IBM Carbon tokens (Apache-2.0), and IBM Plex font (SIL OFL) attribution.

## Licence

Bloodpie is under the [MIT licence](LICENSE). It is derived from Pi, also MIT; see [NOTICE.md](NOTICE.md).
