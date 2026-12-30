# Bloodpie Desktop

A native window over the same agent core as the terminal UI. Sessions, settings,
credentials, extensions and slash commands are shared with `bloodpie`: the window
reads and writes `~/.bloodpie/agent`.

![A reply with headings, lists, code, a table, and tool diffs in dark mode](screenshots/reply.jpg)

![The same conversation in light mode](screenshots/tools.jpg)

![Slash commands](screenshots/commands.jpg)

![Model picker](screenshots/models.jpg)

![Settings](screenshots/settings.jpg)

![Opening a project](screenshots/projects.jpg)

The screenshots were taken against a local stand-in for a model provider. `reply.jpg`, `tools.jpg`, `settings.jpg`, `models.jpg`, `projects.jpg`, and `empty.jpg` show the current GoshUI Carbon layout (`chat-dark`, `chat-light`, `settings-dark`, `models-dark`, `projects-dark`, and `empty-dark`); `commands.jpg` is from the previous layout.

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
- `BLOODPIE_DESKTOP_SCRIPT=FILE` plays input from a file before the screenshot
  is taken, one step a line: `type TEXT`, `key NAME` (`enter`, `esc`, `tab`,
  `up`, `ctrl+o`, `alt+enter`…), `paste TEXT`, `wait` (until the reply ends),
  `sleep MS`, `open N` (entry N), `pageup`, `pagedown`, `earlier`, `latest`,
  `followup`, `restore`, `send`, `stop`, and `shoot` (take the picture now,
  while a reply runs).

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

## The conversation

The transcript scrolls with the wheel, PageUp and PageDown. It stays at the
newest entry until you scroll away; **Jump to latest** above the composer goes
back. A long session shows its newest entries, with **Show earlier messages**
at the top for the rest.

- **Replies** are drawn as Markdown: headings, bold, italic, struck-out text,
  inline code, links (a click opens the browser), bullet, numbered and task
  lists (a numbered list counts on from its first number), quotes, rules, tables with wrapping cells, and code blocks with
  syntax colours and their own **Copy**. **Copy** under a reply takes all of
  it, as does Ctrl+Shift+C.
- **Your messages** are drawn as Markdown too. One that called a skill shows
  `[skill] name`; a click, or Ctrl+O, shows the skill's text.
- **Thinking** is a block you open and close with a click; Ctrl+T shows or
  hides all of it, leaving the line `Thinking...`.
- **Tool calls** are rows with a mark (running, done, failed), the tool and
  what it was asked, a count of lines or of added and removed lines, and a
  timer. A row shows the first lines of its output (the last ones for a
  command), as many as Pi shows, and a file that was read is its header only;
  a click on the row, or Ctrl+O for all rows, shows everything, the arguments,
  **Copy output** and, for a file, **Open file**. An edit is a diff with line numbers, coloured rows and
  the changed words marked. Reading a skill shows as `[skill] name`, an
  instruction file as `read resource` and Bloodpie's own documentation as
  `read docs`. A running call shows its arguments as soon as it starts. Images a tool returns, and images sent
  with a prompt, are shown.
- `!command` output is a row of its own; `!!command` is marked as not sent to
  the model.
- An error is a red card that says what failed, and after how many attempts;
  a retry counts down and says why; compaction and branch summaries are cards
  that open to show the summary.
- The app's own word about a setting ("thinking blocks: hidden") is a faint
  line, and the next one takes its place.

## The composer

Under the composer, **@ File** starts a file mention, **/ Commands** lists the
slash commands, **Paste** pastes text, files and pictures, **Thinking** steps
the thinking level, and **Undo** and **Redo** appear when there is something
to take back. **Send** sends. While a reply runs there are three buttons:
**Steer** sends the draft into the running reply, **Queue** keeps it until the
reply has finished, **Stop** ends the reply.

- Typing `@` lists the project's files, hidden ones too, leaving out what
  `.gitignore` names; typing more narrows the list by name. `/` lists the
  commands. Up, Down, PageUp, PageDown and the wheel move in the list, Tab or
  a click takes a choice, Esc closes it. Tab with no `@` completes a path.
- Messages sent while a reply runs wait in a list above the composer, each
  with **Edit** and **Remove**; **Edit all** or Alt+Up puts them back in the
  composer. Stopping the reply does the same, so nothing typed is lost.
- A paste of more than ten lines or a thousand characters shows as
  `[paste #1 +12 lines]` until it is sent; Backspace removes it whole. Copied
  files are pasted as their paths, a copied picture as the path of a file
  holding it (needs `wl-paste` or `xclip`).
- A draft that starts with `!` is a shell command, and the composer says so.
- A draft longer than eight rows scrolls, with a count of the rows above and
  below.

## Settings

**Settings** in the header, Ctrl+, or `/settings`. Changes apply at once and are
saved; Esc goes back to the conversation.

