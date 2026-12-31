from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from ..enums import AgentStatus


class Agent:
    """An agent definition: a validated config.json and the paths of one operation on it."""

    # The name becomes a Linux account, a home directory, a data directory and a file in sudoers.d.
    ACCOUNT_NAME = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
    STATUS: AgentStatus
    _DEFAULT_HOME_PARENT = "/home"
    _MANIFEST_KIND: str = "agent-config"
    _SCHEMA_VERSION: int = 1
    # With "shell_access": true and no "shell" in config.json the agent gets the configured
    # agents-shell (AGENTS_SHELL_PATH); without the grant it gets no shell at all.
    _DEFAULT_SHELL: str | None = None
    _REQUIRED_FIELDS: list[str] = [
        "schema_version", 
        "kind", 
        "name", 
        "user", 
        "model"
    ]
    _agent_name: str
    _agent_source_dir: str
    _agent_source_dir_path: Path | None = None
    _temp_path: Path | None = None
    _target_path: Path | None = None
    _lib_path: Path | None = None
    _home_path: Path | None = None
    _model: str
    _agent_home: str
    _agent_group: str
    _shell: str | None
    _tools: dict[str, Any] = {}
    _shell_access: bool = False

    def __new__(cls, *args, **kwargs):
        raise TypeError("Cannot create agent use Agent.create().")

    def __init__(self, source_dir: str,data: str):
        self.STATUS = AgentStatus.INSTALLING_INITIALIZED
        self._validate(data)
        self.STATUS = AgentStatus.INSTALLING_VALIDATED
        self._assign_fields(source_dir, data)
        self.STATUS = AgentStatus.INSTALLING_ASSIGNED

        
    @classmethod
    def create(cls, source_dir: str, data: dict[str, Any]) -> "Agent":
        # Past __new__ without a flag on the class: requests create agents in several threads.
        instance = object.__new__(cls)
        instance.__init__(source_dir, data)
        return instance

    def _validate(self, data: dict[str, Any]) -> bool:
        if not isinstance(data, dict):
            raise ValueError("Config must be a JSON object")
        for field in self._REQUIRED_FIELDS:
            if not data.get(field):
                raise ValueError(f"Config does not contain all required fields! Field: {field}")
        if data["schema_version"] != self._SCHEMA_VERSION or data["kind"] != self._MANIFEST_KIND:
            raise ValueError(f"Config must be {self._MANIFEST_KIND} in schema version {self._SCHEMA_VERSION}")
        if not isinstance(data["name"], str) or not self.ACCOUNT_NAME.fullmatch(data["name"]):
            raise ValueError(f"Agent name must be a valid Linux account name: {data['name']!r}")
        home = data.get("home")
        if home and (not isinstance(home, str) or not Path(home).is_absolute() or ".." in Path(home).parts):
            raise ValueError(f"Agent home must be an absolute path without '..': {home!r}")
        if not isinstance(data.get("shell_access", False), bool):
            raise ValueError(f"Agent shell_access must be true or false: {data['shell_access']!r}")
        return True

    def update_status(self, status: AgentStatus) -> None:
        self.STATUS = status

    def get_status(self) -> AgentStatus:
        return self.STATUS

    def set_lib_path(self):
        if self.STATUS != AgentStatus.INSTALLING_COPIED_DATA_FILES:
            raise Exception("Cannot set installation")
        self._lib_path = self._target_path
    def get_lib_path(self) -> Path:
        return self._lib_path
    
    def get_agent_name(self) -> str:
        return self._agent_name

    def get_agent_group(self) -> str:
        return self._agent_group
    
    def get_agent_temp_path(self) -> Path:
        return self._temp_path
    
    def get_agent_target_path(self) -> Path:
        return self._target_path
    
    def get_agent_source_dir(self) -> str:
        return self._agent_source_dir

    def get_agent_source_dir_path(self)-> Path:
        return self._agent_source_dir_path

    def get_agent_home(self) -> str :
        return self._agent_home

    def get_home_path(self) -> Path:
        return self._home_path
    def get_agent_model(self) -> str:
        return self._model

    def get_agent_tools(self) -> dict[str, Any]:
        """The "tools" section of config.json (tool policy for the agent runtime)."""
        return dict(self._tools) if isinstance(self._tools, dict) else {}

    def has_shell_access(self) -> bool:
        """Whether config.json grants the agent agents-shell; without it the agent runs no commands."""
        return self._shell_access

    def get_agent_shell(self) -> str | None:
        """Shell from config.json, or None for the configured default."""
        return self._shell
    
    def update_agents_paths(self, agent_temp_path: Path, agent_source_path: Path , agent_target_path: Path| None = None):
        self._agent_source_dir_path = agent_source_path
        self._target_path = agent_target_path
        self._temp_path = agent_temp_path
        self._home_path = Path(self._agent_home)

    def _assign_fields(self,agent_source_dir: str, data: dict[str, Any]):
        self._agent_name = data.get('name')
        agent_home = data.get('home')
        self._agent_home = agent_home if data.get('home') else f"{self._DEFAULT_HOME_PARENT}/{self._agent_name}"
        agent_group = data.get('group')
        self._agent_group = agent_group if agent_group else self._agent_name
        self._model = data.get('model')
        self._agent_source_dir = agent_source_dir
        shell =  data.get("shell")
        self._shell = shell if shell else self._DEFAULT_SHELL
        self._shell_access = data.get("shell_access", False)
        if data.get("tools"):
            self._tools = data.get("tools")
