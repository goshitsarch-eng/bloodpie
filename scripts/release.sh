#!/bin/sh
# Build and exercise a local release-candidate tarball (-rc-). This never uploads files.
# Published release archives, deb/rpm packages and SHA256SUMS come from scripts/package.py.
set -eu
cd "$(dirname "$0")/.."
export PATH="$PATH:$HOME/.blood/bin"
mkdir -p dist
work="$(mktemp -d "$PWD/dist/.candidate.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM
python3 scripts/test-goal-memory.py
blood check
python3 scripts/check-persistence-lint.py
blood test
blood build bloodpie.main -o "$work/bloodpie"
blood build bloodpie.tuiapp.main -o "$work/bloodpie-tui"
blood build bloodpie.chordapp.main -o "$work/bloodpie-chord"

mkdir "$work/home"
reported="$(cd "$work/home" && env -i PATH="$PATH" HOME="$PWD" BLOODPIE_HTTP=0 ../bloodpie --version)"
version="$(printf '%s\n' "$reported" | awk 'NR==1 && $1=="bloodpie" {print $2}')"
case "$version" in ''|*[!0-9A-Za-z.-]*) echo "Invalid binary version" >&2; exit 1;; esac
name="bloodpie-$version-rc-$(uname -s | tr '[:upper:]' '[:lower:]')-$(uname -m)"
stage="$work/$name"
mkdir -p "$stage/examples/extensions"
mv "$work/bloodpie" "$work/bloodpie-tui" "$work/bloodpie-chord" "$stage/"
ln -sf bloodpie "$stage/bloodpie-rpc"
cp catalog.json bloodpie-goal.py bloodpie_memory.py README.md GUIDE.md CHANGELOG.md EXTENSIONS.md NOTICE.md PARITY.md RELEASE-AUDIT.md LICENSE "$stage/"
cp examples/extensions/*.lua "$stage/examples/extensions/"
cat >"$stage/INSTALL" <<'EOF'
Bloodpie preview build
Read RELEASE-AUDIT.md before connecting accounts. Use a compatible native
runtime. On Linux the binaries require glibc. No Blood compiler is needed.

Run locally with ./bloodpie --echo (or BLOODPIE_HTTP=0 ./bloodpie), or install
from this directory:
    mkdir -p "$HOME/.local/bin" "$HOME/.bloodpie/agent"
    cp bloodpie bloodpie-tui bloodpie-chord bloodpie-goal.py bloodpie_memory.py CHANGELOG.md "$HOME/.local/bin/"
    ln -sf bloodpie "$HOME/.local/bin/bloodpie-rpc"
    test -e "$HOME/.bloodpie/agent/catalog.json" || cp catalog.json "$HOME/.bloodpie/agent/"
Add ~/.local/bin to PATH. If an older catalog exists, review before replacing.
Keep GUIDE.md and LICENSE out of ~/.local/bin so `bloodpie update` treats that
copy as a local install rather than an unpacked release archive.
EOF

python3 scripts/test-session-contracts.py "$stage/bloodpie"
if [ "${BLOODPIE_TEST_GOALS:-0}" = 1 ]; then python3 scripts/test-goal.py "$stage/bloodpie"; fi
sh scripts/eval.sh "$stage/bloodpie"
python3 scripts/test-models.py "$stage/bloodpie"
python3 scripts/test-login.py "$stage/bloodpie"
python3 scripts/test-tui.py "$stage/bloodpie" 1000
python3 scripts/test-tui.py "$stage/bloodpie-tui" 25
"${ROAM_PYTHON:-python3}" scripts/test-roam.py "$stage/bloodpie-chord"

tar -czf "$work/$name.tar.gz" -C "$work" "$name"
(
    cd "$work"
    if command -v sha256sum >/dev/null; then
        sha256sum "$name.tar.gz" >"$name.tar.gz.sha256"
        sha256sum -c "$name.tar.gz.sha256"
    else
        shasum -a 256 "$name.tar.gz" >"$name.tar.gz.sha256"
        shasum -a 256 -c "$name.tar.gz.sha256"
    fi
    cd home
    tar -xzf "../$name.tar.gz"
    env -i HOME="$PWD" PATH="$PATH" PI_OFFLINE=1 BLOODPIE_HTTP=0 "./$name/bloodpie" --echo -p "release smoke" | grep -F "release smoke"
    printf '{"id":"1","type":"get_state"}\n' | env -i HOME="$PWD" PATH="$PATH" PI_OFFLINE=1 BLOODPIE_HTTP=0 "./$name/bloodpie-rpc" --echo --no-session | grep -F '"command":"get_state"'
)
mv "$work/$name.tar.gz" "$work/$name.tar.gz.sha256" dist/
echo "dist/$name.tar.gz"
cat "dist/$name.tar.gz.sha256"
