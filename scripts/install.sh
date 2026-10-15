#!/usr/bin/env bash
set -euo pipefail
cd /workspace/extraction-workflows
export UV_CACHE_DIR="${UV_CACHE_DIR:-/tmp/fliptype-uv-cache}"
uv sync --frozen
.venv/bin/python -m scripts.init_local
# Use the machine's configured CA trust for verified downloads in Docker builds.
BUILDX_CONFIG="${BUILDX_CONFIG:-/tmp/fliptype-buildx}" docker build \
  --secret "id=build_ca,src=${SSL_CERT_FILE:-/etc/ssl/certs/ca-certificates.crt}" \
  -t fliptype-workflow-engine:local .
BUILDX_CONFIG="${BUILDX_CONFIG:-/tmp/fliptype-buildx}" docker build \
  --secret "id=build_ca,src=${SSL_CERT_FILE:-/etc/ssl/certs/ca-certificates.crt}" \
  -t fliptype-workflow-admin:local ./admin-ui
docker compose up -d --no-build
