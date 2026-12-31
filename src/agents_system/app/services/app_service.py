from __future__ import annotations

import logging
from .asystem import Asystem
from .asystem_remote import AsystemRemote
from typing import TYPE_CHECKING, Any
from dataclasses import asdict
from shared.models.modules_list_data import ModulesListData
if TYPE_CHECKING:
    from _runtime.app import RuntimeApiWrapper
from lib.configuration import Configuration
from .modules_service import ModulesService
from ..exceptions import InputError

LOGGER = logging.getLogger(__name__)


class AppService:
    """Commands of agents_system.module.json; everything else goes to the named module."""

    OWN_NAMES = ("agents_system", "system")
    # Only these methods are commands: the name comes from the caller.
    COMMANDS = ("modules", "logging")

    _asysten: Asystem
    def __init__(self, configuration: Configuration, runtime_api: RuntimeApiWrapper = None):
        module_service = ModulesService(configuration)
        if runtime_api is not None:
            self._asysten = AsystemRemote(
                modules_service=module_service,
                runtime_api_wrapper=runtime_api)
        else:
            self._asysten = Asystem(modules_service=module_service)

    def execute(self, method_name: str, flags: dict[str, Any] | None = None, module_name: str | None = None):
        """Run a command of this module, or pass it to the module it belongs to."""
        LOGGER.info('Starting app_service.execute method_name=%s module_name=%s', method_name, module_name)
        if module_name and module_name not in self.OWN_NAMES:
            return self._asysten.exec(method_name, flags, module_name)
        if method_name not in self.COMMANDS:
            raise InputError(f"Moduł {self.OWN_NAMES[0]} nie ma metody {method_name}")
        return getattr(self, method_name)(flags or {})

    def modules(self, flags: dict[str, Any]) -> dict[str, Any]:
        installed, running = flags.get('installed'), flags.get('running')
        if type(installed) is not bool or type(running) is not bool or installed == running:
            raise InputError(f"Wybierz dokładnie jedną flagę: --installed albo --running; wybrano installed: {installed} oraz running: {running}")

        modules: ModulesListData = self._asysten.modules(installed=installed, running=running)
        mode = "installed" if installed else "running"
        title = "Installed modules" if installed else "Running modules"
        names = [f"  {module.module_name}" for module in modules.modules.values()]
        message = title + ":\n" + ("\n".join(names) if names else "  (empty)")
        return {"mode": mode, "modules": asdict(modules)['modules'], "message": message}

    def logging(self, flags: dict[str, Any]) -> dict[str, str]:
        return self._asysten.logging(flags.get('level'))

    def help(self, module_name: str, method_name: str) -> dict[str, Any]:
        return self._asysten.help(module_name, method_name)
