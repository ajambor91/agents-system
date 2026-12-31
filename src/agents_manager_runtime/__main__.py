#!/usr/bin/env python3
"""Composition root of the root-owned Agents Manager runtime."""

from __future__ import annotations

from shared.get_config import get_config

from .app import Application
from .runtime.runtime import Runtime


def run() -> int:
    configuration = get_config()
    Runtime(configuration=configuration, app=Application(configuration)).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
