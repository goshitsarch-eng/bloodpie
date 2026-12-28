#!/bin/sh
# Linux/systemd only. Refuse to fall back to an unbounded compiler invocation.
set -eu
[ "$#" -gt 0 ] || { echo 'usage: scripts/blood-limited.sh build bloodpie.main -o ...' >&2; exit 2; }
[ -r /sys/fs/cgroup/cgroup.controllers ] && grep -qw memory /sys/fs/cgroup/cgroup.controllers || {
    echo 'Requires cgroup v2 memory accounting' >&2; exit 1;
}
# Keep at least 5 GiB available for other work when starting a build.
awk '/^MemAvailable:/ {ok = ($2 >= 10485760)} END {exit !ok}' /proc/meminfo || {
    echo 'Not starting Blood: less than 10 GiB available' >&2; exit 1;
}
export BLOOD_THREADS=1 BLOOD_JOBS=1 BLOOD_WORKERS=1 BLOOD_QUERY_CACHE_MB=64
ulimit -c 0
exec flock -n "${XDG_RUNTIME_DIR:?requires a systemd user session}/bloodpie-compiler.lock" \
    systemd-run --user --scope -p MemoryMax=5G -p MemorySwapMax=2G -p CPUQuota=180% \
    blood "$@"
