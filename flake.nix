{
  description = "bloodpie — Pi rewritten in Blood (EXPERIMENTAL flake: fetches the pinned Blood release binary; not yet CI-tested)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" "aarch64-darwin" "x86_64-darwin" ];
      forAll = f: nixpkgs.lib.genAttrs systems (system: f (import nixpkgs { inherit system; }));
      bloodVersion = "0.0.25";
    in {
      packages = forAll (pkgs:
        let
          blood = pkgs.stdenv.mkDerivation {
            pname = "blood";
            version = bloodVersion;
            # Blood publishes installable releases via https://blood.sh/install;
            # point this at the matching release asset for your platform.
            src = pkgs.fetchurl {
              url = "https://github.com/anomalyco/blood/releases/download/v${bloodVersion}/blood-${pkgs.stdenv.hostPlatform.system}.tar.gz";
              hash = pkgs.lib.fakeHash; # fill on first build: nix will print the real hash
            };
            sourceRoot = ".";
            installPhase = ''
              mkdir -p $out/bin
              cp -r . $out/blood-home
              ln -s $out/blood-home/bin/blood $out/bin/blood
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
              blood check
              blood build bloodpie.main -o bloodpie
              blood build bloodpie.tuiapp.main -o bloodpie-tui
              blood build bloodpie.chordapp.main -o bloodpie-chord
            '';
            installPhase = ''
              mkdir -p $out/bin $out/share/bloodpie
              cp bloodpie bloodpie-goal.py bloodpie_memory.py bloodpie-tui bloodpie-chord $out/bin/
              cp catalog.json $out/share/bloodpie/
            '';
          };
        });
    };
}
