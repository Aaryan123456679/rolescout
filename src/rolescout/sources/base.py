"""JobSource interface (Interface Segregation + Dependency Inversion).

The pipeline depends only on this abstraction, never on Apify directly. Swapping
in an Indeed-MCP source, a CSV source, or a mock for tests requires no pipeline
change (Open/Closed).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable

from rolescout.models import JobPosting


class JobSource(ABC):
    name: str

    @abstractmethod
    def fetch(self, titles: Iterable[str], locations: Iterable[str]) -> list[JobPosting]:
        """Return normalized postings for the given title/location matrix."""
        raise NotImplementedError
