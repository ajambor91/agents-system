"""Manifest-driven hierarchical console application."""

from __future__ import annotations

from dataclasses import replace
import logging
from pathlib import Path
from typing import Sequence

from lib.configuration import Configuration
from lib.modules_catalog import Command, Module, ModulesCatalog, ModulesFactory
from lib.unix_socket import SocketClient, SocketClientBuilder, SocketConfiguration
from lib.unix_socket.exceptions import UnixSocketConnectionException

from .exceptions import ApiError
from .models import ApiResult
from .services import ConsoleArgumentParser, FlagParser, ModuleDispatcher, RenderersFactory

LOGGER = logging.getLogger(__name__)


class AgentsSystemCLI:
    NOT_IMPLEMENTED = "not-implemented"

    renderers_factory: RenderersFactory | None = None
    dispatcher: ModuleDispatcher | None = None
    catalog: ModulesCatalog | None = None
    socket_client: SocketClient

    def __init__(self, configuration: Configuration) -> None:
        self.configuration = configuration
        self.__initialize()

    def runtime_available(self) -> bool:
        return self.socket_client.is_connected and self.socket_client.is_healthy()

    def run(self, arguments: Sequence[str]) -> ApiResult:
        LOGGER.debug('Starting application.run')
        mode = "human"
        try:
            options = ConsoleArgumentParser.parse(self.catalog, arguments)
            mode = options.mode
            remaining = options.remaining
            renderer = self.renderers_factory.create_renderer(mode)
            if not remaining:
                return self.renderers_factory.create_status_renderer(mode, renderer).prepend(renderer.root_help(self.catalog))
            module_name = remaining.pop(0)
            module = self._module(module_name)
            if not remaining:
                response = self.dispatcher.dispatch_help(module, module_name, [])
                return self.renderers_factory.create_help_renderer(mode, renderer).render(response)
            command = self._command(module, remaining.pop(0))
            if options.help_requested or not remaining:
                help_command = replace(command, exclusive_groups=[],
                                       flags=[replace(flag, required=False) for flag in command.flags])
                flags = FlagParser.parse(help_command, remaining)
                response = self.dispatcher.dispatch_help(module, command.method or command.name, flags)
                return self.renderers_factory.create_help_renderer(mode, renderer).render(response)
            if command.implementation_status == self.NOT_IMPLEMENTED:
                raise ApiError(f"Komenda {module.module_name} {command.name} nie jest jeszcze zaimplementowana", exit_code=1)
            return renderer.command_result(self.dispatcher.dispatch(module, command, FlagParser.parse(command, remaining)))
        except ApiError as exc:
            LOGGER.warning("Console request rejected: exit_code=%s", exc.exit_code)
            return self.renderers_factory.create_renderer(mode).error(str(exc), exc.exit_code)
        except KeyboardInterrupt:
            LOGGER.info("Console request interrupted by user")
            return self.renderers_factory.create_renderer(mode).error("przerwano przez użytkownika", 130)

    def _module(self, name: str) -> Module:
        module = self.catalog.modules.get(name) or self.catalog.modules_by_section.get(name)
        if module is None:
            raise ApiError(f"Nieznana sekcja: {name}")
        return module

    @staticmethod
    def _command(module: Module, name: str) -> Command:
        command = module.commands.get(name)
        if command is None:
            raise ApiError(f"Nieznana komenda w sekcji {module.module_name}: {name}")
        return command

    def __initialize(self) -> None:
        """Initialize the application, loading manifests and preparing the runtime."""
        LOGGER.debug('Starting application.__initialize')
        settings = type(self.configuration)
        socket_configuration = SocketConfiguration(
            socket_path=settings.SYSTEM_AGENT_RUNTIME_SOCKET,
            maximum_response_bytes=int(settings.MAX_MESSAGE_BYTES_BASE)
            * int(settings.MAX_MESSAGE_BYTES_MULTIPLIER),
            connect_timeout=10,
            request_timeout=30,
        )

        self.socket_client = SocketClientBuilder().create(socket_configuration).get()
        if self.socket_client.socket_exists():
            try:
                self.socket_client.connect()
            except UnixSocketConnectionException as exc:
                # The socket may disappear between the filesystem check and connect.
                if not isinstance(exc.__cause__, FileNotFoundError):
                    raise

        self.catalog = ModulesFactory.create_modules_from_json_file(Path(settings.MODULES_MANIFEST_PATH))
        LOGGER.info("Console initialized: modules=%s runtime_connected=%s", len(self.catalog.modules), self.socket_client.is_connected)
        self.dispatcher = ModuleDispatcher(self.configuration, self.socket_client, self.catalog)
        self.renderers_factory = RenderersFactory(self.configuration, self.runtime_available)
