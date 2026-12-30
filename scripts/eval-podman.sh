#!/bin/sh
# Containerized evals for Bloodpie (EV-8, EV-9, EV-10).
# Mirrors Pi `packages/evals/src/docker.ts` + `docker/entrypoint.ts`:
# - Smoke mode (default): runs offline faux checks inside a fresh read-only
#   podman container with tmpfs `/tmp` and unprivileged UID/GID 65532.
# - Isolated docs-lift arm mode:
#     scripts/eval-podman.sh --variant with_docs|without_docs \
#       --provider P --model M --auth /path/to/auth.json \
#       --artifacts /path/to/artifacts [--runs-per-variant N] \
#       [--image IMAGE] [--skip-if-unavailable] [-- PROMPT...]
#
# Hardening applied to every container run:
#   - `--rm --read-only` (immutable root filesystem)
#   - `--tmpfs /tmp:rw,exec,mode=1777`
#   - `--user 65532:65532` (unprivileged sandbox UID/GID)
#   - Read-only credential mount at `/run/bloodpie-eval-secrets/auth.json:ro`
#   - Artifacts bind-mounted at `/artifacts` (when provided)
#   - Evaluator sources stay root-only (`0700`/`0600`) inside the image built
#     from `scripts/eval.Containerfile`
set -eu

VARIANT=""
PROVIDER="${PI_PROVIDER:-}"
MODEL="${PI_MODEL:-}"
AUTH_FILE=""
ARTIFACTS_DIR=""
RUNS_PER_VARIANT="${PI_EVAL_RUNS_PER_VARIANT:-1}"
IMAGE="${BLOODPIE_EVAL_IMAGE:-docker.io/library/fedora:45}"
SANDBOX_UID="${PI_EVAL_SANDBOX_UID:-65532}"
SANDBOX_GID="${PI_EVAL_SANDBOX_GID:-65532}"
SKIP_IF_UNAVAILABLE=0
ARM_MODE=0

while [ $# -gt 0 ]; do
  case "$1" in
    --variant) VARIANT="$2"; ARM_MODE=1; shift 2 ;;
    --variant=*) VARIANT="${1#*=}"; ARM_MODE=1; shift ;;
    --provider) PROVIDER="$2"; ARM_MODE=1; shift 2 ;;
    --provider=*) PROVIDER="${1#*=}"; ARM_MODE=1; shift ;;
    --model) MODEL="$2"; ARM_MODE=1; shift 2 ;;
    --model=*) MODEL="${1#*=}"; ARM_MODE=1; shift ;;
    --auth) AUTH_FILE="$2"; ARM_MODE=1; shift 2 ;;
    --auth=*) AUTH_FILE="${1#*=}"; ARM_MODE=1; shift ;;
    --artifacts) ARTIFACTS_DIR="$2"; ARM_MODE=1; shift 2 ;;
    --artifacts=*) ARTIFACTS_DIR="${1#*=}"; ARM_MODE=1; shift ;;
    --runs-per-variant) RUNS_PER_VARIANT="$2"; shift 2 ;;
    --runs-per-variant=*) RUNS_PER_VARIANT="${1#*=}"; shift ;;
    --image) IMAGE="$2"; shift 2 ;;
    --image=*) IMAGE="${1#*=}"; shift ;;
    --skip-if-unavailable) SKIP_IF_UNAVAILABLE=1; shift ;;
    --) shift; break ;;
    *) echo "eval-podman.sh: unsupported argument: $1" >&2; exit 2 ;;
  esac
done

if ! command -v podman >/dev/null 2>&1; then
  if [ "$SKIP_IF_UNAVAILABLE" -eq 1 ]; then
    echo "SKIP: podman not installed"
    exit 0
  fi
  echo "eval-podman.sh: podman is required" >&2
  exit 1
fi

if ! podman image exists "$IMAGE" >/dev/null 2>&1; then
  if [ "$SKIP_IF_UNAVAILABLE" -eq 1 ]; then
    echo "SKIP: podman image not available: $IMAGE"
    exit 0
  fi
  echo "eval-podman.sh: image not found locally: $IMAGE" >&2
  exit 1
fi

