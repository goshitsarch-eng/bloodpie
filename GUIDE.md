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
