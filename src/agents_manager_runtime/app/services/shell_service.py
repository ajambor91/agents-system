"""Login shell of agent accounts: by default the agents-shell client of the shell runtime."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import pwd
import stat
import subprocess
import tempfile

from lib.configuration import Configuration

from .app_data_service import AppDataService
from ..agent import Agent, AgentOpenclaw
from ..enums import AgentStatus
from ..exceptions import CommandExecutionError
from ..models import AgentDTO

LOGGER = logging.getLogger(__name__)


class ShellService:
    """Shell access of an agent account (as root): login shell and MCP adapter.

    System operations, not OpenClaw ones, so they are not behind the runtime
    port. The login shell must be an absolute, root-owned executable that only
    root can modify, listed in /etc/shells. Shell access for agent turns is a
    sudoers rule letting the gateway account start the agents-shell MCP
    adapter (AGENTS_SHELL_MCP_PATH, no arguments) as the agent account.
    """

    SHELLS_FILE = Path("/etc/shells")
    SUDOERS_DIR = Path("/etc/sudoers.d")
    SUDOERS_PREFIX = "agents-system-"
    NO_LOGIN_SHELLS = ("/usr/sbin/nologin", "/sbin/nologin")
    # sudo ignores files in sudoers.d whose names contain "." or end with "~".
    ACCOUNT_NAME = Agent.ACCOUNT_NAME

    _configuration: Configuration
    _app_data_service: AppDataService
    _shells_file: Path
    _sudoers_dir: Path

    def __init__(self, configuration: Configuration, app_data: AppDataService, shells_file: Path | None = None,
                 sudoers_dir: Path | None = None):
        self._configuration = configuration
        self._app_data_service = app_data
        self._shells_file = shells_file or self.SHELLS_FILE
        self._sudoers_dir = sudoers_dir or self.SUDOERS_DIR

    def default_shell(self) -> str:
        """agents-shell, installed by the agents-system installer."""
        return type(self._configuration).AGENTS_SHELL_PATH

    def shell_for(self, agent: Agent) -> str:
        """The shell from the agent's config.json or the default one; none without shell access."""
        if not agent.has_shell_access():
            return self.no_login_shell()
        return agent.get_agent_shell() or self.default_shell()

    def no_login_shell(self) -> str:
        """Shell of an account that must not log in (before apply_shell and after cleanup)."""
        return next((shell for shell in self.NO_LOGIN_SHELLS if os.path.exists(shell)), self.NO_LOGIN_SHELLS[0])

    def set_login_shell(self, agent: Agent) -> bool:
        """The login shell config.json grants the agent, or none."""
        if not agent.has_shell_access():
            return self.reset_shell(agent.get_agent_name())
        return self.apply_shell(agent.get_agent_name(), self.shell_for(agent))

    def apply_shell(self, agent_name: str, shell_path: str) -> bool:
        self._agent_account(agent_name)
        self._validate_shell(shell_path)
        LOGGER.info("Setting login shell: user=%s shell=%s", agent_name, shell_path)
        return self._run_command(["usermod", "--shell", shell_path, "--", agent_name])

    def reset_shell(self, agent_name: str) -> bool:
        """Take the login shell away; a missing account needs nothing."""
        try:
            self._agent_account(agent_name)
        except FileNotFoundError:
            return True
        return self._run_command(["usermod", "--shell", self.no_login_shell(), "--", agent_name])

    def mcp_adapter(self) -> str:
        """agents-shell-mcp, installed by the agents-system installer."""
        return type(self._configuration).AGENTS_SHELL_MCP_PATH

    def sudoers_path(self, agent_name: str) -> Path:
        return self._sudoers_dir / f"{self.SUDOERS_PREFIX}{self._account_name(agent_name)}"

    def set_shell_access(self, agent: Agent, gateway_user: str) -> bool:
        """Give the agent's turns agents-shell when config.json grants it; otherwise take it away."""
        if not agent.has_shell_access():
            return self.revoke_shell_access(agent.get_agent_name())
        return self.grant_shell_access(agent.get_agent_name(), gateway_user)

    def grant_shell_access(self, agent_name: str, gateway_user: str) -> bool:
        """Let gateway_user start the MCP adapter as the agent: a validated sudoers.d file."""
        agent = self._agent_account(agent_name)
        gateway = self._gateway_account(gateway_user)
        if gateway.pw_uid == agent.pw_uid:
            raise ValueError("The gateway account and the agent account must differ")
        adapter = self.mcp_adapter()
        self._validate_root_executable(adapter)
        rule = (
            f"# agents-system: {gateway.pw_name} starts the agents-shell MCP adapter as {agent.pw_name}\n"
            f'{gateway.pw_name} ALL=({agent.pw_name}) NOPASSWD: {adapter} ""\n'
        )
        target = self.sudoers_path(agent_name)
        LOGGER.info("Granting shell access: gateway=%s agent=%s file=%s", gateway.pw_name, agent.pw_name, target)
        # The temporary name contains ".", so sudo ignores it until it is checked and renamed.
        descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=self._sudoers_dir)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(rule)
            os.chmod(temporary, 0o440)
            self._run_command(["visudo", "-c", "-q", "-f", temporary])
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        return True

    def revoke_shell_access(self, agent_name: str) -> bool:
        """Remove the agent's sudoers.d file; a missing one needs nothing."""
        target = self.sudoers_path(agent_name)
        if target.exists() or target.is_symlink():
            LOGGER.info("Revoking shell access: file=%s", target)
            target.unlink()
        return True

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
            self.set_login_shell(agent)
            agent.update_status(AgentStatus.CONFIGURING_APPLIED_SHELL)
            return AgentDTO(status=AgentStatus.CONFIGURING_APPLIED_SHELL, name=agent.get_agent_name(),
                            group=agent.get_agent_group(), shell=self.shell_for(agent),
                            shell_access=agent.has_shell_access())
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

    @classmethod
    def _account_name(cls, name: str) -> str:
        if not isinstance(name, str) or not cls.ACCOUNT_NAME.fullmatch(name):
            raise ValueError(f"Invalid account name: {name!r}")
        return name

    @classmethod
    def _gateway_account(cls, name: str) -> pwd.struct_passwd:
        try:
            account = pwd.getpwnam(cls._account_name(name))
        except KeyError as exc:
            raise FileNotFoundError(f"Gateway user {name!r} does not exist") from exc
        if account.pw_uid == 0:
            raise ValueError("The gateway account must not be root")
        return account

    @staticmethod
    def _validate_root_executable(path_text: str) -> None:
        path = Path(path_text) if isinstance(path_text, str) else None
        if path is None or not path.is_absolute() or ".." in path.parts or any(c in path_text for c in " \t\n,:\\"):
            raise ValueError(f"MCP adapter must be an absolute path without special characters: {path_text!r}")
        try:
            info = path.stat()
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"MCP adapter does not exist: {path_text}") from exc
        if not stat.S_ISREG(info.st_mode) or not os.access(path, os.X_OK):
            raise PermissionError(f"MCP adapter is not an executable file: {path_text}")
        if info.st_uid != 0 or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise PermissionError(f"MCP adapter must be owned by root and writable only by root: {path_text}")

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
