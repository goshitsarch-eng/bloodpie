# Bloodpie Desktop

A native window over the same agent core as the terminal UI. Sessions, settings,
credentials, extensions and slash commands are shared with `bloodpie`: the window
reads and writes `~/.bloodpie/agent`.

![A reply with headings, lists, code and a table](screenshots/reply.jpg)

![Tool calls, with an edit's diff and the output of a test run](screenshots/tools.jpg)

![Slash commands](screenshots/commands.jpg)

![Model picker](screenshots/models.jpg)

![Settings](screenshots/settings.jpg)

![Opening a project](screenshots/projects.jpg)

The screenshots were taken against a local stand-in for a model provider.

## Run

    bloodpie-desktop [--project DIR] [--prompt TEXT | --draft TEXT] [--view NAME] [--size WxH] [--screenshot FILE.png]

- `--project DIR` is the directory the agent works in. Without it, the current
  directory is used. Started from a menu, which runs programs in your home
  folder, the app goes back to the last project you opened; the first time, it
  opens on the project screen.
- `--prompt` sends a message on start. `--draft` only fills the composer.
- `--view` opens on another screen: `projects`, `settings`, or a settings tab
  (`general`, `models`, `accounts`, `project`, `shortcuts`, `about`).
- `--screenshot` renders one frame to a PNG without opening a window, then exits.
- `BLOODPIE_HTTP=0` runs offline, as for the terminal program.

## Wayland

The app runs as a native Wayland client. GNOME draws no title bar for one that
draws none itself, so under GNOME it opens through XWayland. Set
`BLOODPIE_WAYLAND=1` to keep native Wayland there. At fractional display
scales an XWayland window can look soft.

## Projects

**Project: name** in the header, **Open folder…** under the session list,
Ctrl+Shift+O or `/open` shows the project screen:

- **Recent** lists the folders you have opened and others with saved sessions.
- **Browse** walks the disk: click a folder to go into it, type a path and
  press Enter, or use **Up one folder** and **Home**. Hidden folders are shown
  on request.
- **Open this folder** switches the window to the folder. **New window** keeps
  this one as it is and opens another.

Switching replaces the window with one on the new folder, so each window has
one project, trust decision and running reply. If a reply is running, the app
asks whether to open a new window or stop the reply first. `/open DIR` opens a
folder in a new window directly.

## Sessions

The sidebar lists this project's saved sessions; click one to open it. **Search
sessions** narrows the list as you type. The **…** beside a session renames or
deletes it, and for the open one also exports it as a web page, duplicates it or
summarises it to free up context. A deleted session goes to the desktop's trash
where there is one (`gio trash` or `trash`); otherwise its file is removed.

`/resume` lists saved sessions from every project and narrows as you type. In a
window too narrow for the sidebar, **Sessions** opens that list.

Under the composer, **Add file** starts an `@file` mention, **Commands** lists
the slash commands, **Send** sends, and while a reply runs **Stop** ends it and
**Queue** adds a follow-up.

## Settings

**Settings** in the header, Ctrl+, or `/settings`. Changes apply at once and are
saved; Esc goes back to the conversation.

| Tab | What it holds |
|---|---|
| General | Theme, text size, the session list, thinking and tool output, summarising long sessions, retries, steering and queued messages, cache warming, and whether new folders are trusted |
| Models | The model and thinking level, with a searchable list of the models of connected providers |
| Accounts | Every provider: add, replace or remove an API key, or sign in with ChatGPT. Keys from environment variables are shown as connected |
| Project | The folder, its trust, and the instruction files, MCP servers and prompt commands it brings |
| Shortcuts | The keys |
| About | The version and where Bloodpie keeps its files |

Theme, model, thinking level and the agent's options are written to the
`settings.json` the terminal app uses, and keys to `auth.json` (mode 600), so
both programs agree. What only the window has (text size, the session list,
tool output and recent folders) is kept in `desktop.json` beside them.

## Project trust

A project's MCP servers, extensions, skills and prompt files are used only once
you trust it, as in the terminal UI. The app uses the saved decision. In a
folder that brings such files and has no decision, a panel above the composer
asks: **Trust this folder** turns them on and reloads, **Keep them off** records
the refusal. Either can be changed later under Settings, Project.

## Keys

| Key | Action |
|---|---|
| Enter | Send. While a reply is running, queue a follow-up |
| Shift+Enter | New line |
| Alt+Enter | Steer the running reply (new line when idle) |
| Esc | Stop the reply, close a picker, or (twice) open the session tree |
| Up, Down | Recall earlier prompts; move in a multi-line draft |
| Tab | Complete a command or `@file`; matches show as you type `@` |
| Ctrl+O | Show or hide all of every tool call's output |
| Ctrl+A, C, X, V | Select all, copy, cut, paste in the composer |
| Ctrl+, | Settings |
| Ctrl+Shift+O | Open a project |
| Ctrl+L | Choose a model |
| Ctrl+P, Ctrl+Shift+P | Cycle models |
| Shift+Tab | Cycle the thinking level |
| Ctrl+T | Show or hide thinking |
| PageUp, PageDown | Scroll the transcript |

Shortcuts follow your `keybindings.json`, as in the terminal UI.

## Using the GPU anyway

wgpu hides a GPU whose Vulkan driver reports no conformance version. To allow it:

```sh
WGPU_ALLOW_UNDERLYING_NONCOMPLIANT_ADAPTER=1 bloodpie-desktop
```

For the launcher, put `env WGPU_ALLOW_UNDERLYING_NONCOMPLIANT_ADAPTER=1` in front
of the command on the `Exec=` line of a copy of `bloodpie.desktop` in
`~/.local/share/applications/`. It is off by default because such a driver is
untested by its own account and may draw wrongly. On an Apple M5 under Fedora the
GPU drew the same picture as the software renderer, to within one colour step.

## Icons

The drawings are the SVG files in `assets/` and `assets/icons/`; the small ones
are simpler versions for 32 px and below. `python3 scripts/make-icons.py`
(ImageMagick with librsvg) renders them into `assets/icons/`:

| System | File |
| --- | --- |
| Linux | `assets/bloodpie.svg` and `png/bloodpie-<size>.png`, installed by the deb and rpm |
| Windows | `bloodpie.ico` |
| macOS | `bloodpie.icns` |

The Windows and macOS files are ready for use, but no desktop app is built for
either system yet.

## Build

The desktop app needs native libraries that the command-line programs do not.

Linux (tested on Ubuntu 26.04 x86-64; the release container cross-compiles
ARM64 with `scripts/build-gui.py --target linux-arm64`):

- Blood 0.0.25 and Clang 19 or newer
- `libwayland-dev libxkbcommon-dev libxkbcommon-x11-dev libxcb1-dev
  libxcb-randr0-dev libfreetype-dev libharfbuzz-dev libfontconfig-dev`, and a
  Vulkan driver
- [wgpu-native v29](https://github.com/gfx-rs/wgpu-native/releases): headers in
  `/usr/local/include/webgpu/`, `libwgpu_native.so` in `/usr/local/lib`, then
  `sudo ldconfig`. Blood rejects headers outside the package for a fetched
  dependency, so a directory under `/opt` does not work.
- A Vulkan driver. One that does not report itself certified (seen with an Apple
  M5) is skipped, and the window draws in software with Mesa's `lvp` driver
  (`mesa-vulkan-drivers`). See [Using the GPU anyway](#using-the-gpu-anyway).
- IBM Plex fonts for a source build (Debian and Ubuntu: `fonts-ibm-plex`). The
  release packages carry their own copy in `fonts/` beside the program; without
  either, the system font is used and some marks may not draw.

```sh
printf '#!/bin/sh\nexec clang -DUI_LINUX_HAS_WGPU=1 "$@"\n' > wgpu-cc && chmod +x wgpu-cc
BLOOD_CC="$PWD/wgpu-cc" python3 scripts/build-gui.py --test
```

The binary is written to `dist/bloodpie-desktop`. The script assembles a Blood
workspace under `dist/` from copies of the core and `gui/`; the repository root
stays a standalone package, so CLI builds and tests need none of the above.

macOS and Windows builds have not been tried. Blood's `ui` library supports
macOS; its Windows support is experimental.

## Limits

These come from Blood 0.0.25's `ui` library on Linux: no screen-reader support,
no input method under Wayland, no horizontal scrolling and no file dialogs.

In this app: transcript text cannot be selected with the mouse (use the Copy
button under a reply). There is no system file dialog, so folders are chosen on
the app's own project screen. GitHub Copilot and Google AI Ultra sign in from a
terminal (`bloodpie auth login NAME`); the Accounts tab copies the command.
