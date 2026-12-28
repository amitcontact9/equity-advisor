"""Adapter interface. Agents and the UI only ever see CompanyData / BenchmarkData,
so a paid feed (ICICIdirect Breeze, Choice FinX, TrueData) can be swapped in by
writing one new adapter class, without touching agents, scoring or UI."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, Any

from ..schema import CompanyData, BenchmarkData


class DataAdapter(ABC):
    name: str = "base"

    @abstractmethod
    def get_company(self, entry: Dict[str, Any]) -> CompanyData:
        """entry is one stock dict from config/universe.json"""

    @abstractmethod
    def get_benchmark(self) -> BenchmarkData:
        """Nifty 50 (or another benchmark) daily closes."""


class DataUnavailable(Exception):
    """Raised when a provider cannot serve a company at all."""
