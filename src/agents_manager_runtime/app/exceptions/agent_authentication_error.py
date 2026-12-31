class AgentAuthenticationError(Exception):
    """The model provider refused the agent's turn: OpenClaw sent no valid login."""

    def __init__(self, agent_name: str, reason: str):
        self.agent_name = agent_name
        super().__init__(
            f"OpenClaw nie ma ważnego logowania do dostawcy modelu agenta {agent_name}; "
            f"powłoka agenta nie ma na to wpływu. Zaloguj agenta: asystem agents login -n {agent_name}; "
            f"stan logowania: asystem agents login-status -n {agent_name}. "
            f"Odpowiedź dostawcy: {reason}"
        )
