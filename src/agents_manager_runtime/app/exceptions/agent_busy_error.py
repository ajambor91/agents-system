class AgentBusyError(RuntimeError):
    """The requested work would collide with work that is still running."""