if [ "$ARM_MODE" -eq 1 ]; then
  if [ "$VARIANT" != "without_docs" ] && [ "$VARIANT" != "with_docs" ]; then
    echo "eval-podman.sh: --variant must be without_docs or with_docs" >&2
    exit 2
  fi
  if [ -z "$PROVIDER" ] || [ -z "$MODEL" ]; then
    echo "eval-podman.sh: both --provider and --model (or PI_PROVIDER and PI_MODEL) are required" >&2
    exit 2
  fi
  if [ -z "$AUTH_FILE" ] || [ ! -f "$AUTH_FILE" ]; then
    echo "eval-podman.sh: --auth must point to an existing auth.json file" >&2
    exit 2
  fi
  if [ -z "$ARTIFACTS_DIR" ]; then
    echo "eval-podman.sh: --artifacts directory is required" >&2
    exit 2
  fi
  mkdir -p "$ARTIFACTS_DIR"
  chmod 0700 "$ARTIFACTS_DIR"

  exec podman run --rm --read-only \
    --tmpfs /tmp:rw,exec,mode=1777 \
    --user "${SANDBOX_UID}:${SANDBOX_GID}" \
    -v "$ARTIFACTS_DIR:/artifacts:z" \
    -v "$AUTH_FILE:/run/bloodpie-eval-secrets/auth.json:ro,z" \
    -v "$PWD:/repo:z,ro" \
    -w /tmp \
    --env "PI_EVAL_CONTAINER=1" \
    --env "PI_EVAL_VARIANT=$VARIANT" \
    --env "PI_EVAL_ARTIFACT_DIR=/artifacts" \
    --env "PI_EVAL_RUNS_PER_VARIANT=$RUNS_PER_VARIANT" \
    --env "PI_EVAL_SANDBOX_UID=$SANDBOX_UID" \
    --env "PI_EVAL_SANDBOX_GID=$SANDBOX_GID" \
    --env "PI_PROVIDER=$PROVIDER" \
    --env "PI_MODEL=$MODEL" \
    --env "HOME=/tmp/bloodpie-eval-home" \
    --env "PI_CODING_AGENT_DIR=/tmp/bloodpie-eval-home/.bloodpie/agent" \
    "$IMAGE" sh -c '
      set -eu
      mkdir -p "$PI_CODING_AGENT_DIR"
      if [ -f /run/bloodpie-eval-secrets/auth.json ]; then
        cp /run/bloodpie-eval-secrets/auth.json "$PI_CODING_AGENT_DIR/auth.json"
        chmod 0600 "$PI_CODING_AGENT_DIR/auth.json"
      fi
      B=/opt/bloodpie-eval/bin/bloodpie
      if [ ! -x "$B" ]; then B=/repo/bloodpie; fi
      exec "$B" --no-session --provider "$PI_PROVIDER" --model "$PI_MODEL" "$@"
    ' -- "$@"
fi

# Default offline smoke check in a fresh read-only container with tmpfs /tmp
# and unprivileged sandbox UID/GID.
podman run --rm --read-only \
  --tmpfs /tmp:rw,exec,mode=1777 \
  --user "${SANDBOX_UID}:${SANDBOX_GID}" \
  -v "$PWD:/repo:z,ro" \
  -w /tmp \
  --env "HOME=/tmp/bloodpie-eval-home" \
  --env "BLOODPIE_HTTP=0" \
  "$IMAGE" sh -c '
    set -eu
    mkdir -p "$HOME"
    B=/repo/bloodpie
    echo "== print ==";    "$B" --no-session --echo -p "in-container" | grep -q "faux(faux-1): in-container"
    echo "== bash ==";     "$B" --no-session --echo -p "tool:bash echo contained-7" | grep -q "contained-7"
    echo "== write+read =="
    "$B" --no-session --echo -p "tool:call write {\"path\":\"/tmp/e.txt\",\"content\":\"podman-wrote\"}" >/dev/null
    "$B" --no-session --echo -p "tool:read /tmp/e.txt" | grep -q "podman-wrote"
    echo "== codemode =="; "$B" --no-session --echo --tools +codemode -p "tool:call codemode {\"code\":\"text(6*7)\"}" | grep -q "42"
    echo "CONTAINER EVALS PASS"
  '
