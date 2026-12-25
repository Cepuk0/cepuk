#!/usr/bin/env bash
# Starts Cepuk in the background. The address and the port: config/cepuk.yaml.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec .venv/bin/python cepuk_service_runtime.py start
