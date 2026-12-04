"""Runtime names used in the modules manifest ("runtime": [...]) and their sockets.

A runtime name is "main" or the module_name of a module with "is_runtime": true.
"""

MAIN_RUNTIME = "main"

# Runtime name -> Configuration variable holding its socket path.
RUNTIME_SOCKET_VARIABLES = {
    MAIN_RUNTIME: "SYSTEM_AGENT_RUNTIME_SOCKET",
    "agents_manager_runtime": "SYSTEM_AGENT_MANAGER_RUNTIME_SOCKET",
    # agents_data_backend is its own runtime ("is_runtime": true): root, for Docker.
    "agents_data_backend": "SYSTEM_DOCKER_RUNTIME_SOCKET",
    # agents_shell is its own runtime: root, runs commands as the calling user.
    "agents_shell": "SYSTEM_SHELL_RUNTIME_SOCKET",
}
