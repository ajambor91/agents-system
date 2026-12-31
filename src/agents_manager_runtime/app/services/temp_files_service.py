"""Working copies of agent files, kept in memory during an installation."""
from __future__ import annotations

from pathlib import Path
import shutil

from lib.configuration import Configuration


class TempFilesService:
    _TEMP_DIR: str = "/dev/shm/agents-system"

    _configuration: Configuration

    def __init__(self, configuration: Configuration):
        self._configuration = configuration

    def get_temp_path(self, agent_name: str) -> Path | None:
        """The working copy an installation left behind, or None."""
        path = Path(self._TEMP_DIR) / agent_name
        return path if path.is_dir() else None

    def create_temp_dir(self, agent_name: str) -> Path:
        path = Path(self._TEMP_DIR) / agent_name
        if path.is_dir():
            shutil.rmtree(path)
        path.mkdir(parents=True)
        return path
