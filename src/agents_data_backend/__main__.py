#!/usr/bin/env python3
"""Agent data backend entrypoint: runtime/CLI factory and a JSON describe command."""

from __future__ import annotations

import logging

import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "agents_data_backend"


from .app.application import DataBackendApplication
from lib.configuration import Configuration
from lib.manifests_loader import ManifestsLoader
from manifests import ManifestValidator
from lib.logging_config import configure_logging


LOGGER = logging.getLogger(__name__)

MODULE_NAME = 'agents_data_backend'


def get_main_app(configuration: Configuration) -> DataBackendApplication:
    """Build the application when agents_system_cli runs the module without the runtime."""
    configure_logging("agents-data-backend")
    path = f"{type(configuration).MODULES_DIR}/{MODULE_NAME}/resources/{MODULE_NAME}.module.json"

    manifests = ManifestsLoader.load_manifest(path)
    if ManifestValidator.validate(manifests):
        return DataBackendApplication(configuration, manifests)
    raise SystemExit()


class Application:
    def describe(self) -> dict[str, str]:
        LOGGER.debug('Starting __main__.describe')
        return {
            "application": "agents_data_backend",
            "status": "implemented",
            "role": "persistent-data-backend",
            "migration_plan": "docs/archive/COMMUNICATION_STACK_MERGE.md",
        }


def main() -> int:
    LOGGER.debug('Starting __main__.main')
    configure_logging("agents-data-backend")
    print(json.dumps(Application().describe(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
