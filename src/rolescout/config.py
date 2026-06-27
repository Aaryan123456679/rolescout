"""Typed access to config.yaml.

Kept as a light wrapper over the parsed dict: strongly-typed accessors for the
hot paths, dict fallback for the long keyword tables. Loaded once, passed by
reference (no global mutable state).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SourceCfg:
    name: str
    enabled: bool
    actor_id: str
    results_per_query: int


class Config:
    def __init__(self, raw: dict[str, Any]) -> None:
        self._raw = raw
        self._validate()

    # ---- construction ------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path) -> "Config":
        p = Path(path)
        if not p.exists():
            raise ConfigError(f"Config file not found: {p}")
        with p.open("r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}
        return cls(raw)

    def _validate(self) -> None:
        total = sum(self.weights.values())
        if abs(total - 1.0) > 1e-6:
            raise ConfigError(f"Scoring weights must sum to 1.0, got {total:.4f}")
        required = ["weights", "compensation", "companies", "location_scores"]
        for key in required:
            if key not in self._raw:
                raise ConfigError(f"Missing required config section: {key}")

    # ---- typed accessors ---------------------------------------------------
    @property
    def shortlist_size(self) -> int:
        return int(self._raw.get("shortlist_size", 40))

    @property
    def sources(self) -> list[SourceCfg]:
        out = []
        for s in self._raw.get("sources", []):
            out.append(
                SourceCfg(
                    name=s["name"],
                    enabled=bool(s.get("enabled", True)),
                    actor_id=s["actor_id"],
                    results_per_query=int(s.get("results_per_query", 50)),
                )
            )
        return out

    @property
    def weights(self) -> dict[str, float]:
        return {k: float(v) for k, v in self._raw["weights"].items()}

    @property
    def search(self) -> dict[str, Any]:
        return self._raw.get("search", {})

    @property
    def compensation(self) -> dict[str, Any]:
        return self._raw["compensation"]

    @property
    def companies(self) -> dict[str, list[str]]:
        return self._raw["companies"]

    @property
    def exclusions(self) -> dict[str, list[str]]:
        return self._raw.get("exclusions", {})

    @property
    def location_scores(self) -> dict[str, float]:
        return {k: float(v) for k, v in self._raw["location_scores"].items()}

    @property
    def technical_keywords(self) -> dict[str, list[str]]:
        return self._raw.get("technical_keywords", {})

    @property
    def growth_keywords(self) -> dict[str, list[str]]:
        return self._raw.get("growth_keywords", {})

    @property
    def mba_bonus(self) -> dict[str, Any]:
        return self._raw.get("mba_bonus", {"enabled": False})

    def get(self, key: str, default: Any = None) -> Any:
        return self._raw.get(key, default)
