"""Runtime names used in the modules manifest ("runtime": [...]) and their sockets.

A runtime name is "main", "local" or the module_name of a module with "is_runtime": true.
"""

MAIN_RUNTIME = "main"
# The module runs in the console's own process, with the rights of whoever typed the command.
LOCAL_RUNTIME = "local"

# Runtime name -> Configuration variable holding its socket path.
RUNTIME_SOCKET_VARIABLES = {
    MAIN_RUNTIME: "SYSTEM_AGENT_RUNTIME_SOCKET",
    "agents_manager_runtime": "SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET",
    # agents_data_backend is its own runtime ("is_runtime": true): root, for Docker.
    "agents_data_backend": "SYSTEM_DOCKER_RUNTIME_SOCKET",
    # agents_shell is its own runtime: root, runs commands as the calling user.
    "agents_shell": "SYSTEM_SHELL_RUNTIME_SOCKET",
    # agents_services_runtime is its own runtime, without root: signs for the agents.
    "agents_services_runtime": "SYSTEM_SERVICES_RUNTIME_SOCKET",
}
