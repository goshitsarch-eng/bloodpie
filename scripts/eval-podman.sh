#!/bin/sh
# Containerized evals (Pi `packages/evals` runs in Docker; here: podman).
# Runs the prebuilt bloodpie binary inside a clean Fedora container with the
# repo mounted read-only and a scratch workspace, checking observable output.
set -eu
IMAGE="${BLOODPIE_EVAL_IMAGE:-docker.io/library/fedora:45}"
podman run --rm -v "$PWD:/repo:z,ro" -w /tmp "$IMAGE" sh -c '
  set -eu
  B=/repo/bloodpie
  echo "== print ==";    "$B" --no-session -p "in-container" | grep -q "faux(faux-1): in-container"
  echo "== bash ==";     "$B" --no-session -p "tool:bash echo contained-7" | grep -q "contained-7"
  echo "== write+read =="
  "$B" --no-session -p "tool:call write {\"path\":\"/tmp/e.txt\",\"content\":\"podman-wrote\"}" >/dev/null
  "$B" --no-session -p "tool:read /tmp/e.txt" | grep -q "podman-wrote"
  echo "== codemode =="; "$B" --no-session --tools +codemode -p "tool:call codemode {\"code\":\"text(6*7)\"}" | grep -q "42"
  echo "CONTAINER EVALS PASS"
'
