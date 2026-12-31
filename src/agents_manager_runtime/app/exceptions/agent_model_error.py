class AgentModelError(Exception):
    """The model provider does not offer the agent's model to the login it was asked with."""

    def __init__(self, agent_name: str, reason: str):
        self.agent_name = agent_name
        super().__init__(
            f"Dostawca nie udostępnia modelu agenta {agent_name} temu logowaniu. "
            f"Wybierz inny model w OpenClaw i w config.json agenta. Odpowiedź dostawcy: {reason}"
        )
