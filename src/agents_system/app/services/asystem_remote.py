from __future__ import annotations

import logging
from typing import Any, TYPE_CHECKING
from .asystem import Asystem
if TYPE_CHECKING:
    from _runtime.app import RuntimeApiWrapper

from .modules_service import ModulesService
from ..exceptions.input_error import InputError
from shared.models.modules_list_data import ModulesListData
LOGGER = logging.getLogger(__name__)


class AsystemRemote(Asystem):
    LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

    _runtime_api_wrapper: RuntimeApiWrapper | None = None
    def __init__(self, modules_service: ModulesService, runtime_api_wrapper: RuntimeApiWrapper ):
        super().__init__(modules_service)
        self._runtime_api_wrapper = runtime_api_wrapper
  


    def exec(self, method_name: str, flags: dict[str,Any] = {},  module_name: str | None = None):
        LOGGER.debug('Starting asystem_remote.exec method_name=%s module_name=%s agent=%s dry_run=%s', method_name, module_name, (flags or {}).get('name'), (flags or {}).get('dry_run', False))
        module = self._module(module_name)
        action = getattr(module, 'execute', None)
        if not callable(action):
            raise Exception("Module does not have requested method")
        return action(method_name, flags, module_name)

    def help(self,module_name:str,method_name: str):
        LOGGER.debug('Starting asystem_remote.help module_name=%s method_name=%s', module_name, method_name)
        module = self._module(module_name)
        action = getattr(module, 'help', None)
        if not callable(action):
            raise Exception("Module does not have requested method")
        return action(method_name)
        
    def modules(self, installed: bool = False, running: bool = False) -> ModulesListData:
        LOGGER.debug('Starting asystem_remote.modules')
        if type(installed) is not bool or type(running) is not bool or installed == running:
            raise InputError("Wybierz dokładnie jedną flagę: --installed albo --running")
        if running:
            return self._runtime_api_wrapper.get_running_modules()
        return super().modules(installed=installed, running=running)

    def logging(self, level: Any) -> dict[str, str]:
        """Set the log level of the main runtime until its restart; AGENTS_MANAGER_LOG_LEVEL sets it for good."""
        name = level.strip().upper() if isinstance(level, str) else level
        if name not in self.LOG_LEVELS:
            raise InputError(f"Nieznany poziom logowania: {level}; wybierz: {', '.join(self.LOG_LEVELS)}")
        logging.getLogger().setLevel(name)
        return {"level": name, "message": f"Poziom logowania runtime: {name} (do jego restartu)"}

    def _module(self, module_name: str) -> Any:
        try:
            return self._runtime_api_wrapper.instance(module_name)
        except KeyError as exc:
            raise InputError(f"Moduł {module_name} nie działa w runtime") from exc
