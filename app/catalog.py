"""Read-only versioned Steam Turbine OEM Baseline & Maintenance Runbook Catalog."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "turbine_runbooks.json"


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, Any]:
    """Load and cache the versioned read-only steam turbine runbook catalog."""
    raw = CATALOG_PATH.read_text(encoding="utf-8")
    data: dict[str, Any] = json.loads(raw)
    if "baselines" not in data or "runbooks" not in data:
        raise ValueError("Invalid turbine runbook catalog: missing baselines or runbooks")
    return data


def get_baselines() -> dict[str, float]:
    """Return OEM/ASME baseline threshold values."""
    return dict(load_catalog()["baselines"])


def match_runbooks(symptom_tags: list[str]) -> list[dict[str, Any]]:
    """Deterministically rank and return runbooks matching active symptom tags."""
    if not symptom_tags:
        return []
    tag_set = set(symptom_tags)
    scored: list[tuple[int, dict[str, Any]]] = []
    for rb in load_catalog()["runbooks"]:
        overlap = len(tag_set.intersection(rb.get("symptoms", [])))
        if overlap > 0:
            scored.append((overlap, rb))
    scored.sort(key=lambda item: (-item[0], item[1]["runbook_id"]))
    return [rb for _, rb in scored]
