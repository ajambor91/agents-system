"""Login shell of agent accounts: by default the agents-shell client of the shell runtime."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import pwd
import stat
import subprocess

from lib.configuration import Configuration

from .app_data_service import AppDataService
from ..agent import Agent, AgentOpenclaw
from ..enums import AgentStatus
from ..exceptions import CommandExecutionError
from ..models import AgentDTO

LOGGER = logging.getLogger(__name__)


class ShellService:
    """Set the login shell of an agent account (usermod, as root).

    A system operation, not an OpenClaw one, so it is not behind the runtime
    port. The shell must be an absolute, root-owned executable that only root
    can modify, listed in /etc/shells.
    """

    SHELLS_FILE = Path("/etc/shells")
    NO_LOGIN_SHELLS = ("/usr/sbin/nologin", "/sbin/nologin")

    _configuration: Configuration
    _app_data_service: AppDataService
    _shells_file: Path

    def __init__(self, configuration: Configuration, app_data: AppDataService, shells_file: Path | None = None):
        self._configuration = configuration
        self._app_data_service = app_data
        self._shells_file = shells_file or self.SHELLS_FILE

    def default_shell(self) -> str:
        """agents-shell, installed by the agents-system installer."""
        return type(self._configuration).AGENTS_SHELL_PATH

    def shell_for(self, agent: Agent) -> str:
        """The shell from the agent's config.json, or the default one."""
        return agent.get_agent_shell() or self.default_shell()

    def no_login_shell(self) -> str:
        """Shell of an account that must not log in (before apply_shell and after cleanup)."""
        return next((shell for shell in self.NO_LOGIN_SHELLS if os.path.exists(shell)), self.NO_LOGIN_SHELLS[0])

    def apply_shell(self, agent_name: str, shell_path: str) -> bool:
        self._agent_account(agent_name)
        self._validate_shell(shell_path)
        LOGGER.info("Setting login shell: user=%s shell=%s", agent_name, shell_path)
        return self._run_command(["usermod", "--shell", shell_path, "--", agent_name])

    def reset_shell(self, agent_name: str) -> bool:
        """Take the login shell away (cleanup); a missing account needs nothing."""
        try:
            self._agent_account(agent_name)
        except FileNotFoundError:
            return True
        return self._run_command(["usermod", "--shell", self.no_login_shell(), "--", agent_name])

    def configure(self, name: str) -> AgentDTO:
        """Use case: apply the shell to an installed agent, on demand."""
        status = AgentStatus.CONFIGURING_INITIALIZED
        agent: Agent | None = None
        try:
            agent_path = self._app_data_service.get_agents_path(name)
            status = AgentStatus.CONFIGURING_GET_AGENT_PATH
            agent_config = self._app_data_service.get_agent_data(agent_path)
            status = AgentStatus.CONFIGURING_GET_AGENT_DATA
            agent = AgentOpenclaw.create(agent_path, agent_config)
            agent.update_status(AgentStatus.CONFIGURING_AGENT_CREATED)
            shell = self.shell_for(agent)
            self.apply_shell(agent.get_agent_name(), shell)
            agent.update_status(AgentStatus.CONFIGURING_APPLIED_SHELL)
            return AgentDTO(status=AgentStatus.CONFIGURING_APPLIED_SHELL, name=agent.get_agent_name(),
                            group=agent.get_agent_group(), shell=shell)
        except Exception as e:
            if isinstance(agent, Agent):
                status = agent.get_status() or status
            return AgentDTO(status=AgentStatus.CONFIGURING_FAILED, break_status=status,
                            name=agent.get_agent_name() if isinstance(agent, Agent) else name,
                            exceptions={'configuring': e})

    @staticmethod
    def _agent_account(agent_name: str) -> pwd.struct_passwd:
        if not isinstance(agent_name, str) or not agent_name or agent_name.startswith("-"):
            raise ValueError("Agent username must be a non-empty name, not an option")
        try:
            account = pwd.getpwnam(agent_name)
        except KeyError as exc:
            raise FileNotFoundError(f"User {agent_name!r} does not exist") from exc
        if account.pw_uid == 0:
            raise ValueError("Cannot change the shell of a root account")
        return account

    def _validate_shell(self, shell_path: str) -> None:
        path = Path(shell_path) if isinstance(shell_path, str) else None
        if path is None or not path.is_absolute() or ".." in path.parts or "\n" in shell_path or ":" in shell_path:
            raise ValueError(f"Shell must be an absolute path: {shell_path!r}")
        try:
            info = path.stat()
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"Shell does not exist: {shell_path}") from exc
        if not stat.S_ISREG(info.st_mode) or not os.access(path, os.X_OK):
            raise PermissionError(f"Shell is not an executable file: {shell_path}")
        if info.st_uid != 0 or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise PermissionError(f"Shell must be owned by root and writable only by root: {shell_path}")
        if shell_path not in self._listed_shells():
            raise PermissionError(f"Shell is not listed in {self._shells_file}: {shell_path}")

    def _listed_shells(self) -> set[str]:
        try:
            lines = self._shells_file.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return set()
        return {line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")}

    @staticmethod
    def _run_command(command: list[str]) -> bool:
        try:
            subprocess.run(command, check=True, capture_output=True, text=True)
            return True
        except subprocess.CalledProcessError as e:
            raise CommandExecutionError(e) from e
