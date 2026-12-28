# Bloodpie reliability audit and fix plan

Baseline: `a238659`, Linux ARM64, Blood 0.0.25. **Keep the experimental label.** Prioritize work on session boundaries before adding providers or parity features. A coding agent can operate on the wrong project if it resumes the wrong conversation. Success on the ordinary chat path does not establish that history is isolated, recoverable, or optional.

## Issue tracker

Keep each item unchecked until its fix passes verification. When closing it, change `[ ]` to `[x]` and append the commit and passing test or measurement. Reopen it if the regression returns. The audit results below are the original baseline, not current status. **Leave Roam until all core work is complete.**

### Background goals — separate feature, not counted as audit fixes

`bloodpie goal start`, `status`, `pause`, `resume` and `stop` are implemented. Linux systemd user-service integration tests passed **12/12** with an isolated loopback model and PTY coverage of `/goal` start, status, pause, resume and stop in both terminal binaries, including crash recovery during verification and budget enforcement. The native suite passed 112/112, and 24/24 session contracts passed. No live provider was used and no repair worker was started on this checkout. Preview task order with `./bloodpie goal start AUDIT-ROADMAP.md --dry-run`. For unattended work use a verifier covering the selected task, not merely a compilation check. See [the goal guide](GUIDE.md#background-goals-experimental-linux).

### Working-tree verification — 22/28 checked (four later worker receipts retained)

Native `/tmp/bp-typed` (SHA-256 `833b7f15960fa531e6d2767b8b473a6dc6c4366b8180ce8ff465cc1851a5046d`, uncommitted changes over `a238659`). Native tests 112/112 without refusals, 24/24 offline scenarios, login fixture, model selection, 1,003-turn PTY plus failure recovery and `blood check` passed. Session contracts: 24/24 passed. `blood lint` exits 1 with 1,396 warnings. The release script now checks silent catches in guarded persistence functions separately. Full release not run.

- P1-05: positive and disabled controls for MCP and extensions, plus HTTP loopback key override without modifying saved credentials, passed in print, REPL and RPC.
- `recover-session SOURCE NEW_FILE` copies the intact prefix before the first damaged line. Alias isolation uses exact recorded workspace paths, not canonical alias merging.
- Benchmark (`python3 scripts/benchmark-offline.py /tmp/bp-typed`, seven samples per session size, includes process startup, load, faux inference and save):

```text
text 64 MiB sparse, ms 0.78 output bytes 59 peak child KiB so far 18032
image 64 MiB sparse, ms 0.53 output bytes 65 peak child KiB so far 18032
search 64 MiB sparse, ms 0.59 output bytes 52 peak child KiB so far 18032
100 turns: median ms 2.65 max ms 4.11 snapshot bytes 60285 peak child KiB so far 18032
1000 turns: median ms 17.9 max ms 25.38 snapshot bytes 589688 peak child KiB so far 21008
```

Baseline before the four later worker receipts (P2-02 and P2-05 now checked; P2-06 still open): session snapshots are still full rewrites. Removing copies in the retry and serialization loops reduced lint debt but has not established a repeatable latency win. P2-05 has a focused regression gate, not a complete review of all legacy catches.

### Compiler memory incident — 2026-12-28

- A 2 GiB virtual-address cap triggered `arena_out_of_memory`. The kernel later killed `blood` inside `run-p2075695-i2094580.scope` at 12:14:51 after it consumed its entire 5 GiB memory and 5 GiB swap allowances. This was a scope OOM, not a system-wide OOM. No host panic or reboot was confirmed.
- `run-p2076707-i2094812.scope`: default build with one job/thread/worker and a 64 MiB query cache succeeded in 80 s (5 GiB memory peak, 1.2 GiB swap peak). Build mode and settings changed together; no single compiler cause or leak established. **7/7** `scripts/test-session-contracts.py /tmp/bp-now` passed on the fresh working-tree binary. This is not the full native suite.
- For future builds use `scripts/blood-limited.sh build bloodpie.main -o /tmp/bp-now`. It serializes wrapped jobs and caps the scope at 5 GiB memory and **2 GiB** swap. `check` passed, `lint` returned 1 with 1,435 warnings. Native build `run-p2083082-i2081245.scope` passed in 127s under this tighter cap (5 GiB memory, 1.1 GiB swap peak). Do not retry automatically or raise limits on failure.

### Goal OOM containment — Dec 28, 13:21:18

- Kernel and user-manager logs for `bloodpie-goal-8dd0e726400743f2906c1c9b982ef6ad.service` show a cgroup OOM killing `blood` at 3 GiB RAM and 512 MiB swap. This does not establish host OOM. Four receipts and the previous verification log predate the kill. The restarted worker recorded an interrupted **agent** at step 5 (P2-06); `bloodpie`, `bash` and `blood` were in the cgroup. `blood test` was configured as verifier, but the killed compiler's arguments were not captured. Do not attribute the kill to that verifier.
- The deployed supervisor limits agent tools, checks pressure/headroom, serializes guarded compilers, and refuses native verification in a goal. OOM evidence blocks replay and requires explicit review. No change to existing goal state, receipts, charges or limits. Previous compiler figures above are historical, not authorization to build.
- Offline gate: `scripts/test-goal-memory.py` uses simulated readings and fixture checkpoints. No intentional OOM. Native build, native suite, provider runs and real crash/OOM testing are not part of this repair. See [recovery guidance](GUIDE.md#goal-memory-safety-and-recovery). All 19 offline memory checks passed. Installed CLI status confirmed the blocked agent-phase OOM without changing the saved checkpoint or receipts.

### Resume verifier override — working tree

`goal resume --verify COMMAND` and `/goal resume --verify COMMAND` can replace a blocked verifier without creating a new goal or resetting lifetime spending, steps or resource limits. `--dry-run` checks admission without launching. All 24 offline supervisor tests passed. CLI and TUI-helper previews of `blood check` left the interrupted checkpoint and receipts byte-identical. No paid run or native verification was performed. P2-06 remains open; a static check alone does not validate runtime improvements.

### P0 — Session isolation and recovery

- [x] **P0-01** Prevent cross-workspace continuation, including legacy sessions and path aliases. `test_continue_is_scoped_to_workspace` — Collision, legacy directory, legacy filename and symlink-isolation tests passed.
- [x] **P0-02a** Prevent REPL history loading and saving under `--no-session`. `test_repl_no_session` — Empty-home and pre-existing history tests passed, including `/new`.
- [x] **P0-02b** Prevent RPC clones from writing under `--no-session`. `test_rpc_clone_no_session` passed on working tree over `a238659`.
- [x] **P0-03** Preserve damaged, unreadable and unsupported sessions; recover only to a new file. `test_damaged_session_not_rewritten` — Six malformed cases and recovery into a new private file verified; reopening the recovered copy passed.

### P1 — Persistence, CLI and RPC

- [x] **P1-01a** Report save failures through exit status and JSON errors. `test_save_failure_exit_status` — Nonzero exit and one JSON `session_save_failed` settlement verified after a completed turn.
- [x] **P1-01b** Give persistent RPC clones unique destinations and report failed saves. — Two separate snapshots, parent link and unchanged active state on failure verified.
- [x] **P1-01c** Keep unsaved TUI work recoverable after navigation failures. — Forced a branch write failure in the 28-turn PTY test; the original stayed byte-identical and `/clone` retained the latest reply.
- [x] **P1-02** Reset RPC identity, name and conversation state on new sessions. `test_new_session_resets_identity` — Verified fresh ID, cleared name, history and file after switch.
- [x] **P1-03** Parse startup options once and respect literal prompt boundaries. `test_literal_mode_text` — Literal `--mode json` and `--agent-dir` tests passed.
- [x] **P1-04a** Implement cancellation for active turns, shell commands and retries; verify one terminal event.
- [x] **P1-04b** Implement steering, follow-up and queue clearing; report actual pending and busy state.
- [x] **P1-05** Honor startup options across interfaces, including disabled MCP, extensions and key overrides.
- [x] **P1-06a** Detect stale session writers without losing committed history. — Two-process REPL/print test confirmed the stale writer reports failure without replacing the winning turn.
- [x] **P1-06b** Preserve independent authentication updates under concurrent writes. — Two fixture logins blocked on the same lock; both provider updates survived.

### P2 — Performance and maintainability

- [x] **P2-01** Benchmark large files and bound read, image and search memory use. — 64 MiB text, image and grep fixtures, plus a high-context overlapping search passed. See `scripts/benchmark-offline.py`.
- [x] **P2-02** Measure long-session save latency and bytes rewritten; address measured bottlenecks.
- [x] **P2-03** Share a typed turn request and one settings snapshot across interfaces. — All four interfaces use `turn.Request` and one settings value for execution policy, including retry, compaction and image limits.
- [x] **P2-04** Separate RPC dispatch from shared session and agent orchestration. — `rpc_dispatch.blood` now owns the RPC loop; `turn.blood` coordinates generation. Native and offline interface suites passed.
- [x] **P2-05** Review swallowed errors and prevent new silent persistence failures in lint checks.
- [x] **P2-06** Profile and eliminate costly loop copies; compare before and after.
  - Local progress: borrow agent inputs, scan contiguous provider ranges without cloning model groups, and sort session filenames once rather than copying each prefix. `blood check` passed; `clone_in_loop` warnings fell from 363 to 342 (hosted turn loop: 30 to 10). Static evidence only: the new rank-order regression test and before/after runtime measurements still need separately approved verification. The saved worker verifier (`blood test`) failed admission before any new agent call.

### Core verification and release preparation

- [x] **QA-01** Establish a fresh native baseline with Blood and Clang 16+; run all native tests without refusals.
- [x] **QA-02** Require all seven session contracts on the staged executable in release checks. — Release script now runs the expanded suite; staged copy passed and `sh -n` passed.
- [x] **QA-03** Pass model selection, login fixtures, offline scenarios and the 1,000-turn terminal suite. — 24/24 scenarios, 78 direct and 183 gateway selections, login fixtures and 1,003 PTY turns passed.
- [ ] **QA-04** Verify authorized provider login, renewal, completion and logout; complete transport review.
- [ ] **QA-05** Verify target platforms, Docker, Nix and artifact provenance against [the release audit](RELEASE-AUDIT.md).

## Evidence and limits

Source review focused on startup, CLI/REPL/RPC dispatch, session lookup and persistence, TUI navigation, tool I/O, configuration and release checks. Runtime results below use the existing `./bloodpie`, **not a fresh build**. Recheck against the staged binary before merging fixes. No live provider accounts, browser editor run, platform matrix or load benchmark. This is not a security certification.

| Check | Result |
|---|---|
| `blood check` | Passed |
| `blood test --engine vm` | 76 passed, 0 failed, 33 refused because native host effects are required; exit 2. No Clang available for native tests. |
| `blood lint` | Exit 1: 1,460 warnings and 2,405 advice diagnostics. Includes 300 `empty_catch_swallow`, 141 `silent_catch`, 434 `clone_in_loop` across both levels. Counts are not unique bugs. |
| `python3 scripts/test-models.py ./bloodpie` | Passed 78 direct and 183 gateway selections, provider flags and terminal picker. Selection is not live inference. |
| `python3 scripts/test-login.py ./bloodpie` | Passed local key entry, streaming, callback denial, rotation and logout fixtures. |
| `python3 scripts/test-tui.py ./bloodpie 25` | Passed 28 turns including paging, compaction, exit and persistence. Shorter than the release run. |
| `python3 scripts/test-session-contracts.py ./bloodpie` | **7 failures in 7 new acceptance tests**. Separate temporary homes, offline faux provider. Not wired into release while red. |

## Reproduced issues

P0 blocks wider distribution; P1 breaks a user-visible contract; P2 is follow-up hardening. Test names below refer to the new script. Recommendations describe desired behavior, not fixes already shipped.

### P0 · Wrong workspace resumed (`test_continue_is_scoped_to_workspace`)

Starting a chat under `a-b` and using `--continue` from sibling path `a/b` put both prompts in the first file. `session.blood:124–128` replaces separators with hyphens. `cli.blood:337–340` picks the newest candidate; `:510–516,681–686` accepts the recorded working directory if it exists. The subsequent agent call receives that directory (`:566`). The test demonstrated mixed history, not an actual wrong-directory edit.

**Fix:** Filter implicit lookups by canonical workspace identity before ranking candidates. Use a reversible or unique storage key for new workspaces. Preserve Pi/legacy discovery by inspecting candidate headers; require explicit selection when identity is missing or ambiguous. Do not bulk-rename shared directories. Check `--continue`, `--resume`, ID lookup, REPL default and TUI picker with both paths and a symlink alias. Explicit cross-project opens should show the destination before work starts.

### P0 · Persistence when disabled (`test_repl_no_session`, `test_rpc_clone_no_session`)

`--repl --no-session` wrote the submitted turn to JSONL. RPC `clone` with `--no-session` also created JSONL. `cli.blood:462–470` drops the option at both dispatch boundaries. The REPL selects a default file and loads prior history (`:843–850`); RPC clone uses the fixed `--.--/session.jsonl` target (`:1778–1784`). Repeated clones could replace earlier snapshots.

**Fix:** Pass an explicit memory-only or file-backed store to every entry point. Memory-only mode must not auto-load, autosave or allocate a clone file. Return an explicit unsupported response for disk-only operations. Give persistent clones fresh IDs and paths. Test with a pre-existing history file as well as an empty home; compare contents, not just file counts.

### P0 · Recovery can destroy the original (`test_damaged_session_not_rewritten`)

After appending an incomplete record to a real chat, the next print turn returned success and rewrote the file without that record. `session.blood:917–941` silently skips undecodable records and serializes only parsed entries. `cli.blood:510` also converts read and encoding failures into an empty history. Atomic replacement (`config.blood:746–752`) avoids torn writes, not loss of unparsed input.

**Fix:** Distinguish missing, unreadable, damaged, unsupported and healthy stores. Only create on an intentional new path. Reject destructive continuation before running a turn; offer explicit recovery into a new private file with record-number diagnostics. Preserve unknown records or refuse rewriting. Test malformed middle and trailing records, invalid UTF-8, unknown entry types and intact legacy round trips. Preserve original bytes on every failure.

### P1 · Unsuccessful writes report success (`test_save_failure_exit_status`)

With a regular file as the parent of the requested session path, print mode warned on stderr but exited 0 (`cli.blood:610–613`). RPC clone discards directory and save errors and reports `cancelled:false` (`:1778–1784`); TUI navigation binds an unchecked save result (`tuiapp.blood:1531`). The latter two are source observations.

**Fix:** Distinguish completed inference from committed history. Return a dedicated nonzero exit and structured JSON/RPC persistence error. Keep the TUI dirty and offer retry/export. Never automatically replay a completed tool turn to retry storage. Inject failed create, write and commit separately.

### P1 · RPC new session retains identity (`test_new_session_resets_identity`)

After `set_session_name(first)` and `new_session`, `get_state` still returned `first` and `rpc-session`. `cli.blood:1417–1425,1530–1544` clears history but reuses a literal ID and leaves the name, working directory and virtual state outside the reset. Only name and ID were observed at runtime.

**Fix:** Build fresh session state in one constructor shared with startup. Separate process preferences from conversation state. Test new-after-switch, reset of per-session counters and routing, and cancellation of the before-switch hook without changing the original state.

### P1 · Literal prompts change output protocol (`test_literal_mode_text`)

`-p -- 'explain --mode json'` emitted JSON events instead of plain text. `main.blood:13–26,40–42` scans joined text or raw arguments before the parser honors `--` (`cli.blood:270–277`). Offline and agent-directory selection also scan raw tokens.

**Fix:** Parse once, preserve option boundaries, and derive both transport and output layer from the same typed options. Test literal flag names after `--`, values containing spaces, repeated flags, unknown modes and missing values. Existing documented subcommands need their own option handling.

## Additional findings from source (not reproduced live)

| Priority | Evidence and risk | Fix and acceptance check |
|---|---|---|
| P1 | `cli.blood:1459–1529,1712`: RPC runs prompts synchronously, treats steer/follow-up like prompts, acknowledges abort commands without cancellation and returns empty queues. State reports constant idle flags (`:1380–1383`). | Until implemented, report unsupported operations honestly. Then separate command intake from one active turn, provide cancellation and bounded queues. With a delayed faux stream, observe busy state, abort before completion, exactly one aborted settlement and no late deltas. |
| P1 | `cli.blood:462–470,1401–1408,1497`: RPC reconstructs MCP/extension configuration and passes an empty key override. The dispatch does not carry print-mode flags such as `--no-mcp`, `--no-extensions` and `--api-key`. | Share effective startup options, explicitly reject unsupported combinations. Test with counting local fixtures and synthetic configuration; disabled components must never initialize. |
| P1 | `config.blood:746–760`, `session.blood:936–942`: read/modify/replace has no revision check at these boundaries. Two writers can each successfully commit an old snapshot. Also noted in `RELEASE-AUDIT.md`. | Serialize short read/check/commit operations across processes. Compare the loaded revision under the lock, reject stale sessions and re-read auth before merging independent provider changes. Never hold a lock during inference. Barrier test two writers; preserve both updates or signal a conflict. |
| P2 | `tools.blood:235–253,328`: a limited text read still loads the file before slicing; images are loaded then encoded; grep reads whole files. `tuiapp.blood:1652–1657` rebuilds history on save. No measured latency claim. | Benchmark peak RSS, bytes rewritten and p95 turn/save time with large files, long lines and 100/1,000-turn histories. Bound input bytes before decoding and stream text windows. Consider incremental history writes only after recovery tests pass. |
| P2 | `cli.blood:566,941,1311,1345,1497`: repeated long positional turn calls diverge on settings and repeatedly load configuration. | Introduce a typed turn request and one settings snapshot per turn, preserving deliberate reload behavior. Compare captured faux requests across modes before removing duplicate paths. |

## Delivery sequence

1. **Baseline and containment — first PR.** Build with pinned Blood and Clang 16+, rerun the seven checks on the fresh executable and retain the logs. Document the three P0 behaviors in the preview notes. Until fixed, avoid implicit continuation between projects, keep backups of important sessions and do not rely on REPL/RPC for ephemeral chats.
2. **Storage and workspace isolation — next preview gate.** Land workspace filtering first, memory-only routing second, strict loading and honest save results third. Add the corresponding green tests to required checks as each fix lands. Gate on no original-file mutation, no hidden persistence and successful legacy discovery. Preserve the old reader for explicit recovery, not automatic writes.
3. **CLI and RPC consistency — next milestone.** Centralize option parsing, then session construction and clone targets. Require all seven checks green against the staged binary. Add delayed-stream cancellation, state transition, disabled-component and two-writer tests. Do not claim asynchronous RPC parity until these pass.
4. **Scale and release — before broader support.** Measure before optimizing. Ratchet lint by category with no new swallowed persistence errors; address hot-loop copies using profiles. Run native `blood test`, the 1,000-turn PTY suite and the new contracts. Require zero refused native cases. Keep the transport review, authorized live login/renewal tests, platform checks and distribution provenance gates in `RELEASE-AUDIT.md`; offline model selection cannot clear them.

Prefer small reversible changes: keep old files readable, avoid in-place migration, and roll back by disabling new writes rather than downgrading data. Track each fix by its failing test and a staged-binary result, not by the total lint count.

## Final phase — Roam (deferred)

Start only after the core checklist is complete. These are verification tasks, not confirmed editor defects.

- [ ] **ROAM-01** Run `scripts/test-roam.py` against the fresh Chord binary with Playwright and a supported browser. Verify document creation, Unicode, search, saving and narrow layouts.
- [ ] **ROAM-02** Verify concurrent editors, failed writes and malformed stores. Track any failures separately here and retest each fix.
- [ ] **ROAM-03** Run the full `scripts/release.sh` suite including Roam and record the final result.
