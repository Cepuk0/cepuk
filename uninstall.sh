#!/usr/bin/env bash
# Removes Cepuk from this computer (Linux and macOS). Everything is asked and done by
# uninstall_runtime.py, which needs no running server: a broken Cepuk can be removed as well.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

system_language() {
  local name="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}"
  if [[ "$(uname -s)" == "Darwin" ]]; then
    name="$(defaults read -g AppleLocale 2>/dev/null || echo "$name")"
  fi
  echo "${name:0:2}"
}

# say ENGLISH GERMAN RUSSIAN
say() {
  case "$(system_language)" in
    de) echo "$2" ;;
    ru) echo "$3" ;;
    *) echo "$1" ;;
  esac
}

# The python3 of a Mac can be an empty shell that only asks for Apple's developer tools.
works() { "$1" -c "" >/dev/null 2>&1; }

PYTHON=".venv/bin/python"
if ! works "$PYTHON"; then
  # An installation that was refused or never finished leaves neither a Python nor data.
  if [[ ! -d Cepuk ]]; then
    say "Cepuk is not installed here, there is nothing to remove. You can simply delete this folder." \
        "Cepuk ist hier nicht installiert, es gibt nichts zu entfernen. Du kannst diesen Ordner einfach löschen." \
        "Cepuk здесь не установлен, удалять нечего. Эту папку можно просто выбросить в корзину."
    exit 0
  fi
  PYTHON="python3"
  if ! works "$PYTHON"; then
    say "Cepuk's own Python is missing. Please run  bash install.sh  first, it repairs Cepuk, and then remove it." \
        "Das Python von Cepuk fehlt. Bitte zuerst  bash install.sh  starten, das repariert Cepuk, und dann entfernen." \
        "Не хватает Python, с которым работает Cepuk. Сначала запустите  bash install.sh  — он починит Cepuk, — а потом удаляйте." >&2
    exit 1
  fi
fi

# One line, read before the start: this file is among those that go.
exec "$PYTHON" -B uninstall_runtime.py "$@"
