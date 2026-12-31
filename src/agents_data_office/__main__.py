#!/usr/bin/env python3
"""Data office entrypoint: factory for the console, and `init` for the installer.

usage: python3 -m agents_data_office init --directory DIRECTORY --account SERVICES_ACCOUNT
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "agents_data_office"

from .app.application import DataOfficeApplication
from .app.services.keys_service import KeysService
from lib.configuration import Configuration
from lib.logging_config import configure_logging
from lib.manifests_loader import ManifestsLoader
from lib.office import DATA_OFFICE, OfficeError, OfficeFiles
from manifests import ManifestValidator

MODULE_NAME = "agents_data_office"


def get_main_app(configuration: Configuration) -> DataOfficeApplication:
    """Build the application; agents_system_cli runs this module in its own process."""
    configure_logging("agents-data-office")
    manifests = ManifestsLoader.load_manifest(
        f"{type(configuration).MODULES_DIR}/{MODULE_NAME}/resources/{MODULE_NAME}.module.json")
    if ManifestValidator.validate(manifests):
        return DataOfficeApplication(configuration, manifests)
    raise SystemExit(1)


def main(arguments: list[str]) -> int:
    """The installer names the directory itself: the installed configuration may be another one."""
    parser = argparse.ArgumentParser(prog="agents_data_office", description="Create the data office.")
    parser.add_argument("command", choices=["init"])
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--account", required=True, help="account of the process that signs for the agents")
    options = parser.parse_args(arguments)
    try:
        created = KeysService(OfficeFiles(options.directory, DATA_OFFICE), options.account).init()["created"]
    except (OfficeError, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"data office: {options.directory}: {', '.join(created) or 'nothing new'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
