#!/usr/bin/env bash
# Removes Cepuk from this computer (Linux and macOS). Everything is asked and done by
# uninstall_runtime.py, which needs no running server: a broken Cepuk can be removed as well.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

PYTHON=".venv/bin/python"
[[ -x "$PYTHON" ]] || PYTHON="python3"

# One line, read before the start: this file is among those that go.
exec "$PYTHON" -B uninstall_runtime.py "$@"
