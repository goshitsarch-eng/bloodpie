# Release build environment: Ubuntu 22.04, so binaries need an older glibc than a
# current distribution would give them. Used by scripts/release-linux.sh.
FROM docker.io/library/ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
  && curl -fsSLo /tmp/llvm.asc https://apt.llvm.org/llvm-snapshot.gpg.key \
  && gpg --show-keys --with-colons /tmp/llvm.asc | grep -q ':6084F3CF814B57C1CF12EFD515CF4D18AF4F7421:' \
  && gpg --dearmor -o /usr/share/keyrings/llvm.gpg /tmp/llvm.asc \
  && echo 'deb [signed-by=/usr/share/keyrings/llvm.gpg] https://apt.llvm.org/jammy/ llvm-toolchain-jammy-19 main' >/etc/apt/sources.list.d/llvm.list \
  && apt-get update \
  && apt-get install -y --no-install-recommends clang-19 libc6-dev make git python3 unzip binutils binutils-multiarch dpkg-dev rpm ripgrep \
       libwayland-dev libxkbcommon-dev libxkbcommon-x11-dev libxcb1-dev libxcb-randr0-dev libfreetype-dev libharfbuzz-dev libfontconfig-dev fonts-ibm-plex \
  && if [ "$(uname -m)" = x86_64 ]; then apt-get install -y --no-install-recommends lld-19 gcc-aarch64-linux-gnu libc6-dev-arm64-cross; fi \
  && rm -rf /var/lib/apt/lists/* /tmp/llvm.asc

# Pinned downloads, checked against the publishers' release checksums.
RUN set -eu; \
  case "$(uname -m)" in \
    x86_64) blood=x86_64; blood_sha=0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84; \
            wgpu=x86_64; wgpu_sha=95a4d90c071005a98d03eab348beaa6b07e16eb00d1dcdb9f8348f75eb97ec5a ;; \
    aarch64) blood=arm64; blood_sha=68a0dd09f4386ee8a39c4120857e015fc94afa1830ca98341bb7a0fb294b2249; \
             wgpu=aarch64; wgpu_sha=015fcdf1dbae82e614a783cc38017e5399ae0927a889fe9b69c9b664bc61b47a ;; \
    *) echo "unsupported architecture" >&2; exit 1 ;; \
  esac; \
  curl -fsSLo /tmp/blood.tar.gz "https://github.com/anomalyco/blood/releases/download/v0.0.25/blood-0.0.25-linux-$blood.tar.gz"; \
  echo "$blood_sha  /tmp/blood.tar.gz" | sha256sum -c; \
  mkdir -p /opt/blood; tar -xzf /tmp/blood.tar.gz -C /opt/blood; ln -s /opt/blood/blood /usr/local/bin/blood; \
  curl -fsSLo /tmp/wgpu.zip "https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-linux-$wgpu-release.zip"; \
  echo "$wgpu_sha  /tmp/wgpu.zip" | sha256sum -c; \
  unzip -q /tmp/wgpu.zip -d /tmp/wgpu; \
  cp -r /tmp/wgpu/include/webgpu /usr/local/include/; cp /tmp/wgpu/lib/libwgpu_native.so /usr/local/lib/; ldconfig; \
  rm -rf /tmp/blood.tar.gz /tmp/wgpu.zip /tmp/wgpu; \
  blood --version

# On x86-64, the ARM64 windowing libraries and wgpu, to cross-compile the desktop app.
RUN set -eu; [ "$(uname -m)" = x86_64 ] || exit 0; \
  dpkg --add-architecture arm64; \
  sed -i 's/^deb http/deb [arch=amd64] http/' /etc/apt/sources.list; \
  for s in jammy jammy-updates jammy-security; do \
    echo "deb [arch=arm64] http://ports.ubuntu.com/ubuntu-ports $s main universe"; \
  done >/etc/apt/sources.list.d/arm64.list; \
  apt-get update; \
  apt-get install -y --no-install-recommends libc6-dev:arm64 libwayland-dev:arm64 libxkbcommon-dev:arm64 \
    libxkbcommon-x11-dev:arm64 libxcb1-dev:arm64 libxcb-randr0-dev:arm64 libfreetype-dev:arm64 \
    libharfbuzz-dev:arm64 libfontconfig-dev:arm64; \
  curl -fsSLo /tmp/wgpu.zip https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-linux-aarch64-release.zip; \
  echo "015fcdf1dbae82e614a783cc38017e5399ae0927a889fe9b69c9b664bc61b47a  /tmp/wgpu.zip" | sha256sum -c; \
  mkdir -p /opt/wgpu-arm64; unzip -q /tmp/wgpu.zip -d /opt/wgpu-arm64; \
  rm -rf /var/lib/apt/lists/* /tmp/wgpu.zip

COPY release-cc release-cc-arm64 /usr/local/bin/
RUN chmod 755 /usr/local/bin/release-cc /usr/local/bin/release-cc-arm64
