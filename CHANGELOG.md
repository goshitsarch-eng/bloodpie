# Changelog

What changed in each Bloodpie release, newest first. After an upgrade, Bloodpie shows the entries that are new since the version you last ran; `/changelog` shows all of them.

## [Unreleased]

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
