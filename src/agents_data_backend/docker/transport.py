from __future__ import annotations

from typing import ClassVar

from lib.configuration import Configuration


class Transport:
    """Hands the application Configuration to the Docker layer without passing it through every class."""

    _configuration: ClassVar[Configuration | None] = None

    def __new__(cls, *args, **kwargs):
        raise TypeError("Transport is a static holder, use Transport.set_configuration()")

    @classmethod
    def set_configuration(cls, configuration: Configuration) -> None:
        cls._configuration = configuration

    @classmethod
    def get_configuration(cls) -> Configuration:
        if cls._configuration is None:
            raise RuntimeError("Transport configuration not set")
        return cls._configuration

    @classmethod
    def compose_variables(cls) -> dict[str, str]:
        """Every value of the Configuration, for ${NAME} in the Compose file."""
        settings = type(cls.get_configuration())
        return {name: str(getattr(settings, name)) for name in settings.schema()}
