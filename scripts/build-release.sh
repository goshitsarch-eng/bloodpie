#!/bin/sh
# Runs inside the release container (see release-linux.sh), from the repository root.
set -eu
out=dist/release-build
rm -rf "$out"
mkdir -p "$out"
export BLOOD_CC=clang-19
blood pkg fetch
blood check
blood test
blood build bloodpie.main -o "$out/bloodpie"
blood build bloodpie.tuiapp.main -o "$out/bloodpie-tui"
blood build bloodpie.chordapp.main -o "$out/bloodpie-chord"
BLOOD_CC=/usr/local/bin/release-cc python3 scripts/build-gui.py --test -o "$out/bloodpie-desktop"
cp /usr/local/lib/libwgpu_native.so "$out/"
python3 scripts/package.py "$out" -o dist/release --wgpu-version 29.0.1.1

# Command-line programs for ARM64, cross-compiled. The desktop app is not: it
# would need ARM64 builds of every windowing library.
if [ "$(uname -m)" = x86_64 ]; then
    cross=dist/release-build-arm64
    rm -rf "$cross"
    mkdir -p "$cross"
    blood build bloodpie.main --target linux-arm64 -o "$cross/bloodpie"
    blood build bloodpie.tuiapp.main --target linux-arm64 -o "$cross/bloodpie-tui"
    blood build bloodpie.chordapp.main --target linux-arm64 -o "$cross/bloodpie-chord"
    python3 scripts/package.py "$cross" -o dist/release-arm64
fi
