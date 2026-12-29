#!/usr/bin/env python3
"""Unit tests for packaging, installer layout, version/pin alignment, and flake.nix.

Runs without compiling Blood or starting containers; deb/rpm checks run when
dpkg-deb/rpmbuild are installed on the host.
"""

import base64
import hashlib
import json
import os
import pathlib
import re
import runpy
import shutil
import subprocess
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG = runpy.run_path(str(ROOT / "scripts/package.py"))


class DistributionTests(unittest.TestCase):
    def test_versions_and_compiler_pins_align(self):
        main_ver, blood_ver = PKG["version"]()
        self.assertEqual(
            re.search(r'version: "([^"]+)"', (ROOT / "package.blood").read_text()).group(1),
            main_ver,
        )
        self.assertEqual(
            re.search(r'version: "([^"]+)"', (ROOT / "gui/package.blood").read_text()).group(1),
            main_ver,
        )
        flake = (ROOT / "flake.nix").read_text()
        self.assertEqual(re.search(r'version = "([^"]+)";', flake).group(1), main_ver)
        self.assertEqual(re.search(r'bloodVersion = "([^"]+)";', flake).group(1), blood_ver)

        container = (ROOT / "scripts/release.Containerfile").read_text()
        self.assertIn(f"blood-{blood_ver}-linux-$blood.tar.gz", container)
        for nix_sys, arch_var in (("x86_64-linux", "x86_64"), ("aarch64-linux", "aarch64")):
            hex_sha = re.search(rf"{arch_var}\) blood=\w+; blood_sha=([0-9a-f]{{64}});", container).group(1)
            sri = "sha256-" + base64.b64encode(bytes.fromhex(hex_sha)).decode()
            self.assertIn(f'"{nix_sys}"', flake)
            self.assertIn(sri, flake)

        wgpu_container = re.search(r"wgpu-native/releases/download/v([0-9.]+)/", container).group(1)
        build_rel = (ROOT / "scripts/build-release.sh").read_text()
        for found in re.findall(r"--wgpu-version ([0-9.]+)", build_rel):
            self.assertEqual(found, wgpu_container)

    def test_flake_layout_and_blood_archive_rules(self):
        flake = (ROOT / "flake.nix").read_text()
        self.assertNotIn("blood-home/bin/blood", flake)
        self.assertIn("ln -s $out/blood-home/blood $out/bin/blood", flake)
        self.assertIn("blood-${bloodVersion}-${asset.host}.tar.gz", flake)
        self.assertIn("ln -s ../lib/bloodpie/bloodpie $out/bin/bloodpie-rpc", flake)
        self.assertNotIn("x86_64-darwin\" ]", flake)
        for doc in PKG["DOCS"]:
            self.assertIn(doc, flake)

    def test_tarball_creates_rpc_link_and_docs(self):
        ver, _ = PKG["version"]()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            build_dir = tmp / "build"
            out_dir = tmp / "out"
            build_dir.mkdir()
            out_dir.mkdir()
            for name in PKG["CLI"]:
                (build_dir / name).write_bytes(b"#!/bin/sh\n")
                (build_dir / name).chmod(0o755)
            examples = sorted((ROOT / "examples/extensions").glob("*.lua"))
            plain = [(build_dir / n, n, 0o755) for n in PKG["CLI"]]
            plain += [(ROOT / n, n, 0o644) for n in PKG["DATA"] + PKG["DOCS"]]
            plain += [(f, f"examples/extensions/{f.name}", 0o644) for f in examples]
            tar_name = f"bloodpie-{ver}-linux-test"
            tar_path = PKG["tarball"](out_dir, tar_name, plain, [(PKG["RPC_LINK"], "bloodpie")])
            self._assert_tarball_contents(tar_path, tar_name)

    def test_package_py_creates_rpc_link_docs_and_selfupdate_names(self):
        host_elf = pathlib.Path("/bin/true")
        if not host_elf.is_file() or shutil.which("objdump") is None:
            self.skipTest("requires /bin/true and objdump")
        ver, blood_ver = PKG["version"]()
        commit = "deadbeef1234567890abcdef1234567890abcdef"
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            build_dir = tmp / "build"
            out_dir = tmp / "out"
            build_dir.mkdir()
            for name in PKG["CLI"]:
                shutil.copyfile(host_elf, build_dir / name)
                (build_dir / name).chmod(0o755)

            if shutil.which("rpmbuild") is None:
                self._check_deb_without_rpmbuild(build_dir, out_dir, ver, commit)
                return

            env = dict(os.environ, BLOODPIE_COMMIT=commit)
            res = subprocess.run(
                ["python3", str(ROOT / "scripts/package.py"), str(build_dir), "-o", str(out_dir)],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

            manifest = json.loads((out_dir / "manifest.json").read_text())
            arch = manifest["platform"].removeprefix("linux-")
            deb_arch = PKG["DEB_ARCH"][arch]
            self.assertEqual(manifest["version"], ver)
            self.assertEqual(manifest["blood"], blood_ver)
            self.assertEqual(manifest["commit"], commit)
            self.assertFalse(manifest["signed"])

            # Verify SHA256SUMS matches every file in out_dir except itself.
            sums = (out_dir / "SHA256SUMS").read_text().splitlines()
            expected_files = sorted(p.name for p in out_dir.iterdir() if p.is_file() and p.name != "SHA256SUMS")
            self.assertEqual([line.split("  ", 1)[1] for line in sums], expected_files)
            for line in sums:
                digest, name = line.split("  ", 1)
                self.assertEqual(hashlib.sha256((out_dir / name).read_bytes()).hexdigest(), digest)

            # Verify asset names match selfupdate.blood file_for() rules exactly.
            tar_name = f"bloodpie-{ver}-linux-{arch}.tar.gz"
            deb_name = f"bloodpie_{ver}+git{commit[:8]}_{deb_arch}.deb"
            rpm_name = f"bloodpie-{ver}-1.git{commit[:8]}.{arch}.rpm"
            for name in (tar_name, deb_name, rpm_name):
                self.assertTrue((out_dir / name).is_file(), name)
                self.assertIn(name, manifest["artifacts"])

            self._assert_tarball_contents(out_dir / tar_name, f"bloodpie-{ver}-linux-{arch}")
            self._assert_deb_contents(out_dir / deb_name)

            # Check RPM payload lists bloodpie-rpc and docs.
            rpm_list = subprocess.run(
                ["rpm", "-qlp", str(out_dir / rpm_name)],
                check=True, text=True, capture_output=True,
            ).stdout.splitlines()
            self.assertIn("/usr/bin/bloodpie-rpc", rpm_list)
            for doc in PKG["DOCS"]:
                self.assertIn(f"/usr/share/doc/bloodpie/{doc}", rpm_list)
            self.assertIn("/usr/share/doc/bloodpie/examples/extensions/hello.lua", rpm_list)

    def _check_deb_without_rpmbuild(self, build_dir, out_dir, ver, commit):
        arch, glibc = PKG["elf_info"](build_dir / "bloodpie")
        out_dir.mkdir(parents=True, exist_ok=True)
        examples = sorted((ROOT / "examples/extensions").glob("*.lua"))
        plain = [(build_dir / n, n, 0o755) for n in PKG["CLI"]]
        plain += [(ROOT / n, n, 0o644) for n in PKG["DATA"] + PKG["DOCS"]]
        plain += [(f, f"examples/extensions/{f.name}", 0o644) for f in examples]
        tar_name = f"bloodpie-{ver}-linux-{arch}"
        tar_path = PKG["tarball"](out_dir, tar_name, plain, [(PKG["RPC_LINK"], "bloodpie")])
        self._assert_tarball_contents(tar_path, tar_name)
        if shutil.which("dpkg-deb"):
            cli_files = [(s, f"usr/lib/bloodpie/{r}", m) for s, r, m in plain if r not in PKG["DOCS"] and not r.startswith("examples/")]
            cli_files += [(ROOT / n, f"usr/share/doc/bloodpie/{n}", 0o644) for n in PKG["DOCS"]]
            cli_files += [(f, f"usr/share/doc/bloodpie/examples/extensions/{f.name}", 0o644) for f in examples]
            cli_links = [(f"usr/bin/{n}", f"../lib/bloodpie/{n}") for n in PKG["CLI"]]
            cli_links.append((f"usr/bin/{PKG['RPC_LINK']}", "../lib/bloodpie/bloodpie"))
            deb_path = PKG["deb"](out_dir, "bloodpie", ver, commit, arch, cli_files, cli_links,
                                  [f"libc6 (>= {glibc})"], ["git", "python3", "ripgrep"], "test")
            self._assert_deb_contents(deb_path)

    def _assert_tarball_contents(self, tar_path, top):
        with tarfile.open(tar_path, "r:gz") as tf:
            by_name = {m.name: m for m in tf.getmembers()}
        rpc = by_name[f"{top}/bloodpie-rpc"]
        self.assertTrue(rpc.issym())
        self.assertEqual(rpc.linkname, "bloodpie")
        for item in PKG["CLI"] + PKG["DATA"] + PKG["DOCS"]:
            self.assertIn(f"{top}/{item}", by_name)
        self.assertIn(f"{top}/examples/extensions/hello.lua", by_name)
        # selfupdate.install_kind detects unpacked archive via GUIDE.md + LICENSE beside binary.
        self.assertIn(f"{top}/GUIDE.md", by_name)
        self.assertIn(f"{top}/LICENSE", by_name)

    def _assert_deb_contents(self, deb_path):
        listing = subprocess.run(
            ["dpkg-deb", "-c", str(deb_path)], check=True, text=True, capture_output=True
        ).stdout
        self.assertRegex(listing, r"\./usr/bin/bloodpie-rpc -> \.\./lib/bloodpie/bloodpie")
        for doc in PKG["DOCS"]:
            self.assertIn(f"./usr/share/doc/bloodpie/{doc}", listing)
        self.assertIn("./usr/share/doc/bloodpie/examples/extensions/hello.lua", listing)

    def test_install_sh_creates_rpc_symlink_and_preserves_source_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            fake_bin = tmp / "fake-bin"
            fake_bin.mkdir()
            stub = fake_bin / "blood"
            stub.write_text('#!/bin/sh\nwhile [ "$#" -gt 0 ]; do if [ "$1" = -o ]; then printf "#!/bin/sh\\n" > "$2"; chmod 755 "$2"; exit 0; fi; shift; done\nexit 1\n')
            stub.chmod(0o755)
            prefix = tmp / "opt/bin"
            home = tmp / "home"
            home.mkdir()
            env = {"PATH": f"{fake_bin}:{os.environ['PATH']}", "HOME": str(home)}
            res = subprocess.run(
                ["sh", str(ROOT / "scripts/install.sh"), str(prefix)],
                env=env, check=True, text=True, capture_output=True,
            )
            self.assertIn("bloodpie-rpc", res.stdout)
            rpc = prefix / "bloodpie-rpc"
            self.assertTrue(rpc.is_symlink())
            self.assertEqual(os.readlink(rpc), "bloodpie")
            for item in ("bloodpie", "bloodpie-tui", "bloodpie-chord", "catalog.json", "bloodpie-goal.py", "bloodpie_memory.py", "CHANGELOG.md"):
                self.assertTrue((prefix / item).is_file(), item)
            # Must NOT look like an unpacked release archive to selfupdate.install_kind.
            self.assertFalse((prefix / "GUIDE.md").exists() and (prefix / "LICENSE").exists())
            docdir = tmp / "opt/share/doc/bloodpie"
            for doc in PKG["DOCS"]:
                self.assertTrue((docdir / doc).is_file(), doc)
            self.assertTrue((docdir / "examples/extensions/hello.lua").is_file())
            self.assertTrue((home / ".bloodpie/agent/catalog.json").is_file())

            # Existing user catalog must not be overwritten.
            marker = b'{"models":[]}\n'
            (home / ".bloodpie/agent/catalog.json").write_bytes(marker)
            subprocess.run(["sh", str(ROOT / "scripts/install.sh"), str(prefix)], env=env, check=True, capture_output=True)
            self.assertEqual((home / ".bloodpie/agent/catalog.json").read_bytes(), marker)


if __name__ == "__main__":
    unittest.main()
