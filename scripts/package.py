#!/usr/bin/env python3
"""Package built Linux binaries: tar.gz, deb, rpm, checksums, manifest and SBOM.

    python3 scripts/package.py BUILD_DIR -o OUT_DIR

BUILD_DIR holds bloodpie, bloodpie-tui and bloodpie-chord. With bloodpie-desktop
and libwgpu_native.so there too, the desktop packages are built as well.

Installed packages keep everything in /usr/lib/bloodpie, with links in /usr/bin:
the binaries find their catalog and helper scripts beside themselves.
"""

import argparse
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
CLI = ["bloodpie", "bloodpie-tui", "bloodpie-chord"]
RPC_LINK = "bloodpie-rpc"
DATA = ["catalog.json", "bloodpie-goal.py", "bloodpie_memory.py"]
DOCS = ["README.md", "GUIDE.md", "CHANGELOG.md", "EXTENSIONS.md", "LICENSE", "NOTICE.md"]
DEB_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}


def run(*command, **kwargs):
    return subprocess.run(command, check=True, text=True, capture_output=True, **kwargs).stdout


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def elf_info(path):
    """The architecture and newest glibc symbol version a binary needs."""
    machine = run("objdump", "-f", str(path))
    arch = "aarch64" if "aarch64" in machine else "x86_64" if "x86-64" in machine else None
    if arch is None:
        sys.exit(f"{path}: not an x86-64 or ARM64 ELF binary")
    versions = [tuple(map(int, v.split("."))) for v in re.findall(r"GLIBC_(\d+\.\d+)", run("objdump", "-T", str(path)))]
    return arch, ".".join(map(str, max(versions, default=(2, 17))))


def version():
    found = re.search(r'"bloodpie (\d+\.\d+\.\d+) \(blood (\d+\.\d+\.\d+)\)"', (ROOT / "main.blood").read_text())
    if not found:
        sys.exit("main.blood: no version string")
    return found.group(1), found.group(2)


def commit():
    if os.environ.get("BLOODPIE_COMMIT"):
        return os.environ["BLOODPIE_COMMIT"]
    return run("git", "-C", str(ROOT), "rev-parse", "HEAD").strip()


def put(source, target, mode=0o644):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    target.chmod(mode)


def reset_owner(member):
    member.uid = member.gid = 0
    member.uname = member.gname = "root"
    return member


def tarball(out, name, files, links=()):
    path = out / f"{name}.tar.gz"
    with tempfile.TemporaryDirectory() as temp:
        stage = pathlib.Path(temp) / name
        install_tree(stage, files, links)
        with tarfile.open(path, "w:gz") as archive:
            archive.add(stage, arcname=name, filter=reset_owner)
    return path


def install_tree(root, files, links):
    for source, relative, mode in files:
        put(source, root / relative, mode)
    for link, target in links:
        (root / link).parent.mkdir(parents=True, exist_ok=True)
        (root / link).symlink_to(target)


def deb(out, package, upstream, build, arch, files, links, depends, recommends, summary):
    deb_version = f"{upstream}+git{build[:8]}"
    path = out / f"{package}_{deb_version}_{DEB_ARCH[arch]}.deb"
    with tempfile.TemporaryDirectory() as temp:
        root = pathlib.Path(temp) / "root"
        install_tree(root, files, links)
        size = sum(f.stat().st_size for f in root.rglob("*") if f.is_file() and not f.is_symlink())
        control = root / "DEBIAN/control"
        control.parent.mkdir(parents=True)
        fields = [
            f"Package: {package}",
            f"Version: {deb_version}",
            f"Architecture: {DEB_ARCH[arch]}",
            "Maintainer: Bloodpie <noreply@github.com>",
            f"Installed-Size: {size // 1024}",
            f"Depends: {', '.join(d.format(deb=deb_version) for d in depends)}",
        ]
        if recommends:
            fields.append(f"Recommends: {', '.join(recommends)}")
        fields += ["Section: devel", "Priority: optional", "Homepage: https://github.com/goshitsarch-eng/bloodpie",
                   f"Description: {summary}"]
        control.write_text("\n".join(fields) + "\n")
        root.chmod(0o755)
        run("dpkg-deb", "--root-owner-group", "--build", str(root), str(path))
    return path


def rpm(out, package, upstream, build, arch, files, links, requires, summary):
    release = f"1.git{build[:8]}"
    with tempfile.TemporaryDirectory() as temp:
        top = pathlib.Path(temp)
        payload = top / "payload"
        install_tree(payload, files, links)
        listed = [f"/{p.relative_to(payload)}" for p in sorted(payload.rglob("*")) if p.is_symlink() or p.is_file()]
        owned = ["%dir /usr/lib/bloodpie"] if package == "bloodpie" else []
        spec = top / f"{package}.spec"
        spec.write_text("\n".join([
            "%global __os_install_post %{nil}",
            "%global _build_id_links none",
            f"Name: {package}",
            f"Version: {upstream}",
            f"Release: {release}",
            f"Summary: {summary}",
            "License: MIT",
            "URL: https://github.com/goshitsarch-eng/bloodpie",
            "AutoReqProv: no",
            *[f"Requires: {r.format(rpm=f'{upstream}-{release}')}" for r in requires],
            "%description",
            summary,
            "%install",
            f"mkdir -p %{{buildroot}} && cp -a {payload}/. %{{buildroot}}/",
            "%files",
            *owned,
            *listed,
            "",
        ]))
        run("rpmbuild", "-bb", "--target", arch, "--define", f"_topdir {top}/rpm", "--define", f"_rpmdir {top}/out", str(spec))
        built, = (top / "out").rglob("*.rpm")
        path = out / built.name
        shutil.copyfile(built, path)
    return path


