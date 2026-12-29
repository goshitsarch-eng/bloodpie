#!/bin/sh
# Install the packages in clean distribution images and run them offline.
# Usage: scripts/test-packages.sh [dist/release]
set -u
dir=$(cd "${1:-dist/release}" && pwd) || exit 1
engine=${ENGINE:-podman}
failed=0
# ARM64 packages run under emulation (needs qemu-user-static registered with binfmt).
platform=linux/amd64
if ls "$dir"/*_arm64.deb >/dev/null 2>&1; then platform=linux/arm64; fi

# Offline prompt, plus a model count that only the packaged catalog can produce.
smoke='
cd /tmp
export HOME=/tmp/home && mkdir -p $HOME
bloodpie --version
BLOODPIE_HTTP=0 bloodpie --offline -p "package smoke" | grep -q "package smoke"
models=$(ANTHROPIC_API_KEY=not-a-real-key bloodpie --offline --list-models | grep -c anthropic)
echo "anthropic models listed: $models"
test "$models" -gt 3
command -v bloodpie-tui bloodpie-chord >/dev/null
'
window='
export HOME=/tmp/home
BLOODPIE_HTTP=0 bloodpie-desktop --screenshot /tmp/window.png
test "$(stat -c %s /tmp/window.png)" -gt 5000
echo "desktop rendered a frame"
'

check() { # name image script
    echo "== $1"
    if "$engine" run --rm --platform "$platform" --security-opt label=disable -v "$dir:/pkg:ro" "$2" sh -ec "$3" >"/tmp/package-test-$$.log" 2>&1; then
        grep -E '^(bloodpie |anthropic models|desktop rendered)' "/tmp/package-test-$$.log"
        echo "PASS $1"
    else
        tail -25 "/tmp/package-test-$$.log"
        echo "FAIL $1"
        failed=1
    fi
    rm -f "/tmp/package-test-$$.log"
}

apt='export DEBIAN_FRONTEND=noninteractive; apt-get update -qq; apt-get install -y -qq'
for image in ubuntu:22.04 ubuntu:24.04 debian:12; do
    check "deb, $image" "docker.io/library/$image" "$apt /pkg/bloodpie_*.deb >/dev/null; $smoke"
done
for image in docker.io/library/fedora:latest docker.io/library/rockylinux:9; do
    check "rpm, ${image##*/}" "$image" "dnf install -y -q /pkg/bloodpie-[0-9]*.rpm >/dev/null; $smoke"
done
check "tar.gz, debian:12" docker.io/library/debian:12 \
    'mkdir /tmp/t; tar -xzf /pkg/bloodpie-[0-9]*.tar.gz -C /tmp/t; PATH="$(echo /tmp/t/*):$PATH"; '"$smoke"
if ls "$dir"/bloodpie-desktop_*.deb >/dev/null 2>&1; then
    check "desktop deb, ubuntu:22.04" docker.io/library/ubuntu:22.04 \
        "$apt /pkg/bloodpie_*.deb /pkg/bloodpie-desktop_*.deb mesa-vulkan-drivers >/dev/null; mkdir -p /tmp/home; $window"
    check "desktop rpm, fedora" docker.io/library/fedora:latest \
        "dnf install -y -q /pkg/*.rpm mesa-vulkan-drivers >/dev/null; mkdir -p /tmp/home; $window"
fi
exit $failed
