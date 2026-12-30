# Two-stage Bloodpie documentation-lift eval images (EV-8, EV-10).
# Mirrors Pi `packages/evals/docker/Dockerfile` using Bloodpie's runtime layout:
# - Builder stages the compiled `bloodpie` binary plus documentation files.
# - `without_docs` removes README.md, GUIDE.md, CHANGELOG.md, EXTENSIONS.md,
#   docs/, and examples/ so the control container has no installed docs.
# - `with_docs` retains those documentation files.
# - Evaluator definitions (`evals/`) and scripts (`scripts/eval*`) are staged
#   root-only (0700/0600) so unprivileged sandbox UID/GID 65532 cannot read
#   judges or fixtures while prompting the model.
#
# Usage:
#   podman build --target without_docs -f scripts/eval.Containerfile -t bloodpie-eval-without-docs:local .
#   podman build --target with_docs    -f scripts/eval.Containerfile -t bloodpie-eval-with-docs:local .

FROM docker.io/library/fedora:45 AS base
WORKDIR /opt/bloodpie-eval
RUN mkdir -p /opt/bloodpie-eval/bin \
             /opt/bloodpie-eval/share/doc/bloodpie \
             /opt/bloodpie-eval/evaluator \
             /run/bloodpie-eval-secrets \
    && chmod 0700 /opt/bloodpie-eval/evaluator /run/bloodpie-eval-secrets

# Prebuilt binary copied from repository root (build with `blood build bloodpie.main -o bloodpie`).
COPY bloodpie /opt/bloodpie-eval/bin/bloodpie
COPY evals /opt/bloodpie-eval/evaluator/evals
COPY scripts/eval_acme_server.py /opt/bloodpie-eval/evaluator/eval_acme_server.py
RUN chmod 0755 /opt/bloodpie-eval/bin/bloodpie \
    && chmod -R go-rwx /opt/bloodpie-eval/evaluator

FROM base AS without_docs
ENV PI_EVAL_VARIANT=without_docs
RUN rm -rf \
      /opt/bloodpie-eval/share/doc/bloodpie/README.md \
      /opt/bloodpie-eval/share/doc/bloodpie/GUIDE.md \
      /opt/bloodpie-eval/share/doc/bloodpie/CHANGELOG.md \
      /opt/bloodpie-eval/share/doc/bloodpie/EXTENSIONS.md \
      /opt/bloodpie-eval/share/doc/bloodpie/docs \
      /opt/bloodpie-eval/share/doc/bloodpie/examples

FROM base AS with_docs
ENV PI_EVAL_VARIANT=with_docs
COPY README.md GUIDE.md CHANGELOG.md EXTENSIONS.md /opt/bloodpie-eval/share/doc/bloodpie/
COPY examples /opt/bloodpie-eval/share/doc/bloodpie/examples
RUN chmod -R a+rX /opt/bloodpie-eval/share/doc/bloodpie
