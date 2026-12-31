"""Read Compose YAML without running Docker or evaluating configuration."""
from collections.abc import Mapping
from pathlib import Path
import re
from typing import Any

import yaml

from ._parser import _compose
from .models import ComposeData


_VARIABLE = re.compile(r"\$(?:\$|\{([^}]*)\})")


class ComposeLoader:
    @staticmethod
    def loadYaml(path: Path | str, variables: Mapping[str, str] | None = None) -> ComposeData:
        """Read a UTF-8 file; propagate file, YAML and model-shape errors.

        variables: values of ${NAME} in the file, and nothing else, so never the
        process's environment; an unknown name is an error and $$ means $.
        Without variables the text stays as it is.
        """
        with Path(path).open("r", encoding="utf-8") as stream:
            document = yaml.safe_load(stream)
        return _compose(document if variables is None else _expand(document, variables))


def _expand(value: Any, variables: Mapping[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: _expand(item, variables) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand(item, variables) for item in value]
    return _VARIABLE.sub(lambda match: _value(match, variables), value) if isinstance(value, str) else value


def _value(match: re.Match[str], variables: Mapping[str, str]) -> str:
    if match[0] == "$$":
        return "$"
    if match[1] not in variables:
        raise ValueError(f"Unknown variable in Compose: {match[0]}")
    return variables[match[1]]
