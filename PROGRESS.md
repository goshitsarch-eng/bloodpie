# Bloodpie engineering progress

Branch: `claude/mission` (separate from `main`, which another agent is also editing). Last updated 2026-12-28.

## How to work on this

- **Never compile Blood on the owner's laptop.** A `bloodpie` build needed 20.5 GiB and was crashing it. Build on AWS.
- Build machine: `bloodpie-dev`, r8i.xlarge (4 vCPU, 32 GiB), `us-west-2`, Ubuntu 26.04, Blood 0.0.25. Scripts live in `~/bloodpie-aws/` on the owner's machine: `box.sh start|run|sync|stop`, `provision.sh`, `gui-setup.sh`, `e2e.sh`, `cross-arm.sh`.
- AWS only (no GitHub Actions runners). Ask before adding billable machines.

## Done

- AWS build machine with idle shutdown (30 min), 12 h per-boot limit and a CloudWatch stop alarm.
- Baseline at `9a9ba71` (table below).
- One compiled copy of the agent per entry point instead of one per provider setup.
- Linux ARM64 cross-compile from x86-64 with `--target linux-arm64`; `--version` ran under QEMU. Not yet run on ARM hardware.
- Desktop toolchain on the build machine: Clang 21, wgpu-native 29.0.1.1, software Vulkan, IBM Plex.

## Measurements (cold build, 4 vCPU)

| Target | Peak memory, before → after | Time, before → after | Size, before → after |
|---|---|---|---|
| `bloodpie` | 20.49 → 10.34 GiB | 162 → 102 s | 13.14 → 10.27 MB |
| `bloodpie-tui` | 2.45 → 2.09 GiB | 42 → 41 s | 9.17 → 8.68 MB |
| `bloodpie-chord` | 0.74 GiB | 14 s | 2.60 MB |

Type check 14 s / 1.6 GiB. Tests 114/114 before and after. End-to-end (before and after): session contracts, 24 offline scenarios, model picker, login, 1,003-turn terminal session: all pass.

## Next

1. Find what else makes `bloodpie` need 10 GiB.
2. Runtime baseline: idle memory, CPU, startup, latency.
3. Desktop app (`ui` library): it does not exist yet. New build.
4. Release builds against an older glibc (current output needs glibc 2.42).
5. TUI, CLI and RPC improvements; packaging; docs.

## Platform status

| Platform | Compiles | Tests | Runs natively | Packaged | Signed |
|---|---|---|---|---|---|
| Linux x86-64 | yes | yes | yes (Ubuntu 26.04) | no | no |
| Linux ARM64 | yes (cross) | no | QEMU `--version` only | no | no |
| macOS arm64 / Intel | not tried (needs a rented Mac) | | | | |
| Windows x64 / ARM64 | not tried (experimental in Blood) | | | | |

## Known limits from Blood 0.0.25 `ui` on Linux

No screen reader support, no input method under Wayland, no horizontal scrolling, no file dialogs (`ui.desktop` returns `Unsupported`), triangle edges not antialiased.

## Needs the owner

- Apple Developer ID (notarization) and a Windows code-signing certificate, if signed releases are wanted.
- Approval before renting a Mac (24 h minimum, about $16) or an ARM test machine (t4g.small, about $0.017/h).
- Whether verified work may be merged into `main`.
