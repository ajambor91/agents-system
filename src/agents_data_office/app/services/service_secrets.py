"""Passwords between the services, and between them and their databases; nobody types them and nothing prints them."""
from __future__ import annotations

import secrets
from pathlib import Path

SECRETS = "secrets"


class ServiceSecrets:
    """One directory per container, so that each is given only what it needs (docker-compose.yml).

    The files are readable inside the containers, whatever account runs there;
    on this machine the directory above them keeps everybody but root out.
    """

    def __init__(self, office_directory: Path) -> None:
        self._directory = office_directory / SECRETS

    def create_missing(self) -> bool:
        """A database and its user get the same password in the same step, or keep the one they have."""
        self._directory.mkdir(mode=0o700, exist_ok=True)
        self._directory.chmod(0o700)
        created = [self._mongo_user(user, service, database) for user, service, database in
                   (("root", None, "admin"), ("office", "authorization_officium", "office"), ("data", "mail_ministerium", "appdb"),
                    # Its databases are the agents', one for each; this one it only logs in to.
                    ("silva_rerum", "silva_rerum_cancellaria", "admin"))]
        created += [self._redis(server, port, client) for server, port, client in
                    (("redis-streams", 6380, "redis-streams/client"), ("redis-cache", 6379, "redis-cache/client"), ("redis-index", 6381, "metrica_regni_cancellaria"))]
        created.append(self._shared("silva_rerum_cancellaria/metrica.password", "metrica_regni_cancellaria/feed.password"))
        return any(created)

    def _mongo_user(self, user: str, service: str | None, database: str) -> bool:
        password = secrets.token_urlsafe(32)
        files = {f"mongodb/{user}.password": password}
        if service is not None:
            files[f"{service}/mongo.url"] = f"mongodb://{user}:{password}@mongodb:27017/{database}?authSource=admin"
        return self._write_together(files)

    def _redis(self, server: str, port: int, client: str) -> bool:
        password = secrets.token_urlsafe(32)
        return self._write_together({f"{server}/server/redis.conf": f"requirepass {password}",
                                     f"{client}/redis.url": f"redis://:{password}@{server}:{port}"})

    def _shared(self, *files: str) -> bool:
        """Between two services that talk without an agent."""
        password = secrets.token_urlsafe(32)
        return self._write_together(dict.fromkeys(files, password))

    def _write_together(self, files: dict[str, str]) -> bool:
        paths = [self._directory / name for name in files]
        if all(path.is_file() for path in paths):
            return False
        for path, content in zip(paths, files.values()):
            for directory in reversed(path.relative_to(self._directory).parents[:-1]):
                (self._directory / directory).mkdir(exist_ok=True)
                (self._directory / directory).chmod(0o755)
            path.unlink(missing_ok=True)
            path.write_text(content + "\n", encoding="ascii")
            path.chmod(0o444)
        return True
