"""What this runtime is doing at the moment, and what must not be done at the same time."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
import threading

from ..exceptions import AgentBusyError


@dataclass(eq=False)
class Activity:
    label: str
    agent: str | None = None
    since: datetime = field(default_factory=datetime.now)


class ActivityService:
    """Admit concurrent work or refuse it at once; nothing waits in a hidden queue.

    - Turns of different agents run together, one turn per agent.
    - A change of the host (install, delete, apply-*) runs alone among changes:
      they all edit the accounts, the registry of agents and the configuration
      of the agent runtime. Turns of other agents go on meanwhile.
    - No turn or login starts while its agent is being changed, and no change
      starts while its agent works.

    Reading (login-status) and cancelling a login need no admission.
    """

    # Below the workers of the runtime, so that short requests always find a free one.
    MAX_TURNS = 8

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._turns: list[Activity] = []
        self._logins: list[Activity] = []
        self._changes: list[Activity] = []

    @contextmanager
    def turn(self, agent: str) -> Iterator[None]:
        activity = Activity("tura", agent)
        with self._lock:
            self._refuse_agent(agent, self._turns + self._changes)
            if len(self._turns) >= self.MAX_TURNS:
                raise AgentBusyError(f"Trwa już {self.MAX_TURNS} tur agentów, więcej naraz nie ruszy; spróbuj później")
            self._turns.append(activity)
        yield from self._until_done(self._turns, activity)

    @contextmanager
    def login(self, agent: str) -> Iterator[None]:
        """Several requests may ask for the login of one agent: they get the same code."""
        activity = Activity("logowanie", agent)
        with self._lock:
            self._refuse_agent(agent, self._changes)
            self._logins.append(activity)
        yield from self._until_done(self._logins, activity)

    @contextmanager
    def change(self, label: str, agent: str | None = None) -> Iterator[Callable[[str], None]]:
        """Yields claim(agent), for a change that learns the name of its agent later."""
        activity = Activity(label)

        def claim(name: str) -> None:
            with self._lock:
                self._refuse_agent(name, self._turns + self._logins)
                activity.agent = name

        with self._lock:
            if self._changes:
                raise AgentBusyError(f"Zmiany idą pojedynczo. Trwa {self._describe(self._changes[0])}; spróbuj, gdy się skończy")
            if agent is not None:
                self._refuse_agent(agent, self._turns + self._logins)
                activity.agent = agent
            self._changes.append(activity)
        yield from self._until_done(self._changes, activity, claim)

    def _until_done(self, activities: list[Activity], activity: Activity,
                    value: Callable[[str], None] | None = None) -> Iterator[Callable[[str], None] | None]:
        try:
            yield value
        finally:
            with self._lock:
                activities.remove(activity)

    @classmethod
    def _refuse_agent(cls, agent: str, activities: list[Activity]) -> None:
        for other in activities:
            if other.agent == agent:
                raise AgentBusyError(f"Agent {agent} jest zajęty. Trwa {cls._describe(other)}; spróbuj, gdy się skończy")

    @staticmethod
    def _describe(activity: Activity) -> str:
        agent = f" agenta {activity.agent}" if activity.agent else ""
        return f"{activity.label}{agent} (od {activity.since:%H:%M:%S})"
