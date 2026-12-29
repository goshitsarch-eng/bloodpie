# Bloodpie

Bloodpie is a terminal coding agent based on [Pi](https://github.com/earendil-works/pi), rewritten in [Blood](https://github.com/anomalyco/blood). It can explore a codebase, edit files, run commands and pick up a saved conversation. You can switch models without leaving the chat. The included Roam web editor lets you write and search local documents.

**Bloodpie and Blood are experimental. Use at your own risk.**

## Get started

Download the [Linux ARM64 archive](https://github.com/goshitsarch-eng/bloodpie/releases), extract it and run `./bloodpie` from the extracted folder. To build from source, run `./scripts/install.sh` with Blood and Clang 16 or newer.

Use `/login` to connect a provider and `/model` to choose a model. Try asking *Where does this project start, and how do I run its tests?*

Use `/new` to start fresh, `/resume` to reopen a chat and `/help` to see more commands.

## Desktop app

The same agent in a native window, for Linux. It shares sessions, settings and sign-ins with the terminal program.

![Bloodpie Desktop showing a formatted reply](gui/screenshots/reply.jpg)

Install the `bloodpie-desktop` package alongside `bloodpie`, or build it as described in the [desktop guide](gui/README.md).

## Background goals

On Linux with systemd, preview a Markdown checklist with `./bloodpie goal start TODO.md --dry-run`. See [background goals](GUIDE.md#background-goals-experimental-linux) for verification, resource and billing limits before running an unattended worker.

## Learn more

The [user guide](GUIDE.md) covers installation, provider setup, terminal shortcuts, scripting and Roam. The [extension reference](EXTENSIONS.md) describes the Lua API for extensions.

## Licence

Bloodpie is under the [MIT licence](LICENSE). It is derived from Pi, also MIT; see [NOTICE.md](NOTICE.md).
