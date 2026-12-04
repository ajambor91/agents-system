#!/usr/bin/env python3
"""Composition root of the Docker root runtime: `python -m agents_data_backend.runtime`.

Docker needs root, while the shared runtime runs as the system user. This
process runs as root (agents-system-docker.service) and serves Application;
the Docker management itself stays in agents_data_backend/docker.
"""
from __future__ import annotations

from lib.logging_config import configure_logging
from shared.get_config import get_config

from .app import Application
from .runtime.runtime import Runtime


def run() -> int:
    configure_logging("agents-system-docker-runtime")
    config = get_config()
    app = Application(config)
    runtime = Runtime(configuration=config, app=app)
    runtime.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
