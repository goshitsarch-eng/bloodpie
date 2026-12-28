#!/bin/sh
# Build a distributable bloodpie tarball for the current platform:
# dist/bloodpie-<version>-<os>-<arch>.tar.gz (+ .sha256) containing the three
# binaries (run from the extracted directory so ./catalog.json resolves).
set -eu
cd "$(dirname "$0")/.."
export PATH="$HOME/.blood/bin:$PATH"
VERSION="$(./bloodpie --version 2>/dev/null | awk '{print $2}' || echo 0.1.0)"
[ -x ./bloodpie ] || VERSION="0.1.0"
OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
ARCH="$(uname -m)"
NAME="bloodpie-${VERSION}-${OS}-${ARCH}"
STAGE="dist/${NAME}"

blood check
blood build bloodpie.main -o ./bloodpie
blood build bloodpie.tuiapp.main -o ./bloodpie-tui
blood build bloodpie.chordapp.main -o ./bloodpie-chord

rm -rf "$STAGE"
mkdir -p "$STAGE"
cp bloodpie bloodpie-tui bloodpie-chord catalog.json README.md PARITY.md "$STAGE/"
cat > "$STAGE/INSTALL" <<EOF
bloodpie ${VERSION} (${OS}-${ARCH})

Run in place:   ./bloodpie
Or install:     cp bloodpie bloodpie-tui bloodpie-chord catalog.json ~/.local/bin/
                (keep catalog.json next to wherever you run bloodpie from,
                 or set BLOODPIE_CATALOG_URL to a hosted catalog copy)
Requires: nothing at runtime (static user-space binaries).
Real providers: automatic when a provider API key is set (ANTHROPIC_API_KEY, ... or /login); BLOODPIE_HTTP=0 forces offline.
EOF
tar -czf "dist/${NAME}.tar.gz" -C dist "$NAME"
(cd dist && sha256sum "${NAME}.tar.gz" > "${NAME}.tar.gz.sha256")
echo "dist/${NAME}.tar.gz"
cat "dist/${NAME}.tar.gz.sha256"
