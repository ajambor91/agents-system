from .agent_runtime_apply_personality import AgentRuntimeApplyPersonality
from .agent_runtime_install import AgentRuntimeInstall
from .agent_runtime_remove import AgentRuntimeRemove
from .agent_runtime_tools import AgentRuntimeTools


class AgentRuntimeInstallAll(AgentRuntimeApplyPersonality, AgentRuntimeInstall, AgentRuntimeRemove, AgentRuntimeTools):
    """What the installer needs: install, identity, tools, and removal of leftovers."""
    pass
