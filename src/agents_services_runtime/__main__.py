#!/usr/bin/env python3
"""Services runtime entrypoint: factory of the application; the process is `python -m agents_services_runtime.runtime`."""
from __future__ import annotations

from lib.configuration import Configuration
from lib.logging_config import configure_logging
from lib.manifests_loader import ManifestsLoader
from manifests import ManifestValidator

from .app.application import ServicesApplication

MODULE_NAME = "agents_services_runtime"


def get_main_app(configuration: Configuration) -> ServicesApplication:
    configure_logging("agents-services")
    manifests = ManifestsLoader.load_manifest(
        f"{type(configuration).MODULES_DIR}/{MODULE_NAME}/resources/{MODULE_NAME}.module.json")
    if ManifestValidator.validate(manifests):
        return ServicesApplication(configuration, manifests)
    raise SystemExit(1)
