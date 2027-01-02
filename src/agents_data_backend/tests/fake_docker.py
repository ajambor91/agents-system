"""In-memory Docker client built on the real docker SDK models."""
from __future__ import annotations

import itertools
from typing import Any

import docker
from docker.errors import NotFound
from docker.models.containers import Container
from docker.models.images import Image
from docker.models.networks import Network
from docker.models.volumes import Volume

_ids = itertools.count(1)


def _id() -> str:
    return f"{next(_ids):064x}"


class FakeContainer(Container):
    def __init__(self, store: FakeContainers, name: str, labels: dict[str, str], kwargs: dict[str, Any]):
        super().__init__(attrs={
            "Id": _id(),
            "Name": f"/{name}",
            "Config": {"Labels": dict(labels or {})},
            "State": {"Status": "created", "Restarting": False, "ExitCode": 0, "StartedAt": None},
            "RestartCount": 0,
        })
        self.store = store
        self.kwargs = kwargs
        self.networks: dict[str, list[str]] = {}

    def set_state(self, status: str, health: str | None = None, exit_code: int = 0) -> None:
        state = self.attrs["State"]
        state.update({"Status": status, "ExitCode": exit_code})
        if health is None:
            state.pop("Health", None)
        else:
            state["Health"] = {"Status": health}

    def start(self, **kwargs):
        self.store.events.append(("start", self.name))
        self.set_state("running", "healthy" if self.kwargs.get("healthcheck") else None)
        self.attrs["State"]["StartedAt"] = "2026-01-01T00:00:00Z"

    def stop(self, **kwargs):
        self.store.events.append(("stop", self.name))
        self.set_state("exited")

    def remove(self, **kwargs):
        self.store.events.append(("remove", self.name))
        del self.store.items[self.name]


class FakeContainers:
    def __init__(self):
        self.items: dict[str, FakeContainer] = {}
        self.events: list[tuple[str, str]] = []

    def get(self, name):
        if name not in self.items:
            raise NotFound(name)
        return self.items[name]

    def list(self, all=False, filters=None):
        wanted = dict(word.split("=", 1) for word in (filters or {}).get("label", []))
        return [item for item in self.items.values() if (all or item.status == "running") and wanted.items() <= item.labels.items()]

    def create(self, **kwargs):
        name = kwargs["name"]
        if name in self.items:
            raise docker.errors.APIError(f"Conflict: {name}")
        container = FakeContainer(self, name, kwargs.get("labels", {}), kwargs)
        self.items[name] = container
        self.events.append(("create", name))
        return container

    def add_foreign(self, name: str, labels: dict[str, str] | None = None, status: str = "running") -> FakeContainer:
        container = FakeContainer(self, name, labels or {}, {})
        container.set_state(status)
        self.items[name] = container
        return container


class FakeVolumes:
    def __init__(self):
        self.items: dict[str, Volume] = {}

    def get(self, name):
        if name not in self.items:
            raise NotFound(name)
        return self.items[name]

    def create(self, name, driver=None, driver_opts=None, labels=None):
        self.items[name] = Volume(attrs={"Name": name, "Labels": dict(labels or {})})
        return self.items[name]


class FakeNetwork(Network):
    def __init__(self, store: FakeNetworks, name: str, labels: dict[str, str], kwargs: dict[str, Any]):
        super().__init__(attrs={"Id": _id(), "Name": name, "Labels": dict(labels or {})})
        self.store = store
        self.kwargs = kwargs

    def connect(self, container, **kwargs):
        container.networks[self.name] = list(kwargs.get("aliases") or [])

    def disconnect(self, container, **kwargs):
        container.networks.pop(self.name, None)

    def remove(self):
        del self.store.items[self.name]


class FakeNetworks:
    def __init__(self):
        self.items: dict[str, FakeNetwork] = {}

    def get(self, name):
        if name not in self.items:
            raise NotFound(name)
        return self.items[name]

    def create(self, name, **kwargs):
        self.items[name] = FakeNetwork(self, name, kwargs.pop("labels", {}), kwargs)
        return self.items[name]


class FakeImages:
    def __init__(self):
        self.items: dict[str, Image] = {}
        self.builds: list[dict[str, Any]] = []
        self.pulls: list[str] = []

    def get(self, name):
        if name not in self.items:
            raise NotFound(name)
        return self.items[name]

    def _add(self, name: str, labels: dict[str, str] | None) -> Image:
        self.items[name] = Image(attrs={"Id": f"sha256:{_id()}", "RepoTags": [name], "Config": {"Labels": dict(labels or {})}})
        return self.items[name]

    def build(self, **kwargs):
        self.builds.append(kwargs)
        return self._add(kwargs["tag"], kwargs.get("labels")), iter(())

    def pull(self, repository, tag=None):
        name = f"{repository}:{tag}"
        self.pulls.append(name)
        return self._add(name, None)


class FakeDockerClient(docker.DockerClient):
    containers = None
    volumes = None
    networks = None
    images = None

    def __init__(self):  # no daemon connection
        self.containers = FakeContainers()
        self.volumes = FakeVolumes()
        self.networks = FakeNetworks()
        self.images = FakeImages()
