# Bloodpie user guide

**Bloodpie and Blood are experimental. Use at your own risk.** Bloodpie can edit files and run shell commands. Start in a disposable project or a clean checkout. Read the [release audit](RELEASE-AUDIT.md) before connecting an account.

## Install

On Linux ARM64, download the complete `.tar.gz` from [Releases](https://github.com/goshitsarch-eng/bloodpie/releases). Extract it and run `./bloodpie` from that folder to try the terminal interface. The archive includes the model catalog and the Chord server.

To use Bloodpie from any project, run these commands from the extracted folder. They preserve an existing catalog.

```sh
mkdir -p "$HOME/.local/bin" "$HOME/.bloodpie/agent"
cp bloodpie bloodpie-tui bloodpie-chord "$HOME/.local/bin/"
test -e "$HOME/.bloodpie/agent/catalog.json" || cp catalog.json "$HOME/.bloodpie/agent/"
export PATH="$HOME/.local/bin:$PATH"
```

For a source build, install [Blood](https://github.com/anomalyco/blood) and Clang 16 or newer, then run `./scripts/install.sh` from the repository. The preview was tested with Blood 0.0.25. Keep `~/.local/bin` on your shell’s `PATH`.

## Connect a provider

Run `bloodpie` in your project directory. Enter one of these commands in chat.

1. `/login anthropic` opens the Anthropic API key editor.
2. `/login openai` opens the OpenAI API key editor.
3. `/login openai-codex` opens ChatGPT in your browser. Press **Ctrl+Y** to copy the login link if the browser does not open.

For an API key, paste it into the key editor and press **Enter** to save. **Ctrl+R** toggles visibility, **Ctrl+U** clears the field and **Esc** cancels. Keep keys out of chat messages.

For a remote terminal, run `bloodpie auth login openai-codex --no-browser` in the shell. Open the printed link and paste the full redirect URL back into the same terminal.

Bloodpie stores credentials in plaintext in `~/.bloodpie/agent/auth.json` by default. Use `/logout` to remove a saved credential. Keys set in the environment may still be active.

## Choose a model

Open `/model`, type to filter, then press **Enter**. Check the provider and model in the footer. The first part of a model path selects the provider. For example, `openai/gpt-5.4` uses OpenAI directly, while `openrouter/openai/gpt-5.4` uses OpenRouter.

If the footer shows `faux/faux-1`, the offline test provider is active. Check that a provider is connected, then select a model. If you set `BLOODPIE_HTTP=0`, unset it and restart Bloodpie to allow online requests.

## Work in chat

**Enter** sends a message or queues your next message. **Esc** interrupts a running turn. **Up** and **Down** recall prompts, **Tab** completes commands and **Page Up** and **Page Down** scroll the transcript.

Use `/compact` to summarize older context in a long chat. Use `/new` to start another session and `/resume` to return to a saved one. Sessions live in `~/.bloodpie/agent/sessions` by default. Type `/quit` to exit.

## Use the shell

Try the offline test provider without an account. It echoes the prompt so you can check the installation.

```sh
bloodpie --offline --no-session -p "hello"
```

After connecting a provider, list available models or run a single prompt. JSON mode emits one event per line.

```sh
bloodpie --list-models
bloodpie -p "Explain how this project starts"
bloodpie --mode json -p "List the test suites"
```

## Open Roam

Run `bloodpie-chord` and open [Roam](http://127.0.0.1:8734/). Create a document, edit it and press **Ctrl+S** or **⌘S** to save. If another tab saves first, copy your changes before reloading.

Chord stores documents in `chord-store.json` in the directory where you start it. Set `CHORD_STORE` to choose a different file or `CHORD_PORT` to change the port.

## Recover a damaged session

Keep the original file. From a source build with the recovery command, run:

```sh
bloodpie recover-session /path/to/damaged.jsonl /path/to/recovered.jsonl
```

Choose an unused destination. Recovery copies the intact prefix before the first unreadable record and reports where it stopped. Records after the break are not included. Inspect the result before resuming with `--session /path/to/recovered.jsonl`. If a write fails because another process changed the file, reopen the current version instead of retrying the entire agent turn. In the terminal UI, `/clone` saves your current conversation separately.

## Large files

The read tool accepts regular text files up to 4 MiB and images up to 8 MiB. Grep skips files above 2 MiB, limits context to 100 lines and truncates results at 256 KiB. Narrow the search or split large inputs when these limits are reached.

## Background goals (experimental, Linux)

Use a **trusted checkout** with a clean commit or backup. A goal runs a coding agent and your verification command with your user's filesystem and shell permissions. The limits below are resource controls, not a sandbox. Keep the Python 3.10+ helper `bloodpie-goal.py` beside the executable. A running systemd user manager (v254+), cgroup v2 with delegated memory and CPU controllers, and a connected model are required. Use `/login` to store credentials; don't put keys in the checklist, command line, or verification output. The user service does not inherit arbitrary terminal environment variables.

### From the terminal UI

In either `bloodpie` or `bloodpie-tui`, type `/goal` for help or use Tab to complete a subcommand. The line REPL accepts the same commands. Select a connected model with `/model` before starting. `/goal start` uses the selected model unless you pass `--model provider/id`. Quote paths and verification commands containing spaces.

```text
/goal start AUDIT-ROADMAP.md --dry-run
/goal start AUDIT-ROADMAP.md --verify "blood test" --memory-mib 2048 --budget-usd 1
/goal status
/goal pause
/goal resume
/goal stop
```

These are local controls, not chat prompts. The worker runs independently of your conversation. Closing the UI does not stop it. Use `/goal status` to refresh the progress report, or `bloodpie goal status` from the same directory. `/goal start --help` lists the limits. Keep `bloodpie`, `bloodpie-tui`, and `bloodpie-goal.py` together.

### From the CLI

Run these commands from the **same project directory**. First preview the next item without launching a model:

```sh
./bloodpie goal start AUDIT-ROADMAP.md --dry-run
./bloodpie goal start AUDIT-ROADMAP.md --verify 'blood test' --memory-mib 2048 --cpu-percent 100 --seconds 1800 --max-steps 4 --budget-usd 1
./bloodpie goal status --json
./bloodpie goal pause
./bloodpie goal resume
./bloodpie goal stop
```

`start` selects unchecked Markdown tasks in file order, skipping fenced code blocks. `--model provider/id` overrides the configured model. One goal runs per working directory. The default verifier is `blood test` in a Blood package; otherwise pass `--verify`. It is parsed as arguments, not a shell expression. Use a reviewed script for a multi-command check. The verifier must actually exercise the task, including any fresh builds needed. The worker trusts its exit status; a passing test suite is not independent proof of every requirement. Never use an unconditional success command for real work.

The worker uses a fresh noninteractive turn with extensions, MCP and automatic session persistence disabled. It asks the agent not to edit the checklist. Only a normal `GOAL_READY:` reply followed by a successful verifier allows the worker to check off the item. Edits to the checklist detected during work block progress rather than being intentionally merged. The worker doesn't undo agent changes. Failed verification can feed the final 3,000 diagnostic characters back to the model on a retry, so avoid sensitive output. An explicit `GOAL_BLOCKED:` reply stops the loop.

Defaults: 1,536 MiB RAM for the service and its children, 512 MiB swap, 100% CPU (one core), 30 minutes, ten agent steps, two attempts per task, 4 MiB output per command and a **$1 reported-cost threshold**. Change these with `--memory-mib`, `--cpu-percent`, `--seconds`, `--max-steps`, `--attempts` and `--budget-usd`. Memory cannot exceed 5 GiB and CPU cannot exceed 200%. Billing is checked **between agent steps**, not at the provider. A single step can include multiple requests and exceed the threshold; interrupted or unreported usage may not be counted. Set a provider-side budget for a hard spending cap. Missing prices block the run unless you explicitly use `--allow-unpriced`, intended for local models.

`pause` takes effect at the next attempt boundary. `stop` terminates the service and its descendants; unfinished edits may remain. `resume` continues a paused goal or acknowledges a blocked/interrupted one after review. Exhausted budgets require a new `start`. A crash during verification can rerun the verifier without repeating the model call, so keep the verifier idempotent. A crash during a model call requires review, not automatic replay. The transient user service can outlive the terminal while the user manager runs; it does not install a permanent boot service. After logout or reboot, check status and resume if needed.

`status` reports the active task, counters, reason and private checkpoint path under `$XDG_STATE_HOME/bloodpie/goals` (default `~/.local/state/bloodpie/goals`). The same folder contains `verify.log` and verification receipts. `--json` is available on each subcommand. To test goal control without an external account on a supported Linux host, run `python3 scripts/test-goal.py ./bloodpie`.
