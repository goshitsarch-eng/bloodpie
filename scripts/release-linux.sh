#!/bin/sh
# Build, test and package the Linux release in a container. Never uploads anything.
# Needs podman (ENGINE=docker also works) and about 12 GB of free memory.
# The result is in dist/release.
set -eu
cd "$(dirname "$0")/.."
engine=${ENGINE:-podman}
commit=$(git rev-parse HEAD)
# Name the platform: the engine otherwise builds on whichever ubuntu:22.04 it
# pulled last, and testing the ARM64 packages pulls the ARM64 one.
case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    aarch64 | arm64) arch=arm64 ;;
    *) echo "unsupported architecture" >&2; exit 1 ;;
esac
"$engine" build --platform "linux/$arch" --pull=newer -t "bloodpie-release:$arch" -f scripts/release.Containerfile scripts
built=$("$engine" run --rm --platform "linux/$arch" "bloodpie-release:$arch" uname -m)
if [ "$built" != "$(uname -m)" ]; then
    echo "the build image is $built, not $(uname -m); it would run emulated and mislabel the packages" >&2
    exit 1
fi
"$engine" run --rm --platform "linux/$arch" --security-opt label=disable -e BLOODPIE_COMMIT="$commit" \
    -v "$PWD:/src" -v "bloodpie-release-store-$arch:/root/.blood" -w /src \
    "bloodpie-release:$arch" sh scripts/build-release.sh
