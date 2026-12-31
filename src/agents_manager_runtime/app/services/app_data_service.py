import shutil

from lib.configuration import Configuration
from pathlib import Path
from lib.json_loader import JsonLoader
from typing import Any
from ..exceptions import AgentDataNotExists


class AppDataService:
    """Files of the installed agents and their registry.

    The registry is replaced atomically, so it can be read at any time. Its
    writers run one at a time: see ActivityService.change.
    """

    _configuration: Configuration

    def __init__(self, configuration: Configuration):
        self._configuration = configuration


    def is_agent_exists(self, agent_name: str) -> bool:
        """An unreadable registry is an error, not a missing agent."""
        return bool(self._registry().get(agent_name))

    def get_agents_path(self, agent_name: str) -> str:
        path = self._registry().get(agent_name)
        if not path:
            raise AgentDataNotExists(f"Agent {agent_name} nie jest zainstalowany")
        return path

    def add_agent_data(self, agent_name: str, agent_path: Path) -> bool:
        registry = self._registry()
        if registry.get(agent_name):
            raise FileExistsError(f"Agent {agent_name} jest już zainstalowany")
        return self._save_registry({**registry, agent_name: str(agent_path)})

    def clean_agent_data(self, agent_name: str) -> bool:
        """Remove the entry if there is one."""
        try:
            return self.remove_agent_data(agent_name)
        except AgentDataNotExists:
            return True

    def remove_agent_data(self, agent_name: str) -> bool:
        registry = self._registry()
        if not registry.pop(agent_name, None):
            raise AgentDataNotExists(f"Agent {agent_name} nie jest zainstalowany")
        return self._save_registry(registry)

    def _registry_path(self) -> Path:
        return Path(type(self._configuration).INSTALLED_AGENTS_LIST_PATH)

    def _registry(self) -> dict[str, str]:
        """Installed agents: name -> directory of the installed copy; empty before the first installation."""
        try:
            registry = JsonLoader.load(self._registry_path())
        except FileNotFoundError:
            return {}
        if not isinstance(registry, dict):
            raise ValueError(f"Rejestr agentów nie jest obiektem JSON: {self._registry_path()}")
        return registry

    def _save_registry(self, registry: dict[str, str]) -> bool:
        return JsonLoader.save_file(registry, self._registry_path())

    def get_agent_data(self, dir_path: str) -> dict[str, Any]:
        path: Path = Path(f"{dir_path}/{type(self._configuration).AGENT_CONFIG_FILE}")
        return JsonLoader.getJsonFileContent(path)

    
    def create_source_path(self, agent_source) -> Path:
        agent_source = Path(agent_source)
        return agent_source

    def create_target_path(self, agent_name: str) -> Path:
        agent_target = self.get_target_path(agent_name)
        if agent_target.is_dir():
            raise Exception("Agent exists")
        agent_target.mkdir(parents=True, exist_ok=True)
        return agent_target


    def get_target_path(self, agent_name: str) -> Path:
        """APP_DATA_DIR/<agent>, where the installed copy of the agent lives."""
        return Path(f"{type(self._configuration).APP_DATA_DIR}/{agent_name}")

    def get_source_path(self, path: str) -> Path:
        agent_source = Path(path)
        if agent_source.is_dir():
            return agent_source
        raise  Exception("Source path does not exist")

    def copy_agents_files(
        self,
        temp_path: Path,
        target_path: Path
    ) -> bool:
        shutil.copytree(temp_path, target_path, dirs_exist_ok=True)
        return True



    def remove_data(self, path: Path) -> bool:
 
        if path and path.is_dir():
            shutil.rmtree(path)
        return True
