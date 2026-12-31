from __future__ import annotations

from datetime import datetime
import json
import logging
import os
from pathlib import Path
import signal
import subprocess
from subprocess import CompletedProcess
from typing import Any

from .device_login import DeviceLogin
from ..exceptions import (AgentAuthenticationError, AgentDeletionIncompleteError, AgentDeletionPendingError,
                          AgentModelError)


LOGGER = logging.getLogger(__name__)


class OpenClawFacade:
    """Single public adapter for OpenClaw commands."""

    _IDENTITY_FILE = 'IDENTITY.md'
    _DELETION_PENDING = "deletion cleanup is still pending"
    _NOT_FOUND = 'Agent "{name}" not found'
    _NO_MCP_SERVER = 'No MCP server named "{name}"'
    _UNAUTHORIZED = "401 Unauthorized"
    _MODEL_NOT_FOUND = "model_not_found"
    _NO_DEVICE_CODE = "Unknown auth method"
    # Printed to stderr when bash is ready: what comes before it is startup noise
    # (`bash -i` without a terminal complains about job control), not the command's.
    _STARTED = "agents-system: command starts"
    # A hung command would block every later request: the runtime handles one at a time.
    COMMAND_TIMEOUT_SECONDS = 300
    TURN_TIMEOUT_SECONDS = 900
    _STOP_GRACE_SECONDS = 5
    _gateway_user: str

    def __init__(self) -> None:
        self._gateway_user = 'adam'

    def add_agent(self, name: str, workspace: Path, model: str,  force: bool=False) -> bool:
        LOGGER.debug('Starting facade.add_agent name=%s force=%s', name, force)
        command = [
            "openclaw", "agents", "add", name, "--workspace", workspace, "--model", model, "--non-interactive", "--json" 
        ]
        
        try:
            return self._run_as_user(command) and True
        except RuntimeError as error:
            if self._DELETION_PENDING in self._cli_error(error):
                raise AgentDeletionPendingError(name) from error
            raise


    def agent_exists(self, name: str) -> bool:
        """Whether `openclaw agents list --json` has an agent with this id."""
        output = self._run_as_user(["openclaw", "agents", "list", "--json"]).stdout
        return name in self._agent_ids(output)

    @staticmethod
    def _agent_ids(output: str) -> set[str]:
        document = OpenClawFacade._json_document(output)
        if document is None:
            raise ValueError("openclaw agents list returned no JSON")
        agents = document.get("agents", []) if isinstance(document, dict) else document
        if not isinstance(agents, list):
            raise ValueError("openclaw agents list returned an unexpected document")
        return {agent["id"] for agent in agents if isinstance(agent, dict) and isinstance(agent.get("id"), str)}

    def remove_agent(self, name: str) -> bool:
        """Delete the agent; paths OpenClaw could not clear leave its deletion pending."""
        result = self._run_as_user(["openclaw", "agents", "delete", name, "--force", "--json"])
        self._check_deletion(name, result.stdout)
        return True

    def finish_pending_deletion(self, name: str) -> bool:
        """Resume an unfinished deletion of an agent that is no longer configured.

        `agents delete` resumes a pending deletion journal and answers
        "not found" when there is none: then nothing was pending.
        """
        try:
            result = self._run_as_user(["openclaw", "agents", "delete", name, "--force", "--json"])
        except RuntimeError as error:
            if self._NOT_FOUND.format(name=name) in self._cli_error(error):
                return False
            raise
        self._check_deletion(name, result.stdout)
        return True

    @classmethod
    def _check_deletion(cls, name: str, output: str) -> None:
        document = cls._json_document(output)
        if not isinstance(document, dict):
            return
        failed = document.get("failed") or []
        if failed or document.get("purgeFailed"):
            paths = [str(entry.get("path", entry)) if isinstance(entry, dict) else str(entry) for entry in failed]
            raise AgentDeletionIncompleteError(name, paths)

    @staticmethod
    def _json_document(output: str):
        """The first JSON document in output; bash -il may print before it. None when absent.

        One that starts a line goes first: text such as "warnings [1]" is JSON too.
        """
        output = output or ""
        starts = [index for index, character in enumerate(output) if character in "[{"]
        starts.sort(key=lambda index: output[output.rfind("\n", 0, index) + 1:index].strip() != "")
        for index in starts:
            try:
                return json.JSONDecoder().raw_decode(output[index:])[0]
            except ValueError:
                continue
        return None

    @classmethod
    def _cli_error(cls, error: RuntimeError) -> str:
        """error.message of a failed `--json` command raised by _run_as_user, or ""."""
        details = error.args[0] if error.args else None
        document = cls._json_document(details.get("out", "")) if isinstance(details, dict) else None
        failure = document.get("error") if isinstance(document, dict) else None
        message = failure.get("message") if isinstance(failure, dict) else None
        return message if isinstance(message, str) else ""
 
    def gateway_user(self) -> str:
        """The account the OpenClaw gateway (and so every agent turn) runs as."""
        return self._gateway_user

    def set_mcp_server(self, name: str, definition: dict) -> bool:
        """Create or replace one OpenClaw-managed MCP server (mcp.servers.<name>)."""
        LOGGER.debug('Starting facade.set_mcp_server name=%s', name)
        self._run_as_user(["openclaw", "mcp", "set", name, json.dumps(definition, separators=(",", ":"))])
        return True

    def unset_mcp_server(self, name: str) -> bool:
        """Remove one MCP server; a missing one needs nothing."""
        try:
            self._run_as_user(["openclaw", "mcp", "unset", name])
        except RuntimeError as error:
            details = error.args[0] if error.args else None
            text = " ".join(str(details.get(key, "")) for key in ("out", "err")) if isinstance(details, dict) else str(details)
            if self._NO_MCP_SERVER.format(name=name) in text:
                return True
            raise
        return True

    def set_agent_tools(self, agent_name: str, policy: dict) -> bool:
        """Replace agents.entries.<agent>.tools (the agent's tool policy)."""
        LOGGER.debug('Starting facade.set_agent_tools name=%s', agent_name)
        self._run_as_user(["openclaw", "config", "set", f"agents.entries.{agent_name}.tools",
                           json.dumps(policy, separators=(",", ":")), "--strict-json"])
        return True

    def apply_identity(self, agent_name: str, agent_home: str) -> bool:
        command = ['openclaw', 'agents', 'set-identity', '--agent', agent_name, '--identity-file', f"{agent_home}/{self._IDENTITY_FILE}" ,'--from-identity', '--json']
        LOGGER.debug('Starting facade.apply_identity name=%s', agent_name)
        return self._run_as_user(command) and True


    def run_agent(self, agent_name: str, message: str, timeout: int = 0) -> str:
        """One agent turn; timeout 0 means TURN_TIMEOUT_SECONDS."""
        LOGGER.debug('Starting facade.run_agent agent_name=%s timeout=%s', agent_name, timeout)
        command = ['openclaw', 'agent', '--agent', agent_name, '--message', message ]
        try:
            return self._run_as_user(command, timeout or self.TURN_TIMEOUT_SECONDS).stdout
        except RuntimeError as error:
            details = error.args[0] if error.args else None
            reason = str(details.get("err", "")) if isinstance(details, dict) else ""
            if self._UNAUTHORIZED in reason:
                raise AgentAuthenticationError(agent_name, reason) from error
            if self._MODEL_NOT_FOUND in reason:
                raise AgentModelError(agent_name, reason) from error
            raise

    def start_login(self, agent_name: str, provider: str, profile_id: str) -> DeviceLogin:
        """Start a device-code login saved as profile_id of this agent.

        With --profile-id OpenClaw always starts a new login; without it, it
        would import the login of another local program (Codex) instead.
        """
        LOGGER.info('Starting login: agent=%s provider=%s profile=%s', agent_name, provider, profile_id)
        return DeviceLogin(self._user_command([
            "openclaw", "models", "auth", "login", "--provider", provider, "--agent", agent_name,
            "--device-code", "--profile-id", profile_id,
        ]), profile_id, self._STARTED, {
            self._NO_DEVICE_CODE: (
                f"Dostawca {provider} nie obsługuje logowania kodem jednorazowym. Zaloguj agenta w terminalu jako "
                f"{self._gateway_user}: openclaw models auth login --provider {provider} --agent {agent_name}"),
        })

    def auth_status(self, agent_name: str) -> dict[str, Any]:
        """The agent's model, whether it has a usable login and the logins of the model's provider."""
        output = self._run_as_user(["openclaw", "models", "status", "--agent", agent_name, "--json"]).stdout
        document = self._json_document(output)
        if not isinstance(document, dict) or not isinstance(document.get("auth"), dict):
            raise ValueError("openclaw models status returned an unexpected document")
        auth, model = document["auth"], document.get("resolvedDefault") or document.get("defaultModel") or ""
        provider = model.partition("/")[0]
        paused = {entry.get("profileId"): entry.get("until") for entry in auth.get("unusableProfiles") or []}
        profiles = [
            {
                "id": profile.get("profileId"),
                "type": profile.get("type"),
                "status": profile.get("status"),
                "expires_at": self._local_time(profile.get("expiresAt")),
                "paused_until": self._local_time(paused.get(profile.get("profileId"))),
            }
            for profile in (auth.get("oauth") or {}).get("profiles") or [] if profile.get("provider") == provider
        ]
        return {"model": model, "ready": bool(model) and provider not in (auth.get("missingProvidersInUse") or []),
                "profiles": profiles}

    @staticmethod
    def _local_time(milliseconds: Any) -> str | None:
        if not isinstance(milliseconds, (int, float)) or isinstance(milliseconds, bool):
            return None
        return datetime.fromtimestamp(milliseconds / 1000).astimezone().isoformat(timespec="seconds")

    @classmethod
    def _command_stderr(cls, stderr: str | None) -> str:
        _, started, rest = (stderr or "").partition(cls._STARTED + "\n")
        return (rest if started else stderr or "").strip()

    def _user_command(self, command: list[str]) -> list[str]:
        return [
            "runuser",
            "-u", self._gateway_user,
            "--",
            "/bin/bash",
            "-ilc",
            'printf "%s\\n" "$0" >&2; exec "$@"',
            self._STARTED,
            *command,
        ]

    def _run_as_user(self, command: list[str], timeout: float = COMMAND_TIMEOUT_SECONDS) -> CompletedProcess[str]:
        """Run a command as the gateway user; RuntimeError({"err", "out", "det"}) when it fails or hangs."""
        # Its own session, so that a hung command is stopped with everything it started.
        process = subprocess.Popen(self._user_command(command), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)
        try:
            out, err = process.communicate(timeout=timeout)
            failure = f"Command failed, error code: {process.returncode}" if process.returncode else None
        except subprocess.TimeoutExpired:
            out, err = self._stop(process)
            failure = f"Command did not finish in {timeout:g} s and was stopped"
        except BaseException:
            self._stop(process)
            raise
        if failure:
            message = {'err': self._command_stderr(err), 'out': (out or "").strip(), 'det': failure}
            LOGGER.error({'msg': "Agent command failed", 'details': message})
            raise RuntimeError(message)
        # Not the output itself: it holds agent replies and login details.
        LOGGER.debug("Agent command succeeded: command=%s output_characters=%s", command[:3], len(out))
        return CompletedProcess(command, 0, out, err)

    @classmethod
    def _stop(cls, process: subprocess.Popen[str]) -> tuple[str, str]:
        for signal_number in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, signal_number)
            except ProcessLookupError:
                pass
            try:
                return process.communicate(timeout=cls._STOP_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                continue
        return "", ""