def locked_packages():
    """Name, version and commit of every Blood package the lockfiles pin."""
    found = {}
    for lock in [ROOT / "package.lock", ROOT / "gui/workspace.lock"]:
        if not lock.exists():
            continue
        for block in re.findall(r"LockedDep \{(.*?)\n    \}", lock.read_text(), re.S):
            fields = dict(re.findall(r'^\s*(\w+): "([^"]*)"', block, re.M))
            if "commit" in fields:
                found[fields["name"]] = fields
    return [found[name] for name in sorted(found)]


def sbom(upstream, blood, build, wgpu):
    components = [{"type": "application", "name": "blood", "version": blood,
                   "purl": f"pkg:github/anomalyco/blood@v{blood}", "description": "compiler, runtime and standard library"}]
    for dep in locked_packages():
        components.append({"type": "library", "name": dep["name"], "version": dep.get("version", ""),
                           "purl": f"pkg:generic/{dep['name']}@{dep.get('version', '')}?vcs_url=git+{dep.get('url', '')}@{dep['commit']}"})
    if wgpu:
        components.append({"type": "library", "name": "wgpu-native", "version": wgpu,
                           "purl": f"pkg:github/gfx-rs/wgpu-native@v{wgpu}",
                           "licenses": [{"expression": "MIT OR Apache-2.0"}]})
        # Shipped with the desktop app, which is what brings wgpu in too.
        components.append({"type": "file", "name": "IBM Plex Sans and Mono", "licenses": [{"license": {"id": "OFL-1.1"}}]})
    return {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"component": {"type": "application", "name": "bloodpie", "version": upstream,
                                       "purl": f"pkg:github/goshitsarch-eng/bloodpie@{build}"}},
            "components": components}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("build_dir", type=pathlib.Path)
    parser.add_argument("-o", "--out", type=pathlib.Path, default=ROOT / "dist/release")
    parser.add_argument("--wgpu-version", default=os.environ.get("WGPU_VERSION", ""))
    args = parser.parse_args()

    build_dir, out = args.build_dir.resolve(), args.out.resolve()
    missing = [n for n in CLI if not (build_dir / n).is_file()]
    if missing:
        sys.exit(f"{build_dir}: missing {', '.join(missing)}")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)

    upstream, blood = version()
    build = commit()
    infos = {n: elf_info(build_dir / n) for n in CLI}
    arches = {a for a, _ in infos.values()}
    if len(arches) != 1:
        sys.exit("binaries for more than one architecture")
    arch = arches.pop()
    newest = lambda names: max((infos[n][1] for n in names), key=lambda v: tuple(map(int, v.split("."))))
    cli_glibc = newest(CLI)

    system = "usr/lib/bloodpie"
    examples = sorted((ROOT / "examples/extensions").glob("*.lua"))
    plain = [(build_dir / n, n, 0o755) for n in CLI]
    plain += [(ROOT / n, n, 0o644) for n in DATA + DOCS]
    plain += [(f, f"examples/extensions/{f.name}", 0o644) for f in examples]
    plain_links = [(RPC_LINK, "bloodpie")]
    cli_files = [(s, f"{system}/{r}", m) for s, r, m in plain if r not in DOCS and not r.startswith("examples/")]
    cli_files += [(ROOT / n, f"usr/share/doc/bloodpie/{n}", 0o644) for n in DOCS]
    cli_files += [(f, f"usr/share/doc/bloodpie/examples/extensions/{f.name}", 0o644) for f in examples]
    cli_links = [(f"usr/bin/{n}", f"../lib/bloodpie/{n}") for n in CLI]
    cli_links.append((f"usr/bin/{RPC_LINK}", "../lib/bloodpie/bloodpie"))
    summary = "Native coding agent for the terminal"

    artifacts = [tarball(out, f"bloodpie-{upstream}-linux-{arch}", plain, plain_links)]
    artifacts.append(deb(out, "bloodpie", upstream, build, arch, cli_files, cli_links,
                         [f"libc6 (>= {cli_glibc})"], ["git", "python3", "ripgrep"], summary))
    artifacts.append(rpm(out, "bloodpie", upstream, build, arch, cli_files, cli_links,
                         [f"glibc >= {cli_glibc}"], summary))

    glibc = {"cli": cli_glibc}
    desktop = build_dir / "bloodpie-desktop"
    if desktop.is_file():
        library = build_dir / "libwgpu_native.so"
        if not library.is_file():
            sys.exit(f"{build_dir}: the desktop app needs libwgpu_native.so beside it")
        if "$ORIGIN" not in run("objdump", "-p", str(desktop)):
            sys.exit(f"{desktop}: not linked with an $ORIGIN run path; it would not find the bundled library")
        infos["bloodpie-desktop"] = elf_info(desktop)
        glibc["desktop"] = newest(["bloodpie-desktop"] + CLI)
        icon = ROOT / "gui/assets/bloodpie.svg"
        entry = ROOT / "gui/assets/bloodpie.desktop"
        own = [(desktop, "bloodpie-desktop", 0o755), (library, "libwgpu_native.so", 0o755)]
        fonts = sorted((build_dir / "fonts").glob("*"))
        if not any(f.suffix == ".ttf" for f in fonts):
            sys.exit(f"{build_dir}: the desktop app needs its fonts in fonts/ beside it")
        own += [(f, f"fonts/{f.name}", 0o644) for f in fonts]
        portable = own + [(ROOT / "catalog.json", "catalog.json", 0o644), (ROOT / "bloodpie-goal.py", "bloodpie-goal.py", 0o644),
                          (ROOT / "bloodpie_memory.py", "bloodpie_memory.py", 0o644), (icon, "bloodpie.svg", 0o644),
                          (entry, "bloodpie.desktop", 0o644), (ROOT / "gui/README.md", "README.md", 0o644),
                          (ROOT / "LICENSE", "LICENSE", 0o644),
                          (ROOT / "NOTICE.md", "NOTICE.md", 0o644),
                          (ROOT / "CHANGELOG.md", "CHANGELOG.md", 0o644)]
        licences = sorted((ROOT / "gui/assets/licenses").glob("*"))
        portable += [(f, f"licenses/{f.name}", 0o644) for f in licences]
        files = [(s, f"{system}/{r}", m) for s, r, m in own]
        # Drawn for their size, the small PNGs stay sharper than a scaled-down SVG.
        files += [(ROOT / f"gui/assets/icons/png/bloodpie-{n}.png", f"usr/share/icons/hicolor/{n}x{n}/apps/bloodpie.png", 0o644)
                  for n in (16, 22, 24, 32, 48, 64, 128, 256, 512)]
        files += [(icon, "usr/share/icons/hicolor/scalable/apps/bloodpie.svg", 0o644),
                  (entry, "usr/share/applications/bloodpie.desktop", 0o644),
                  (ROOT / "gui/README.md", "usr/share/doc/bloodpie-desktop/README.md", 0o644),
                  (ROOT / "NOTICE.md", "usr/share/doc/bloodpie-desktop/NOTICE.md", 0o644),
                  (ROOT / "CHANGELOG.md", "usr/share/doc/bloodpie-desktop/CHANGELOG.md", 0o644)]
        files += [(f, f"usr/share/doc/bloodpie-desktop/licenses/{f.name}", 0o644) for f in licences]
        links = [("usr/bin/bloodpie-desktop", "../lib/bloodpie/bloodpie-desktop")]
        summary = "Desktop window for the Bloodpie coding agent"
        artifacts.append(tarball(out, f"bloodpie-desktop-{upstream}-linux-{arch}", portable))
        artifacts.append(deb(out, "bloodpie-desktop", upstream, build, arch, files, links,
                             ["bloodpie (= {deb})", f"libc6 (>= {glibc['desktop']})", "libwayland-client0", "libxkbcommon0",
                              "libxcb1", "libxcb-randr0", "libharfbuzz0b", "libfontconfig1", "libfreetype6", "libvulkan1"],
                             ["mesa-vulkan-drivers"], summary))
        artifacts.append(rpm(out, "bloodpie-desktop", upstream, build, arch, files, links,
                             ["bloodpie = {rpm}", f"glibc >= {glibc['desktop']}", "libwayland-client", "libxkbcommon", "libxcb",
                              "harfbuzz", "fontconfig", "freetype", "vulkan-loader"], summary))

    (out / f"bloodpie-{upstream}-linux-{arch}.cdx.json").write_text(
        json.dumps(sbom(upstream, blood, build, args.wgpu_version if desktop.is_file() else ""), indent=2) + "\n")
    manifest = {
        "name": "bloodpie", "version": upstream, "commit": build, "blood": blood, "platform": f"linux-{arch}",
        "minimum_glibc": glibc, "signed": False,
        "binaries": {n: {"bytes": (build_dir / n).stat().st_size, "sha256": sha256(build_dir / n)} for n in infos},
        "artifacts": {p.name: {"bytes": p.stat().st_size, "sha256": sha256(p)} for p in artifacts},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    listed = sorted(p for p in out.iterdir() if p.is_file())
    (out / "SHA256SUMS").write_text("".join(f"{sha256(p)}  {p.name}\n" for p in listed))
    for p in sorted(out.iterdir()):
        print(f"{p.stat().st_size:>12,}  {p.name}")
    print(f"minimum glibc: {glibc}; {platform.machine()} build host; unsigned")


if __name__ == "__main__":
    main()
