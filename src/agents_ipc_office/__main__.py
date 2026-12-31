#!/usr/bin/env python3
"""IPC office entrypoint: factory for the console, and `init` for the installer.

usage: python3 -m agents_ipc_office init --directory DIRECTORY --account SYSTEM_USER
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "agents_ipc_office"

from .app.application import IpcOfficeApplication
from .app.services import AppService, OfficeService
from lib.configuration import Configuration
from lib.logging_config import configure_logging
from lib.manifests_loader import ManifestsLoader
from manifests import ManifestValidator

MODULE_NAME = "agents_ipc_office"


def get_main_app(configuration: Configuration) -> IpcOfficeApplication:
    """Build the application; agents_system_cli runs this module in its own process."""
    configure_logging("agents-ipc-office")
    manifests = ManifestsLoader.load_manifest(
        f"{type(configuration).MODULES_DIR}/{MODULE_NAME}/resources/{MODULE_NAME}.module.json")
    if ManifestValidator.validate(manifests):
        return IpcOfficeApplication(configuration, manifests)
    raise SystemExit(1)


def main(arguments: list[str]) -> int:
    """The installer names the directory itself: the installed configuration may be another one."""
    parser = argparse.ArgumentParser(prog="agents_ipc_office", description="Create the IPC office.")
    parser.add_argument("command", choices=["init"])
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--account", required=True, help="account of the shared runtime")
    options = parser.parse_args(arguments)
    result = AppService(OfficeService(options.directory), options.account).exec("init")
    print(result["message"], file=sys.stdout if result["status"] else sys.stderr)
    return 0 if result["status"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
