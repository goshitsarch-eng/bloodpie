#!/bin/sh
# Install the packages in clean distribution images and run them with the echo provider.
# Usage: scripts/test-packages.sh [dist/release]
set -u
dir=$(cd "${1:-dist/release}" && pwd) || exit 1
engine=${ENGINE:-podman}
failed=0
log="/tmp/package-test-$$.log"
trap 'rm -f "$log"' EXIT INT TERM
# ARM64 packages run under emulation (needs qemu-user-static registered with binfmt).
platform=linux/amd64
if ls "$dir"/*_arm64.deb >/dev/null 2>&1; then platform=linux/arm64; fi

if [ -f "$dir/SHA256SUMS" ]; then
    echo "== checksums"
    if (cd "$dir" && sha256sum -c SHA256SUMS) >"$log" 2>&1; then
        echo "PASS checksums"
    else
        tail -25 "$log"
        echo "FAIL checksums"
        failed=1
    fi
fi

# Echo-provider prompt, RPC symlink check, model catalog count, and shipped docs.
smoke='
cd /tmp
export HOME=/tmp/home && mkdir -p $HOME
bloodpie --version
PI_OFFLINE=1 BLOODPIE_HTTP=0 bloodpie --echo -p "package smoke" | grep -q "package smoke"
models=$(ANTHROPIC_API_KEY=not-a-real-key PI_OFFLINE=1 BLOODPIE_HTTP=0 bloodpie --echo --list-models | grep -c anthropic)
echo "anthropic models listed: $models"
test "$models" -gt 3
command -v bloodpie-tui bloodpie-chord bloodpie-rpc >/dev/null
rpc_target=$(readlink "$(command -v bloodpie-rpc)")
case "$rpc_target" in *bloodpie) ;; *) echo "unexpected bloodpie-rpc target: $rpc_target" >&2; exit 1 ;; esac
printf "{\"id\":\"1\",\"type\":\"get_state\"}\n" | PI_OFFLINE=1 BLOODPIE_HTTP=0 bloodpie-rpc --echo --no-session | grep -q "\"command\":\"get_state\""
echo "bloodpie-rpc ok"
for doc in README.md GUIDE.md CHANGELOG.md EXTENSIONS.md LICENSE NOTICE.md examples/extensions/hello.lua; do
    test -f "$DOCDIR/$doc" || { echo "missing doc: $DOCDIR/$doc" >&2; exit 1; }
done
echo "docs ok"
'
window='
export HOME=/tmp/home
PI_OFFLINE=1 BLOODPIE_HTTP=0 bloodpie-desktop --screenshot /tmp/window.png
test "$(stat -c %s /tmp/window.png)" -gt 5000
echo "desktop rendered a frame"
'

check() { # name image script
    echo "== $1"
    if "$engine" run --rm --platform "$platform" --security-opt label=disable -v "$dir:/pkg:ro" "$2" sh -ec "$3" >"$log" 2>&1; then
        grep -E '^(bloodpie |anthropic models|bloodpie-rpc ok|docs ok|desktop rendered)' "$log"
        echo "PASS $1"
    else
        tail -25 "$log"
        echo "FAIL $1"
        failed=1
    fi
    rm -f "$log"
}

apt='export DEBIAN_FRONTEND=noninteractive; apt-get update -qq; apt-get install -y -qq -o Dpkg::Options::="--path-include=/usr/share/doc/bloodpie/*"'
for image in ubuntu:22.04 ubuntu:24.04 debian:12; do
    check "deb, $image" "docker.io/library/$image" "$apt /pkg/bloodpie_*.deb >/dev/null; DOCDIR=/usr/share/doc/bloodpie; $smoke"
done
for image in docker.io/library/fedora:latest docker.io/library/rockylinux:9; do
    check "rpm, ${image##*/}" "$image" "dnf install -y -q --setopt=tsflags= /pkg/bloodpie-[0-9]*.rpm >/dev/null; DOCDIR=/usr/share/doc/bloodpie; $smoke"
done
check "tar.gz, debian:12" docker.io/library/debian:12 \
    'mkdir /tmp/t; tar -xzf /pkg/bloodpie-[0-9]*.tar.gz -C /tmp/t; DOCDIR="$(echo /tmp/t/*)"; PATH="$DOCDIR:$PATH"; '"$smoke"
if ls "$dir"/bloodpie-desktop_*.deb >/dev/null 2>&1; then
    check "desktop deb, ubuntu:22.04" docker.io/library/ubuntu:22.04 \
        "$apt /pkg/bloodpie_*.deb /pkg/bloodpie-desktop_*.deb mesa-vulkan-drivers >/dev/null; mkdir -p /tmp/home; $window"
fi
if ls "$dir"/bloodpie-desktop-[0-9]*.rpm >/dev/null 2>&1; then
    check "desktop rpm, fedora" docker.io/library/fedora:latest \
        "dnf install -y -q /pkg/*.rpm mesa-vulkan-drivers >/dev/null; mkdir -p /tmp/home; $window"
fi
if ls "$dir"/bloodpie-desktop-[0-9]*.tar.gz >/dev/null 2>&1; then
    check "desktop tar.gz, ubuntu:22.04" docker.io/library/ubuntu:22.04 \
        "$apt libwayland-client0 libxkbcommon0 libxcb1 libxcb-randr0 libharfbuzz0b libfontconfig1 libfreetype6 libvulkan1 mesa-vulkan-drivers >/dev/null; mkdir -p /tmp/d /tmp/home; tar -xzf /pkg/bloodpie-desktop-[0-9]*.tar.gz -C /tmp/d; D=\"\$(echo /tmp/d/*)\"; test -f \"\$D/NOTICE.md\" && test -f \"\$D/fonts/IBMPlexSans-Regular.ttf\" && test -f \"\$D/fonts/IBMPlexSans-Italic.ttf\"; PATH=\"\$D:\$PATH\"; $window"
fi
exit $failed
