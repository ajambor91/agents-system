#!/usr/bin/env bash
set -euo pipefail
# Flags: --yes, --release NUMBER, --verbose, -h/--help.
SCRIPT_PATH="$(readlink -f -- "${BASH_SOURCE[0]}")"
INSTALL_ROOT="$(CDPATH= cd -- "$(dirname -- "$SCRIPT_PATH")" && pwd -P)"
exec python3 "$INSTALL_ROOT/src/__main__.py" deploy "$@"
