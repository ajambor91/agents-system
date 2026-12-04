from .agent_runtime_apply_personality import AgentRuntimeApplyPersonality
from .agent_runtime_install import AgentRuntimeInstall
from .agent_runtime_remove import AgentRuntimeRemove


class AgentRuntimeInstallAll(AgentRuntimeApplyPersonality, AgentRuntimeInstall, AgentRuntimeRemove):
    """What the installer needs: install, identity, and removal of leftovers."""
    pass
