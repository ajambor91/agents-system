from __future__ import annotations

import json
import logging
from pathlib import Path
from subprocess import CompletedProcess
import subprocess

from ..exceptions import AgentDeletionIncompleteError, AgentDeletionPendingError


LOGGER = logging.getLogger(__name__)


class OpenClawFacade:
    _IDENTITY_FILE = 'IDENTITY.md'
    _DELETION_PENDING = "deletion cleanup is still pending"
    _NOT_FOUND = 'Agent "{name}" not found'
    """Single public adapter for OpenClaw commands."""
    _gateway_user: str
    def __init__(self) -> None:
        self._gateway_user =  'adam'
    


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
        """The first JSON document in output; bash -il may print before it. None when absent."""
        for index, character in enumerate(output or ""):
            if character in "[{":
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
 
    def apply_identity(self, agent_name: str, agent_home: str, dry_run: bool=False) -> bool:
        command = ['openclaw', 'agents', 'set-identity', '--agent', agent_name, '--identity-file', f"{agent_home}/{self._IDENTITY_FILE}" ,'--from-identity', '--json']
        LOGGER.debug('Starting facade.apply_identity name=%s dry_run=%s', agent_name, dry_run)
        return self._run_as_user(command) and True

    # def install_executor_plugin(self, plugin_root: Path, *, snapshot_root: Path, dry_run: bool=False) -> None:
    #     LOGGER.debug('Starting facade.install_executor_plugin dry_run=%s', dry_run)
    #     return self._get_backend().install_executor_plugin(plugin_root, snapshot_root=snapshot_root, dry_run=dry_run)

    # def set_agent_tools(self, name: str, policy: dict, *, dry_run: bool=False) -> None:
    #     LOGGER.debug('Starting facade.set_agent_tools name=%s dry_run=%s', name, dry_run)
    #     return self._get_backend().set_agent_tools(name, policy, dry_run=dry_run)

    # def get_agent_tools(self, name: str) -> dict:
    #     LOGGER.debug('Starting facade.get_agent_tools name=%s', name)
    #     return self._get_backend().get_agent_tools(name)

    def run_agent(self,agent_name: str, message: str, timeout: int) -> str:
        LOGGER.debug('Starting facade.run_agent agent_name=%s timeout=%s', agent_name, timeout)
        command = ['openclaw', 'agent', '--agent', agent_name, '--message', message ]
        return self._run_as_user(command).stdout

    def _run_as_user(self, command: list[str]) -> CompletedProcess[str]:
        user_command = [
            "runuser",
            "-u", self._gateway_user,
            "--",
            "/bin/bash",
            "-ilc",
            'exec "$@"',
            "bash",
            *command,
        ]
        try:
            result = subprocess.run(
                user_command,
                check=True,
                capture_output=True,
                text=True,
                )
            if result.returncode != 0:
                message = {
                    'err' : (result.stderr or "").strip(),
                    'out': (result.stdout or "").strip(),
                    'det': f"Command failed, error code: {result.returncode}"
                }
                LOGGER.error({'msg': "Agent command success", 'details': message})

                raise Exception(message)
            LOGGER.debug({'msg': "Success", 'details': result.stdout})

            return result 
        except subprocess.CalledProcessError as e:

            message = {
                     'err' : (e.stderr or "").strip(),
                     'out': (e.stdout or "").strip(),
                     'det': f"Command failed, error code: {e.returncode}"
                 }
            LOGGER.error({'msg': "Agent command failed", 'details': message})

            raise RuntimeError(message) from e
    

