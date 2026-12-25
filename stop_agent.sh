#!/usr/bin/env bash
# Stops this Cepuk, and only it: Ollama and everything else keep running.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec .venv/bin/python cepuk_service_runtime.py stop
