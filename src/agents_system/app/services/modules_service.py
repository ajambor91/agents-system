"""The modules command returns installed records or resident instances."""
from __future__ import annotations

from lib.configuration import Configuration
from .installed_modules import InstalledModulesReader


class ModulesService:
    def __init__(self, configuration: Configuration) -> None:
        self.installed_reader = InstalledModulesReader(configuration)
