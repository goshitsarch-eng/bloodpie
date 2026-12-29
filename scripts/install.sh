#!/bin/sh
# Build and install bloodpie from this checkout (Pi's installer equivalent).
set -eu
PREFIX="${1:-$HOME/.local/bin}"
cd "$(dirname "$0")/.."
export PATH="$PATH:$HOME/.blood/bin"
command -v blood >/dev/null 2>&1 || { echo "blood not found: curl -fsSL https://blood-lang.org/install.sh | sh" >&2; exit 1; }
mkdir -p "$PREFIX"
blood build bloodpie.main -o "$PREFIX/bloodpie"
blood build bloodpie.tuiapp.main -o "$PREFIX/bloodpie-tui"
blood build bloodpie.chordapp.main -o "$PREFIX/bloodpie-chord"
cp catalog.json bloodpie-goal.py bloodpie_memory.py CHANGELOG.md "$PREFIX/"
# Catalog fallback next to the agent dir, so bloodpie finds its full model
# catalog from any working directory (the working directory's catalog.json is never read).
mkdir -p "$HOME/.bloodpie/agent"
[ -e "$HOME/.bloodpie/agent/catalog.json" ] || cp catalog.json "$HOME/.bloodpie/agent/catalog.json"
echo "installed: $PREFIX/bloodpie $PREFIX/bloodpie-tui $PREFIX/bloodpie-chord (catalog.json in $PREFIX and ~/.bloodpie/agent/)"
