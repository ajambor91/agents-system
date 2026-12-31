from __future__ import annotations
import argparse
from abc import ABC, abstractmethod

class CommandBase(ABC):
    @abstractmethod
    def execute(self, args: argparse.Namespace) -> int:
        pass
