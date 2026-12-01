"""Base class for source analyzers."""

from __future__ import annotations

from abc import ABC, abstractmethod

from mcp_forge.ir import ServerSpec


class BaseAnalyzer(ABC):
    """Analyzes a source and produces a ServerSpec."""

    @abstractmethod
    def analyze(self) -> ServerSpec:
        """Introspect the source and return a ServerSpec."""
        ...
