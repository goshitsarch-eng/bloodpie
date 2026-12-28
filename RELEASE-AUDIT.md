# Bloodpie 0.1.0 preview

**Distribution recommendation** — keep this an experimental local preview. [Blood's security policy](https://github.com/anomalyco/blood/blob/main/.github/SECURITY.md) warns that its cryptography and TLS are unaudited and advises against production use. This affects HTTPS and sign-in. A production release needs a supported, reviewed transport and authentication stack.

## What the checks cover

| Area | Evidence |
| --- | --- |
| Native builds | Blood 0.0.25 on Linux arm64. Build the CLI, standalone TUI and Chord host separately. |
| Model selection | Offline RPC checks cover every provider name that also appears inside a gateway model ID. A real terminal exercises direct and gateway picks. |
| Long sessions | A real PTY exercises a 500-word reply, 1,000 more prompts, paging, compaction and exit. The test reads the JSONL back and checks reply order and file permissions. |
| Key login | A temporary home isolates the key editor, masked bracketed paste, key replacement, logout, opaque provider fields, malformed-file handling and file permissions. |
| Streaming | A loopback Anthropic-compatible fixture waits for the UI to show a delta before sending the final chunk. Blood tests cover tool calls and error events. |
| ChatGPT | A fake browser checks the local redirect and denial path. Synthetic token and HTTP fixtures check code exchange, renewal, account routing, request body and streamed reply handling. |
| CLI and agent | The offline scenarios exercise command output, local tools, fake MCP/llama servers, extensions, REPL and RPC. |
| Roam | Playwright exercises document creation, Unicode names, saving, search, narrow layout, concurrent editors, failed writes and malformed stores. |
| Packaging | Only named binaries, catalog, license and docs enter the archive. The script checks SHA-256, extracts it and runs a clean-home offline prompt. |

## Remaining release work

- Verify successful ChatGPT browser login, token renewal and sign-out with an authorized test account. Verify Anthropic API-key completion with a real account. Test the other supported providers individually. Catalog entries can change or require plan access.
- Run native checks on each intended platform. Validate the Docker and Nix environments and confirm glibc and CPU compatibility on the oldest supported machine.
- Address outstanding Blood lint warnings, including ignored errors and unnecessary copies. See the actual output of `blood lint` for the active compiler. The package script runs tests and leaves lint as a separate check.
- Exercise large repositories, concurrent processes editing the same auth or session file, reconnects and long-running tools. Atomic replacement protects a single write. It does not merge concurrent writers.
- Keep Chord on loopback and use one host per store. Roam is a document editor. A collaborative canvas and full Pi feature parity remain outside this preview.
- Review workspace trust and tool permissions before opening unfamiliar repositories. Use a disposable, isolated workspace for untrusted inputs. Authentication files contain plaintext secrets. Existing files acquire owner-only modes on the next successful rewrite.
- Verify release provenance and sign any public distribution separately. The generated checksum checks file integrity only.

Run `scripts/release.sh` with Python 3, Playwright, Chrome or Chromium, Blood and Clang installed. Set `ROAM_PYTHON` to a Python interpreter with Playwright when using a virtual environment. The loopback callback test needs port 1455 free.
