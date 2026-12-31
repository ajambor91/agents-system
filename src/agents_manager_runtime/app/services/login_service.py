"""Use case: sign an installed agent in to its model provider with a one-time code."""
from __future__ import annotations

import logging
import re
import threading

from .app_data_service import AppDataService
from ..agent import Agent, AgentOpenclaw
from ..enums import AgentStatus
from ..exceptions import AgentLoginError
from ..models import LoginResultDTO
from ..ports import AgentRuntimeLogin, PendingLogin

LOGGER = logging.getLogger(__name__)


class LoginService:
    """At most one login per agent waits for its code; asking again returns the same code.

    Requests come from several threads. The lock covers only the look-up and the
    start; the wait for the code stays outside, so --cancel and other agents get through.
    """

    # Below the client's LOGIN_TIMEOUT_SECONDS: OpenClaw starts in a few seconds, then asks the provider.
    CODE_TIMEOUT_SECONDS = 60
    PROVIDER = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")

    _agents_runtime: AgentRuntimeLogin
    _app_data_service: AppDataService

    def __init__(self, agents_runtime: AgentRuntimeLogin, app_data: AppDataService):
        self._agents_runtime = agents_runtime
        self._app_data_service = app_data
        self._logins: dict[str, tuple[str, PendingLogin]] = {}
        self._lock = threading.Lock()

    def login(self, name: str, provider: str | None = None) -> LoginResultDTO:
        status = AgentStatus.LOGIN_INITIALIZED
        agent: Agent | None = None
        try:
            agent_path = self._app_data_service.get_agents_path(name)
            status = AgentStatus.LOGIN_GET_AGENT_PATH
            agent_config = self._app_data_service.get_agent_data(agent_path)
            status = AgentStatus.LOGIN_GET_AGENT_DATA
            agent = AgentOpenclaw.create(agent_path, agent_config)
            status = AgentStatus.LOGIN_AGENT_CREATED
            provider = self._provider(agent, provider)
            login = self._waiting_or_started(name, provider)
            status = AgentStatus.LOGIN_STARTED
            if not login.wait_for_code(self.CODE_TIMEOUT_SECONDS) and login.state == PendingLogin.WAITING:
                login.cancel()
                raise AgentLoginError(f"Dostawca {provider} nie podał kodu w {self.CODE_TIMEOUT_SECONDS} s")
            return self._result(name, provider, login)
        except Exception as e:
            return LoginResultDTO(status=AgentStatus.LOGIN_FAILED, break_status=status, name=name,
                                  provider=provider, exceptions={"login": e})

    def _waiting_or_started(self, name: str, provider: str) -> PendingLogin:
        with self._lock:
            waiting = self._waiting(name)
            if waiting is None:
                self._logins[name] = waiting = (
                    provider, self._agents_runtime.start_login(name, provider, f"{provider}:{name}"))
            elif waiting[0] != provider:
                raise AgentLoginError(
                    f"Agent {name} czeka już na kod dostawcy {waiting[0]}; najpierw przerwij: --cancel")
            return waiting[1]

    def cancel(self, name: str) -> LoginResultDTO:
        waiting = self._waiting(name)
        if waiting is None:
            return LoginResultDTO(status=AgentStatus.LOGIN_NOT_PENDING, name=name)
        provider, login = waiting
        login.cancel()
        # The user may have confirmed the code in the same moment.
        return self._result(name, provider, login)

    def status(self, name: str) -> LoginResultDTO:
        """The waiting login, if any, and the logins the agent runtime already has."""
        # Before auth_status, which takes seconds: a code confirmed meanwhile is then reported as
        # still waiting. The other way round it would be reported as finished, but not usable.
        provider, login = self._logins.get(name, (None, None))
        state = login.state if login is not None else None
        waits, failed = state == PendingLogin.WAITING, state == PendingLogin.FAILED
        try:
            self._app_data_service.get_agents_path(name)
            auth = self._agents_runtime.auth_status(name)
        except Exception as e:
            return LoginResultDTO(status=AgentStatus.LOGIN_FAILED, break_status=AgentStatus.LOGIN_INITIALIZED,
                                  name=name, exceptions={"login": e})
        return LoginResultDTO(
            status=AgentStatus.LOGIN_WAITING if waits else AgentStatus.LOGIN_CHECKED,
            name=name,
            provider=provider,
            verification_url=login.verification_url if waits else None,
            user_code=login.user_code if waits else None,
            expires_at=login.expires_at if waits else None,
            model=auth["model"],
            ready=auth["ready"],
            profiles=auth["profiles"],
            exceptions={"last_login": AgentLoginError(login.reason or "nieznany powód")} if failed else None,
        )

    def forget(self, name: str) -> None:
        """The agent is being removed: its login must not write to it any more."""
        with self._lock:
            _, login = self._logins.pop(name, (None, None))
        if login is not None:
            login.cancel()

    def _waiting(self, name: str) -> tuple[str, PendingLogin] | None:
        entry = self._logins.get(name)
        return entry if entry is not None and entry[1].state == PendingLogin.WAITING else None

    def _provider(self, agent: Agent, provider: str | None) -> str:
        if provider is None:
            provider, separator, _ = agent.get_agent_model().partition("/")
            if not separator:
                raise AgentLoginError(
                    f"Model {agent.get_agent_model()!r} nie nazywa dostawcy; podaj go: --provider DOSTAWCA")
        if not isinstance(provider, str) or not self.PROVIDER.fullmatch(provider):
            raise AgentLoginError(f"Nieprawidłowa nazwa dostawcy: {provider!r}")
        return provider

    @staticmethod
    def _result(name: str, provider: str, login: PendingLogin) -> LoginResultDTO:
        state = login.state
        if state == PendingLogin.WAITING:
            return LoginResultDTO(status=AgentStatus.LOGIN_WAITING, name=name, provider=provider,
                                  verification_url=login.verification_url, user_code=login.user_code,
                                  expires_at=login.expires_at)
        if state == PendingLogin.COMPLETED:
            return LoginResultDTO(status=AgentStatus.LOGIN_COMPLETED, name=name, provider=provider)
        if state == PendingLogin.CANCELLED:
            return LoginResultDTO(status=AgentStatus.LOGIN_CANCELLED, name=name, provider=provider)
        return LoginResultDTO(status=AgentStatus.LOGIN_FAILED, break_status=AgentStatus.LOGIN_STARTED, name=name,
                              provider=provider, exceptions={"login": AgentLoginError(login.reason or "nieznany powód")})
