class AgentLeftoversError(Exception):
    """A previous installation left an agent's home, runtime entry or data behind."""

    def __init__(self, agent_name: str, leftovers: list[str]):
        self.agent_name = agent_name
        self.leftovers = leftovers
        super().__init__(
            f"Pozostałości poprzedniej instalacji {agent_name}: {', '.join(leftovers)}. "
            "Usuń je albo uruchom z --force."
        )
