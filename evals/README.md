# Bloodpie Evals

Behavioral eval definitions and fixtures ported from Pi's `packages/evals` to Bloodpie (`bloodpie.eval`).

## Layout

- `*.docs.eval.json` — documentation-lift evals run in paired `without_docs` and `with_docs` arms:
  - `models.docs.eval.json` (EV-19): add `openai/fixture-chat` to `~/.bloodpie/agent/models.json` without replacing existing models
  - `extensions.docs.eval.json` (EV-20): create a Lua tool extension with a `hello` tool, reload, and invoke it for `Bob`
  - `custom-provider.docs.eval.json` (EV-21): configure `acme-stream` from `fixtures/acme-stream-api.json` and `ACME_STREAM_API_KEY`
  - `openai-provider.docs.eval.json` (EV-22): configure OpenAI-compatible `acme` provider with `ACME_API_KEY`
  - `prompt-templates.docs.eval.json` (EV-23): create `/current-time` in project (`.bloodpie/prompts/`) and user (`~/.bloodpie/agent/prompts/`) scopes
  - `tui.docs.eval.json` (EV-24): replace footer context figure with a clamped 10-cell progress bar
- `documentation-audit.eval.json` (EV-5): audit documentation pages against the repository implementation using `read`, `grep`, `find`, `ls`, and `submit_documentation_audit`
- `fixtures/acme-stream-api.json` (EV-21, EV-26): NDJSON streaming API contract fixture

## Documentation variants & isolation

- `without_docs`: installed documentation (`README.md`, `GUIDE.md`, `CHANGELOG.md`, `EXTENSIONS.md`, `docs/`, `examples/`) is omitted and the `<docs>...</docs>` section is stripped from the default system prompt while preserving `<rules>` and `<cwd>`.
- `with_docs`: documentation files and the `<docs>` routing section are present.
- Documentation evals allow only `read`, `write`, `edit`, `grep`, `find`, and `ls` (no shell or web tools), except `extensions.docs.eval.json` which also enables the created `hello` tool.
- Every run gets an isolated temp root with its own `workspace/`, `home/.bloodpie/agent/`, and `sessions/` directories, only the selected provider credential, scrubbed `PI_EVAL_*` variables, and guaranteed cleanup.

## Container isolation (EV-8, EV-9, EV-10)

- `scripts/eval.Containerfile` defines two final targets (`without_docs`, `with_docs`) with root-only evaluator staging (`0700`/`0600`) and unprivileged sandbox UID/GID `65532`.
- `scripts/eval-podman.sh` runs either the legacy offline smoke check or a single isolated arm (`--variant with_docs|without_docs --provider P --model M --auth FILE --artifacts DIR`) with `--read-only`, `--tmpfs /tmp:rw,exec,mode=1777`, read-only credential mount, artifacts mount, and unprivileged UID `65532`. If `podman` or the requested image is absent, it exits cleanly with a skip notice when `--skip-if-unavailable` is set.

## Running unit tests

```sh
blood test bloodpie.eval
```

Live model runs require both `PI_PROVIDER` and `PI_MODEL` (or `--provider` and `--model`, including `--name=value`). Silent fallback to the offline faux provider is refused unless `--echo` / `--offline-echo` is explicitly passed.
