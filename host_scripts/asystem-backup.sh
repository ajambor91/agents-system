#!/usr/bin/env bash
set -euo pipefail
# Flags: --yes, --directory DIRECTORY, --verbose, -h/--help.
SCRIPT_PATH="$(readlink -f -- "${BASH_SOURCE[0]}")"
APPLICATION_ROOT="$(CDPATH= cd -- "$(dirname -- "$SCRIPT_PATH")/.." && pwd -P)"
ENTRYPOINT="$APPLICATION_ROOT/src/install/__main__.py"
if [[ ! -f "$ENTRYPOINT" ]]; then
    ENTRYPOINT="$APPLICATION_ROOT/install/src/__main__.py"
fi
exec python3 "$ENTRYPOINT" backup "$@"
