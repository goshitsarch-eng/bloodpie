#!/bin/sh
# Runs inside the release container (see release-linux.sh), from the repository root.
set -eu
out=dist/release-build
rm -rf "$out"
mkdir -p "$out"
export BLOOD_CC=clang-19
blood pkg fetch
blood check
python3 scripts/check-persistence-lint.py
python3 scripts/test-package.py
blood test
blood build bloodpie.main -o "$out/bloodpie"
blood build bloodpie.tuiapp.main -o "$out/bloodpie-tui"
blood build bloodpie.chordapp.main -o "$out/bloodpie-chord"
BLOOD_CC=/usr/local/bin/release-cc python3 scripts/build-gui.py --test -o "$out/bloodpie-desktop"
cp /usr/local/lib/libwgpu_native.so "$out/"
# The desktop app's own fonts, with their licence, so it looks the same where
# they are not installed.
mkdir -p "$out/fonts"
for font in IBMPlexSans-Regular IBMPlexSans-SemiBold IBMPlexSans-Italic IBMPlexMono-Regular; do
    cp "/usr/share/fonts/truetype/ibm-plex/$font.ttf" "$out/fonts/"
done
cp /usr/share/doc/fonts-ibm-plex/copyright "$out/fonts/LICENSE-IBM-Plex"
python3 scripts/package.py "$out" -o dist/release --wgpu-version 29.0.1.1

# The same for ARM64, cross-compiled. The tests above ran natively.
if [ "$(uname -m)" = x86_64 ]; then
    cross=dist/release-build-arm64
    rm -rf "$cross"
    mkdir -p "$cross"
    blood build bloodpie.main --target linux-arm64 -o "$cross/bloodpie"
    blood build bloodpie.tuiapp.main --target linux-arm64 -o "$cross/bloodpie-tui"
    blood build bloodpie.chordapp.main --target linux-arm64 -o "$cross/bloodpie-chord"
    BLOOD_CC=/usr/local/bin/release-cc-arm64 python3 scripts/build-gui.py --target linux-arm64 -o "$cross/bloodpie-desktop"
    cp /opt/wgpu-arm64/lib/libwgpu_native.so "$cross/"
    cp -r "$out/fonts" "$cross/"
    python3 scripts/package.py "$cross" -o dist/release-arm64 --wgpu-version 29.0.1.1
fi
