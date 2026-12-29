# Bloodpie Desktop

A native window over the same agent core as the terminal UI. Sessions, settings,
credentials, extensions and slash commands are shared with `bloodpie`: the window
reads and writes `~/.bloodpie/agent`.

![A reply with headings, lists, code and a table](screenshots/reply.jpg)

![Tool calls, with an edit's diff and the output of a test run](screenshots/tools.jpg)

![Slash commands](screenshots/commands.jpg)

![Model picker](screenshots/models.jpg)

The screenshots were taken against a local stand-in for a model provider.

## Run

    bloodpie-desktop [--project DIR] [--prompt TEXT | --draft TEXT] [--size WxH] [--screenshot FILE.png]

- `--project DIR` is the directory the agent works in. Without it, the current
  directory is used; a menu launcher usually starts in your home folder.
- `--prompt` sends a message on start. `--draft` only fills the composer.
- `--screenshot` renders one frame to a PNG without opening a window, then exits.
- `BLOODPIE_HTTP=0` runs offline, as for the terminal program.

## Wayland

The app runs as a native Wayland client. GNOME draws no title bar for one that
draws none itself, so under GNOME it opens through XWayland. Set
`BLOODPIE_WAYLAND=1` to keep native Wayland there. At fractional display
scales an XWayland window can look soft.

## Projects

The sidebar lists this project's sessions and, under them, up to five other
projects with saved sessions. Click one, or type `/open DIR`, to open it in a
new window. Each window has its own project, trust decision and running reply.

`/resume` lists saved sessions from every project and narrows as you type.

## Project trust

A project's MCP servers, extensions, skills and prompt files are used only once
you trust it, as in the terminal UI. The app uses the saved decision. Started
from a terminal in a project with no decision, it asks there before the window
opens. Started from a menu, it leaves the project untrusted; run `bloodpie` once
in the project to decide.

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
button under a reply), and opening another project means starting another window
with `--project`.
