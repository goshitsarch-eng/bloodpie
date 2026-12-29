{
  description = "bloodpie — Pi rewritten in Blood (EXPERIMENTAL flake: untested; pure offline Nix builds also need a vendored Blood package store)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      # Intel macOS has no prebuilt Blood 0.0.25 archive (cross-compile only).
      systems = [ "x86_64-linux" "aarch64-linux" "aarch64-darwin" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f (import nixpkgs { inherit system; }));
      bloodVersion = "0.0.25";
      bloodAssets = {
        "x86_64-linux" = {
          host = "linux-x86_64";
          # Matches scripts/release.Containerfile (0c5e9087...fd7e84).
          hash = "sha256-DF6Qh37aKhdFANvgLzezWwxedxp+YJGbPrQstRf9foQ=";
        };
        "aarch64-linux" = {
          host = "linux-arm64";
          # Matches scripts/release.Containerfile (68a0dd09...b2249).
          hash = "sha256-aKDdCfQ4buijnEEghX4BX8lK+hgwypg0G7eg+ylLIkk=";
        };
        "aarch64-darwin" = {
          host = "macos-arm64";
          # Fill on first macOS build from upstream Blood v0.0.25 SHA256SUMS.txt.
          hash = null;
        };
      };
    in {
      packages = forAll (pkgs:
        let
          asset = bloodAssets.${pkgs.stdenv.hostPlatform.system};
          blood = pkgs.stdenv.mkDerivation {
            pname = "blood";
            version = bloodVersion;
            # Blood publishes installable releases at https://github.com/anomalyco/blood/releases.
            src = pkgs.fetchurl {
              url = "https://github.com/anomalyco/blood/releases/download/v${bloodVersion}/blood-${bloodVersion}-${asset.host}.tar.gz";
              hash = if asset.hash != null then asset.hash else pkgs.lib.fakeHash;
            };
            sourceRoot = ".";
            installPhase = ''
              mkdir -p $out/bin $out/blood-home
              cp -r . $out/blood-home
              # Blood release archives place `blood` and `std-store/` at the archive root.
              ln -s $out/blood-home/blood $out/bin/blood
            '';
          };
        in {
          default = pkgs.stdenv.mkDerivation {
            pname = "bloodpie";
            version = "0.1.0";
            src = ./.;
            nativeBuildInputs = [ blood pkgs.clang pkgs.lld pkgs.python3 ];
            buildPhase = ''
              export HOME=$TMPDIR
              export BLOOD_CC="${pkgs.clang}/bin/clang"
              # Note: in a pure offline Nix sandbox, `blood pkg fetch` needs a
              # fixed-output dependency store matching package.lock.
              blood check
              blood build bloodpie.main -o bloodpie
              blood build bloodpie.tuiapp.main -o bloodpie-tui
              blood build bloodpie.chordapp.main -o bloodpie-chord
            '';
            installPhase = ''
              mkdir -p $out/lib/bloodpie $out/bin $out/share/doc/bloodpie/examples/extensions
              cp bloodpie bloodpie-tui bloodpie-chord catalog.json bloodpie-goal.py bloodpie_memory.py CHANGELOG.md $out/lib/bloodpie/
              for name in bloodpie bloodpie-tui bloodpie-chord; do
                ln -s ../lib/bloodpie/$name $out/bin/$name
              done
              ln -s ../lib/bloodpie/bloodpie $out/bin/bloodpie-rpc
              cp README.md GUIDE.md CHANGELOG.md EXTENSIONS.md LICENSE NOTICE.md $out/share/doc/bloodpie/
              cp examples/extensions/*.lua $out/share/doc/bloodpie/examples/extensions/
            '';
            meta = {
              description = "Native coding agent for the terminal, rewritten in Blood from Pi";
              homepage = "https://github.com/goshitsarch-eng/bloodpie";
              license = pkgs.lib.licenses.mit;
              mainProgram = "bloodpie";
              platforms = systems;
            };
          };
        });
    };
}
