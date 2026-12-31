from __future__ import annotations

from lib.compose_loader import ComposeLoader, ComposeData
from collections.abc import Mapping
from pathlib import Path
from threading import Lock


class ComposeState:
    _instance: ComposeState | None = None
    _token = object()
    _lock = Lock()

    def __new__(
        cls,
        token: object,
        path: Path,
        variables: Mapping[str, str],
    ) -> ComposeState:

        if token is not cls._token:
            raise RuntimeError(
                "Cannot create instance from the outside"
            )

        if cls._instance is not None:
            raise RuntimeError(
                "ComposeState is singleton"
            )

        instance = super().__new__(cls)
        return instance

    def __init__(
        self,
        token: object,
        path: Path,
        variables: Mapping[str, str],
    ) -> None:
        self._path = path
        self._variables = variables
        self._compose_data = ComposeLoader.loadYaml(path, variables)

    @property
    def compose_data(self) -> ComposeData:
        return self._compose_data

    @property
    def path(self) -> Path:
        return self._path

    def refresh(self) -> None:
        """Reload the compose file; the previous data stays when loading fails."""
        with self._lock:
            self._compose_data = ComposeLoader.loadYaml(self._path, self._variables)

    @classmethod
    def createState(cls, path: Path, variables: Mapping[str, str]) -> ComposeState:
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls(cls._token, path, variables)

            return cls._instance