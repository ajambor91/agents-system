class AgentDeletionPendingError(Exception):
    """The agent runtime still holds an unfinished deletion of an agent with this id."""

    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        super().__init__(
            f"OpenClaw ma niedokończone usunięcie agenta {agent_name} "
            "(pozostałość poprzedniej instalacji). Uruchom instalację z --force."
        )


class AgentDeletionIncompleteError(Exception):
    """The agent runtime removed the agent but could not clear some of its paths."""

    def __init__(self, agent_name: str, failed_paths: list[str]):
        self.agent_name = agent_name
        self.failed_paths = failed_paths
        super().__init__(
            f"OpenClaw nie dokończył usuwania agenta {agent_name}: nie usunięto "
            f"{', '.join(failed_paths) or 'danych sesji'}."
        )
