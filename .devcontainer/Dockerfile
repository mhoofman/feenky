# Devcontainer runs as non-root user via "remoteUser": "vscode" in devcontainer.json
# trivy:ignore:AVD-DS-0002
FROM mcr.microsoft.com/devcontainers/python:3.12-bookworm

# Fast Python linter/formatter without polluting system Python site-packages
COPY --from=ghcr.io/astral-sh/ruff:latest /ruff /usr/local/bin/ruff

# Dev CLI tools (no Ruby needed — actionlint + shellcheck + jq cover YAML/bash/JSON checks)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        jq \
        shellcheck \
        python3-yaml \
    && rm -rf /var/lib/apt/lists/*

# Install actionlint for GitHub Actions workflow + embedded shellcheck validation
ARG ACTIONLINT_VERSION=1.7.12
RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "${arch}" in \
        amd64|arm64) ;; \
        *) echo "Unsupported architecture: ${arch}" >&2; exit 1 ;; \
    esac; \
    curl -fsSL "https://github.com/rhysd/actionlint/releases/download/v${ACTIONLINT_VERSION}/actionlint_${ACTIONLINT_VERSION}_linux_${arch}.tar.gz" \
        | tar -xz -C /usr/local/bin actionlint; \
    chmod +x /usr/local/bin/actionlint; \
    actionlint -version