| Tab | What it holds |
|---|---|
| General | Appearance (desktop theme, density, high contrast, reduce motion, text size, session list, tool output), shared quick settings, and the full searchable 82-entry settings catalog |
| Models | The model and thinking level, with a searchable list of the models of connected providers |
| Accounts | Every provider: add, replace or remove an API key, or sign in with ChatGPT. Keys from environment variables are shown as connected |
| MCP | Configured MCP servers, status checks, enable and exposure toggles, and OAuth sign-in with loopback callback and paste fallback |
| Resources | Package and top-level extensions, skills, prompt templates, and themes with global and project overrides |
| Project | The folder, its trust, and the instruction files, MCP servers and prompt commands it brings |
| Shortcuts | The keys |
| About | The version, changelog viewer, crash log, and where Bloodpie keeps its files |

The desktop interface uses sharp Carbon surfaces, 1 px hairlines, and 3 px semantic left bars adapted from IBM Carbon Design System v11.122.1 tokens (`gui/goshui_tokens.blood`). Under **General, Appearance**, you can choose:

- **Desktop theme**: `Follow shared` (tracks `settings.json`), or one of six themes (`White`, `Gray 10`, `Gray 50`, `Gray 75`, `Gray 90`, `Gray 100`). Changing the shared `settings.json` theme clears the desktop override.
- **Density**: `Compact`, `Standard`, or `Comfortable` heights for the header, rows, tabs, and status bar.
- **High contrast**: promotes secondary text and borders to primary and inverse roles.
- **Reduce motion**: snaps interactive transitions immediately.

Theme, model, thinking level and the agent's options are written to the
`settings.json` the terminal app uses, and keys to `auth.json` (mode 600), so
both programs agree. Window-only options (desktop theme override, density, high
contrast, reduce motion, text size, the session list, tool output and recent
folders) are kept in `desktop.json` beside them.

## Project trust

A project's MCP servers, extensions, skills and prompt files are used only once
you trust it, as in the terminal UI. The app uses the saved decision. In a
folder that brings such files and has no decision, a panel above the composer
asks: **Trust this folder** turns them on and reloads, **Keep them off** records
the refusal. Either can be changed later under Settings, Project.

## Keys

| Key | Action |
|---|---|
| Enter | Send. While a reply is running, steer it |
| Alt+Enter | While a reply is running, queue a follow-up (new line when idle) |
| Shift+Enter, Ctrl+J | New line |
| Esc | Close the list of choices, stop the reply (what waited goes back in the composer), or (twice) open the session tree |
| Alt+Up | Take back the messages that wait |
| Up, Down | Move in a multi-line draft; at its first or last row, recall earlier prompts |
| Tab | Take the highlighted command or file; complete a path |
| Ctrl+Z, Ctrl+- / Ctrl+Shift+Z | Undo / redo in the composer |
| Ctrl+A, X, V | Select all, cut, paste. Ctrl+C copies the selection; with none it stops the reply or clears the draft |
| Ctrl+Shift+C | Copy the last reply |
| Ctrl+Left, Ctrl+Right, Alt+B, Alt+F | Move by words |
| Home, End, Ctrl+E / Ctrl+Home, Ctrl+End | Start and end of the line / of the draft |
| Ctrl+Backspace, Ctrl+W, Alt+D, Ctrl+Delete | Delete a word |
| Ctrl+K, Ctrl+U | Delete to the end / the start of the line |
| Ctrl+Y, Alt+Y | Put back what was deleted; step through earlier deletions |
| Ctrl+] then a character | Jump to its next place (Ctrl+Alt+]: the one before) |
| Ctrl+O | Show or hide all of every tool call's output |
| Ctrl+T | Show or hide thinking |
| PageUp, PageDown | Scroll the transcript, or a draft longer than eight rows |
| Ctrl+, | Settings |
| Ctrl+Shift+O | Open a project |
| Ctrl+L | Choose a model |
| Ctrl+P, Ctrl+Shift+P | Cycle models |
| Shift+Tab | Cycle the thinking level |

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
buttons under a reply, on a code block, on a tool call's output and on an
error). Files cannot be dropped on the window: the library delivers no drop
events on Linux, so use **Paste**, `@` or Tab. The clipboard is read as text
by the library; copied files and pictures are read with `wl-paste` or `xclip`
when one is installed. Italic text needs IBM Plex Sans Italic (shipped in the
release packages; found through fontconfig in a source build) and is upright
without it. A Mermaid block is shown as its source, and LaTeX as written; HTML is shown as text, without its comments. There is no system file dialog, so folders are chosen on
the app's own project screen. GitHub Copilot and Google AI Ultra sign in from a
terminal (`bloodpie auth login NAME`); the Accounts tab copies the command.
