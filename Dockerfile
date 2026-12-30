# Bloodpie in a container (Pi containerization.md, plain-Docker method).
# Runtime image around the prebuilt binaries: build them first with
# scripts/release.sh (or `blood build` for the three entry points), then
#   docker build -t bloodpie-sandbox .
#   docker run --rm -it -e ANTHROPIC_API_KEY -e BLOODPIE_HTTP=1 \
#     -v "$PWD:/workspace" -v bloodpie-agent-home:/root/.bloodpie/agent \
#     bloodpie-sandbox
# The named volume keeps settings, credentials, and sessions between runs.
# Do not mount the host's ~/.bloodpie/agent unless the container should have
# access to your host configuration and credentials.
# The binaries link the build host's glibc; the base needs glibc >= that.
FROM fedora:latest

RUN dnf install -y --setopt=install_weak_deps=False bash ca-certificates git ripgrep python3 \
  && dnf clean all

COPY bloodpie bloodpie-goal.py bloodpie_memory.py bloodpie-tui bloodpie-chord catalog.json /usr/local/lib/bloodpie/
COPY README.md GUIDE.md CHANGELOG.md EXTENSIONS.md NOTICE.md LICENSE /usr/local/share/doc/bloodpie/
COPY examples/extensions/*.lua /usr/local/share/doc/bloodpie/examples/extensions/
RUN mkdir -p /root/.bloodpie/agent && cp /usr/local/lib/bloodpie/catalog.json /root/.bloodpie/agent/ \
  && ln -s /usr/local/lib/bloodpie/bloodpie /usr/local/bin/bloodpie \
  && ln -s /usr/local/lib/bloodpie/bloodpie /usr/local/bin/bloodpie-rpc \
  && ln -s /usr/local/lib/bloodpie/bloodpie-tui /usr/local/bin/bloodpie-tui \
  && ln -s /usr/local/lib/bloodpie/bloodpie-chord /usr/local/bin/bloodpie-chord

WORKDIR /workspace
ENTRYPOINT ["bloodpie"]
