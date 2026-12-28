#!/bin/sh
# Share admission checks and the per-user lock with the goal supervisor.
set -eu
[ "$#" -gt 0 ] || { echo 'usage: scripts/blood-limited.sh check' >&2; exit 2; }
ulimit -c 0
exec python3 -I "$(dirname "$0")/../bloodpie_memory.py" blood "$@"
