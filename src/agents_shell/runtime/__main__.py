#!/usr/bin/env python3
"""Composition root of the shell root runtime: `python -m agents_shell.runtime`.

Commands run as the user who sent them, so the process needs root to switch
users. It runs as root (agents-system-shell.service) and serves the whole
agents_shell application.
"""
from __future__ import annotations

from lib.ipc_gate import IpcGate
from lib.logging_config import configure_logging
from shared.get_config import get_config

from ..__main__ import get_main_app
from .runtime import RUNTIME_NAME, Runtime


def run() -> int:
    configure_logging("agents-system-shell-runtime")
    config = get_config()
    app = get_main_app(config)
    runtime = Runtime(configuration=config, app=app, gate=IpcGate.for_runtime(config, RUNTIME_NAME))
    runtime.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
