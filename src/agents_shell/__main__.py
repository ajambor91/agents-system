#!/usr/bin/env python3
"""Agents shell entrypoint: runtime/CLI factory and a JSON describe command."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "agents_shell"


from .app.application import ShellApplication
from lib.configuration import Configuration
from lib.manifests_loader import ManifestsLoader
from manifests import ManifestValidator
from lib.logging_config import configure_logging


LOGGER = logging.getLogger(__name__)

MODULE_NAME = "agents_shell"


def get_main_app(configuration: Configuration) -> ShellApplication:
    """Build the application for the runtime, or when agents_system_cli runs the module without it."""
    configure_logging("agents-shell")
    path = f"{type(configuration).MODULES_DIR}/{MODULE_NAME}/resources/{MODULE_NAME}.module.json"

    manifests = ManifestsLoader.load_manifest(path)
    if ManifestValidator.validate(manifests):
        return ShellApplication(configuration, manifests)
    raise SystemExit()


class Application:
    def describe(self) -> dict[str, str]:
        LOGGER.debug("Starting __main__.describe")
        return {
            "application": MODULE_NAME,
            "status": "implemented",
            "role": "shared-shell-runtime",
            "runtime": "python -m agents_shell.runtime",
        }


def main() -> int:
    LOGGER.debug("Starting __main__.main")
    configure_logging("agents-shell")
    print(json.dumps(Application().describe(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
