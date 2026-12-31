"""Route commands through Agents System over IPC or the selected module locally."""

import logging

from typing import Any
from lib.modules_catalog import ModulesCatalog, Module, Command, Flag
from lib.configuration import Configuration
from lib.runtime import LOCAL_RUNTIME, MAIN_RUNTIME, RUNTIME_SOCKET_VARIABLES
from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.exceptions.connection import UnixSocketConnectionException
from ..exceptions import ApiError
from .module_loader import ModuleLoader

LOGGER = logging.getLogger(__name__)


class ModuleDispatcher:
    def __init__(self, configuration: Configuration, socket: SocketClient, catalog: ModulesCatalog) -> None:
        self.configuration = configuration
        self.loader = ModuleLoader(configuration)
        self.socket = socket
        self.catalog = catalog

    def runtime_available(self) -> bool:
        return self.socket.is_connected and self.socket.is_healthy()

    def dispatch(self, section: Module, command: Command, arguments: list[Flag]) -> Any:
        LOGGER.debug('Starting module_dispatcher.dispatch')
        return self._invoke(section, "execute", {
            "module_name": section.module_name,
            "method_name": command.method or command.name,
            "flags": {flag.name: flag.value for flag in arguments},
        }, timeout=getattr(command, "timeout_seconds", None))

    def dispatch_help(self, section: Module, method_name: str, arguments: list[Flag]) -> Any:
        LOGGER.debug('Starting module_dispatcher.dispatch_help method_name=%s', method_name)
        return self._invoke(section, "help", {
            "module_name": section.module_name,
            "method_name": method_name,
            "flags": {flag.name: flag.value for flag in arguments},
        })

    def _invoke(self, section: Module, method: str, arguments: dict[str, Any], timeout: float | None = None) -> Any:
        """timeout: the command's timeout_seconds; None keeps the socket's request_timeout."""
        target = "agents_system"
        LOGGER.debug("Invoking module command: module=%s method=%s", section.module_name, method)
        try:
            runtime_name = self._module_runtime(section)
            if runtime_name == LOCAL_RUNTIME:
                pass  # below: in this process, with the rights of whoever typed the command
            elif runtime_name is not None:
                response = self._send_to_module_runtime(runtime_name, method, arguments, timeout)
                if response is not None:
                    if not response.successful:
                        raise ApiError(f"Błąd {section.module_name}.{method}: {response.error}", exit_code=1)
                    return response.result
            elif self.runtime_available():
                LOGGER.debug("Routing command through runtime: module=%s method=%s", section.module_name, method)
                timeout_kwargs = {"timeout": timeout} if timeout is not None else {}
                response = self.socket.send("agents_system", method, kwargs=arguments, **timeout_kwargs)
                if not response.successful:
                    raise ApiError(f"Błąd agents-system.{method}: {response.error}", exit_code=1)
                return response.result
            LOGGER.debug("Routing command locally: module=%s method=%s", section.module_name, method)
            target = section.module_name
            action = getattr(self.loader.load(section), method, None)
            if not callable(action):
                raise ApiError(f"Moduł {target} nie udostępnia metody {method}", exit_code=1)
            local_kwargs = {"method_name": arguments["method_name"], "flags": arguments["flags"]}

            return action(**local_kwargs)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(f"Błąd {target}.{method}: {exc}", exit_code=getattr(exc, "exit_code", 1)) from exc

    @staticmethod
    def _module_runtime(section: Module) -> str | None:
        """Runtime of a module that does not run in main, e.g. agents_data_backend or local."""
        runtimes = getattr(section, "runtime", None)
        if not isinstance(runtimes, list) or not runtimes or MAIN_RUNTIME in runtimes:
            return None
        return runtimes[0]

    def _send_to_module_runtime(self, runtime_name: str, method: str, arguments: dict[str, Any], timeout: float | None) -> Any:
        """Send execute/help to the module's own runtime.

        Returns None, before anything is sent, when that runtime's socket is
        missing or refuses connections; the caller then runs the module locally.
        """
        variable = RUNTIME_SOCKET_VARIABLES.get(runtime_name)
        if variable is None:
            raise ApiError(f"Nieznany runtime modułu: {runtime_name}", exit_code=1)
        settings = type(self.configuration)
        client = SocketClientBuilder().create(SocketConfiguration(
            socket_path=getattr(settings, variable),
            maximum_response_bytes=int(settings.MAX_MESSAGE_BYTES_BASE) * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER),
            connect_timeout=10,
            request_timeout=30,
        )).get()
        if not client.socket_exists():
            LOGGER.info("Module runtime socket missing, running locally: runtime=%s", runtime_name)
            return None
        try:
            client.connect()
        except UnixSocketConnectionException as exc:
            if isinstance(exc.__cause__, (FileNotFoundError, ConnectionRefusedError)):
                LOGGER.info("Module runtime not listening, running locally: runtime=%s", runtime_name)
                return None
            raise
        try:
            LOGGER.debug("Routing command through module runtime: runtime=%s method=%s", runtime_name, method)
            timeout_kwargs = {"timeout": timeout} if timeout is not None else {}
            return client.send(method=method, kwargs=arguments, **timeout_kwargs)
        finally:
            client.close()
