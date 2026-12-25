#!/usr/bin/env bash
# Installs Cepuk on Linux and macOS:  bash install.sh
#
# This file only gives the folder a Python of its own (.python and .venv, nothing outside) and
# starts install_script_runtime.py, which does everything else. The computer is checked first by
# install_requirements_runtime.py; an engine for the model, Ollama, is installed when it is missing.
# Options: --try-anyway (a computer that is too weak), --no-browser, --language ru|de|en.
# CEPUK_PYTHON=/path/to/python3 uses that Python (3.12 or newer) instead of downloading one.
set -euo pipefail

cd "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

UV_VERSION="0.13.13"
UV_SITE="https://github.com/astral-sh/uv/releases/download/${UV_VERSION}"
PYTHON_VERSION="3.12"
VENV_PYTHON=".venv/bin/python"
MADE_VENV=""
WORK=""

system_language() {
  local name="${LC_ALL:-${LC_MESSAGES:-${LANG:-}}}"
  if [[ "$(uname -s)" == "Darwin" ]]; then
    name="$(defaults read -g AppleLocale 2>/dev/null || echo "$name")"
  fi
  echo "${name:0:2}"
}

LANGUAGE="$(system_language)"

# say ENGLISH GERMAN RUSSIAN
say() {
  case "$LANGUAGE" in
    de) echo "$2" ;;
    ru) echo "$3" ;;
    *) echo "$1" ;;
  esac
}

# A terminal stays in its folder when that folder is thrown away, and a new one is not noticed.
case "$PWD/" in
  */.Trash/* | */Trash/files/*)
    say "This window is still in the old Cepuk folder, which is in the trash. Type  bash  and a space, drag install.sh from the new folder into this window and press Enter." \
        "Dieses Fenster steht noch im alten Cepuk-Ordner, und der liegt im Papierkorb. Tippe  bash  und ein Leerzeichen, zieh install.sh aus dem neuen Ordner in dieses Fenster und drücke Enter." \
        "Это окно всё ещё в старой папке Cepuk, а она в корзине. Напечатайте  bash  и пробел, перетащите в это окно install.sh из новой папки и нажмите Enter." >&2
    exit 1 ;;
esac

cleanup() {
  if [[ -n "$WORK" ]]; then rm -rf "$WORK"; fi
}
trap cleanup EXIT

# On a Mac an open Finder window or Spotlight can add a file to a folder that is just being deleted,
# and rm stops with "Directory not empty". Another try takes that file along.
remove() { # PATH...
  local try
  for try in 1 2 3 4 5; do
    if rm -rf "$@" 2>/dev/null; then return 0; fi
    sleep 1
  done
  rm -rf "$@" || true
}

download() { # URL FILE
  if command -v curl >/dev/null 2>&1; then
    curl --fail --location --silent --show-error --retry 3 --output "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then
    wget --quiet --tries=3 --output-document="$2" "$1"
  else
    say "curl or wget is needed to download Python." \
        "Zum Laden von Python wird curl oder wget gebraucht." \
        "Чтобы скачать Python, нужен curl или wget." >&2
    return 1
  fi
}

sha256() { # FILE
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi |
    cut -d ' ' -f 1
}

# The tool that brings Python, for this very system: "TARGET SHA256", nothing when there is none.
uv_build() {
  local system machine
  system="$(uname -s)"
  machine="$(uname -m)"
  # A terminal under Rosetta calls an Apple processor "x86_64".
  if [[ "$system" == "Darwin" && "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" == "1" ]]; then
    machine="arm64"
  fi
  case "$system-$machine" in
    Linux-x86_64)
      echo "x86_64-unknown-linux-gnu f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9" ;;
    Linux-aarch64 | Linux-arm64)
      echo "aarch64-unknown-linux-gnu 0fde2c32458c8679c6abfd391a99a3c313527d777859ac2331aa9882bff0aa9e" ;;
    Darwin-arm64)
      echo "aarch64-apple-darwin 9e859ab62a9ad9a37ad8f33bb6982fd1529f1d6cd166355b77eb30fec703a5e5" ;;
    Darwin-x86_64)
      echo "x86_64-apple-darwin 3d03adbdd9f943190a6cc21042396d084f5389a2f2fdeea947616ed8f39d90f5" ;;
  esac
}

works() { # PYTHON: does it start, is it new enough
  "$1" -c 'import sys; raise SystemExit(sys.version_info < (3, 12))' >/dev/null 2>&1
}

has_pip() { "$1" -m pip --version >/dev/null 2>&1; }

make_venv_with_uv() {
  local target sum
  read -r target sum <<<"$(uv_build)" || true
  if [[ -z "$target" ]]; then return 1; fi
  WORK="$(mktemp -d)"
  download "${UV_SITE}/uv-${target}.tar.gz" "$WORK/uv.tar.gz" || return 1
  if [[ "$(sha256 "$WORK/uv.tar.gz")" != "$sum" ]]; then
    say "The downloaded file is damaged." "Die geladene Datei ist beschädigt." \
        "Скачанный файл повреждён." >&2
    return 1
  fi
  tar -xzf "$WORK/uv.tar.gz" -C "$WORK" || return 1
  UV_PYTHON_INSTALL_DIR="$PWD/.python" UV_PYTHON_PREFERENCE=only-managed UV_NO_CONFIG=1 \
    UV_CACHE_DIR="$WORK/cache" UV_PYTHON_INSTALL_BIN=0 \
    "$WORK/uv-${target}/uv" venv --quiet --python "$PYTHON_VERSION" --seed .venv
}

make_venv_with() { # PYTHON
  works "$1" && "$1" -m venv .venv >/dev/null 2>&1
}

if ! { works "$VENV_PYTHON" && has_pip "$VENV_PYTHON"; }; then
  say "Preparing Python for Cepuk, inside this folder…" \
      "Python für Cepuk wird vorbereitet, in diesem Ordner…" \
      "Готовлю Python для Cepuk, внутри этой папки…"
  remove .venv
  MADE_VENV="yes"
  if [[ -n "${CEPUK_PYTHON:-}" ]]; then
    make_venv_with "$CEPUK_PYTHON" || true
  else
    make_venv_with_uv || { remove .venv; make_venv_with python3; } || true
  fi
  if ! { works "$VENV_PYTHON" && has_pip "$VENV_PYTHON"; }; then
    remove .venv .python
    say "Python could not be prepared. Is the computer online? Then please start the installation again." \
        "Python konnte nicht vorbereitet werden. Ist der Computer online? Dann bitte die Installation noch einmal starten." \
        "Не получилось подготовить Python. Компьютер в сети? Тогда запустите установку ещё раз." >&2
    exit 1
  fi
  cleanup
  WORK=""
fi

code=0
"$VENV_PYTHON" install_script_runtime.py "$@" || code=$?
# 3: this computer is not suitable. Then nothing of the attempt stays behind.
if [[ "$code" == 3 && -n "$MADE_VENV" ]]; then remove .venv .python __pycache__; fi
exit "$code"
