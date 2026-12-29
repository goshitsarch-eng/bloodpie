#!/bin/sh
# Build and install bloodpie from this checkout (Pi's installer equivalent).
set -eu
PREFIX="${1:-$HOME/.local/bin}"
cd "$(dirname "$0")/.."
export PATH="$PATH:$HOME/.blood/bin"
command -v blood >/dev/null 2>&1 || { echo "blood not found: see https://github.com/anomalyco/blood/releases" >&2; exit 1; }
mkdir -p "$PREFIX"
blood build bloodpie.main -o "$PREFIX/bloodpie"
blood build bloodpie.tuiapp.main -o "$PREFIX/bloodpie-tui"
blood build bloodpie.chordapp.main -o "$PREFIX/bloodpie-chord"
ln -sf bloodpie "$PREFIX/bloodpie-rpc"
# Keep GUIDE.md and LICENSE out of $PREFIX so selfupdate.install_kind still
# recognises this as a source install rather than an unpacked release archive.
cp catalog.json bloodpie-goal.py bloodpie_memory.py CHANGELOG.md "$PREFIX/"
# When installing into a .../bin directory, place docs where sysprompt.doc_paths looks.
if [ "$(basename "$PREFIX")" = bin ]; then
    DOCDIR="$(dirname "$PREFIX")/share/doc/bloodpie"
    mkdir -p "$DOCDIR/examples/extensions"
    cp README.md GUIDE.md CHANGELOG.md EXTENSIONS.md LICENSE NOTICE.md "$DOCDIR/"
    cp examples/extensions/*.lua "$DOCDIR/examples/extensions/"
fi
# Catalog fallback next to the agent dir, so bloodpie finds its full model
# catalog from any working directory (the working directory's catalog.json is never read).
mkdir -p "$HOME/.bloodpie/agent"
[ -e "$HOME/.bloodpie/agent/catalog.json" ] || cp catalog.json "$HOME/.bloodpie/agent/catalog.json"
echo "installed: $PREFIX/bloodpie $PREFIX/bloodpie-rpc $PREFIX/bloodpie-tui $PREFIX/bloodpie-chord (catalog.json in $PREFIX and ~/.bloodpie/agent/)"
