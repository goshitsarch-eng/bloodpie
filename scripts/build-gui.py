#!/usr/bin/env python3
"""Build Bloodpie Desktop.

The desktop app depends on the agent core, which lives at the repository root.
Blood resolves a path dependency only inside a workspace, and a workspace at the
root would make every CLI build, test and package pull in the GUI's native
libraries. So this assembles a workspace under dist/ from copies of the core and
gui/, and leaves the root package standalone.

Needs Clang 19+, wgpu-native v29 and the Linux windowing development packages;
see gui/README.md. BLOOD_CC selects the C compiler, as for any Blood build.
"""

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
STAGE = ROOT / "dist" / "gui-workspace"


def split_grants(manifest):
    """A workspace member may not hold grants, so move them to the workspace."""
    found = re.search(r"^    grants: \[\n.*?^    \]\n", manifest, re.M | re.S)
    if not found:
        return manifest, ""
    return manifest[: found.start()] + manifest[found.end() :], found.group(0)


def drop_direct(grants, manifest):
    """Blood rejects a grant for a package that a member depends on directly."""
    direct = set(re.findall(r'Dep \{ name: "([^"]+)"', manifest))
    kept = []
    for line in grants.splitlines(keepends=True):
        via = re.search(r"Grant \{ via: \[(.*?)\]", line)
        if via and re.findall(r'"([^"]+)"', via.group(1))[-1] in direct:
            continue
        kept.append(line)
    return "".join(kept)


def mirror(sources, target):
    """Copy sources into target and drop files that no longer exist."""
    target.mkdir(parents=True, exist_ok=True)
    wanted = {source.name for source in sources}
    for stale in target.glob("*.blood"):
        if stale.name not in wanted:
            stale.unlink()
    for source in sources:
        shutil.copy2(source, target / source.name)


def assemble():
    mirror([p for p in ROOT.glob("*.blood") if p.name != "package.blood"] + [ROOT / "package.blood"], STAGE / "core")
    manifest, grants = split_grants((ROOT / "package.blood").read_text())
    (STAGE / "core" / "package.blood").write_text(manifest)
    mirror(list((ROOT / "gui").glob("*.blood")), STAGE / "desktop")
    shutil.copytree(ROOT / "gui" / "native", STAGE / "desktop" / "native", dirs_exist_ok=True)
    grants = drop_direct(grants, (ROOT / "gui" / "package.blood").read_text())
    (STAGE / "workspace.blood").write_text(
        'Workspace {\n    members: ["core", "desktop"]\n' + grants + "}\n"
    )
    committed = ROOT / "gui" / "workspace.lock"
    if committed.exists():
        shutil.copy2(committed, STAGE / "package.lock")


def blood(*args, env=None):
    print("+ blood", " ".join(args), flush=True)
    result = subprocess.run(["blood", *args], cwd=STAGE, env=env)
    if result.returncode:
        sys.exit(result.returncode)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("-o", "--out", default=str(ROOT / "dist" / "bloodpie-desktop"))
    parser.add_argument("--check", action="store_true", help="type-check only")
    parser.add_argument("--test", action="store_true", help="also run the desktop tests")
    parser.add_argument("--target", help="cross-compile the app for this Blood target; tests still run natively")
    parser.add_argument("--lock", action="store_true", help="refresh gui/workspace.lock")
    options = parser.parse_args()

    assemble()
    if options.lock or not (STAGE / "package.lock").exists():
        blood("pkg", "lock")
        shutil.copy2(STAGE / "package.lock", ROOT / "gui" / "workspace.lock")
    blood("pkg", "fetch")
    blood("check")
    if options.check:
        return
    if options.test:
        # The tests draw nothing. A BLOOD_CC wrapper that adds wgpu headers from
        # outside the package is refused by `blood test`, so leave it out here.
        blood("test", "desktop", env={k: v for k, v in os.environ.items() if k != "BLOOD_CC"})
    target = ["--target", options.target] if options.target else []
    blood("build", "desktop.main", *target, "-o", str(pathlib.Path(options.out).resolve()))


if __name__ == "__main__":
    main()
