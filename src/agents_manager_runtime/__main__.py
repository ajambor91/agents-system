#!/usr/bin/env python3
"""Composition root of the root-owned Agents Manager runtime."""

from __future__ import annotations

from lib.ipc_gate import IpcGate
from shared.get_config import get_config

from .app import Application
from .runtime.runtime import Runtime


def run() -> int:
    configuration = get_config()
    gate = IpcGate.for_runtime(configuration, "agents_manager_runtime")
    Runtime(configuration=configuration, app=Application(configuration), gate=gate).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
