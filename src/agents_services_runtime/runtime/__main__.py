#!/usr/bin/env python3
"""Composition root of the services runtime: `python -m agents_services_runtime.runtime`."""
from __future__ import annotations

from lib.ipc_gate import IpcGate
from lib.logging_config import configure_logging
from lib.office import OfficeFiles
from shared.get_config import get_config

from ..__main__ import get_main_app
from .runtime import RUNTIME_NAME, Runtime


def run() -> int:
    configure_logging("agents-services-runtime")
    config = get_config()
    # No attesting accounts: what is signed here carries the agent's name, so
    # nobody may speak for others, not even the main runtime.
    gate = IpcGate(RUNTIME_NAME, OfficeFiles(type(config).IPC_OFFICE_DIR))
    Runtime(configuration=config, app=get_main_app(config), gate=gate).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
