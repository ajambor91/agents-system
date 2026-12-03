"""Stack-wide constants; nothing here knows which applications the compose file runs."""
from __future__ import annotations

from pathlib import Path

APP_NAME: str = "agents_data_backend"

DOCKER_FILES_DIR: Path = Path(__file__).resolve().parent / "docker_files"
COMPOSE_FILE_NAME: str = "docker-compose.yml"

LABEL_PREFIX: str = "com.agents-system"

DEFAULT_STOP_TIMEOUT_SECONDS: int = 10
DEFAULT_HEALTH_TIMEOUT_SECONDS: int = 120
HEALTH_POLL_SECONDS: float = 1.0
