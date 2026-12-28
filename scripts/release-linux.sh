#!/bin/sh
# Build, test and package the Linux release in a container. Never uploads anything.
# Needs podman (ENGINE=docker also works) and about 12 GB of free memory.
# The result is in dist/release.
set -eu
cd "$(dirname "$0")/.."
engine=${ENGINE:-podman}
commit=$(git rev-parse HEAD)
"$engine" build -t bloodpie-release -f scripts/release.Containerfile scripts
"$engine" run --rm --security-opt label=disable -e BLOODPIE_COMMIT="$commit" \
    -v "$PWD:/src" -v bloodpie-release-store:/root/.blood -w /src \
    bloodpie-release sh scripts/build-release.sh
