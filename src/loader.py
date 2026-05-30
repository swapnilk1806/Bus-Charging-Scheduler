"""Load scenario definitions from YAML files."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from src.models import (
    BusSpec,
    Direction,
    Physics,
    Route,
    Scenario,
    Segment,
    Station,
    Weights,
)

SCENARIOS_DIR = Path(__file__).resolve().parent.parent / "scenarios"


def _parse_direction(value: str) -> Direction:
    v = value.strip().lower()
    if v in ("forward", "bengaluru→kochi", "bengaluru->kochi", "bk"):
        return Direction.FORWARD
    if v in ("reverse", "kochi→bengaluru", "kochi->bengaluru", "kb"):
        return Direction.REVERSE
    raise ValueError(f"Unknown direction: {value!r}")


def _parse_departure(value: str, base_date: str = "2025-01-01") -> datetime:
    if "T" in value or len(value) > 8:
        return datetime.fromisoformat(value)
    return datetime.fromisoformat(f"{base_date}T{value}:00")


def load_route(data: dict[str, Any]) -> Route:
    stops = tuple(data["stops"])
    segments = tuple(
        Segment(from_stop=s["from"], to_stop=s["to"], distance_km=float(s["km"]))
        for s in data["segments"]
    )
    endpoints = tuple(data.get("endpoints", (stops[0], stops[-1])))
    return Route(
        id=data.get("id", "main"),
        name=data.get("name", "Main route"),
        stops=stops,
        segments=segments,
        endpoints=endpoints,  # type: ignore[arg-type]
    )


def load_scenario(path: Path | str) -> Scenario:
    path = Path(path)
    with path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    route = load_route(raw["route"])
    physics = Physics(**raw.get("physics", {}))
    weights = Weights(**raw.get("weights", {}))

    stations = tuple(
        Station(
            id=s["id"],
            stop_name=s["stop"],
            chargers=int(s.get("chargers", 1)),
            charge_duration_min=float(s.get("charge_duration_min", 25.0)),
        )
        for s in raw.get("stations", [])
    )

    base_date = raw.get("simulation_date", "2025-01-01")
    buses = tuple(
        BusSpec(
            id=b["id"],
            operator=b["operator"].lower(),
            direction=_parse_direction(b["direction"]),
            departure=_parse_departure(b["departure"], base_date),
        )
        for b in raw["buses"]
    )

    return Scenario(
        id=raw["id"],
        name=raw["name"],
        description=raw.get("description", ""),
        route=route,
        stations=stations,
        physics=physics,
        weights=weights,
        buses=buses,
        raw=raw,
    )


def list_scenarios(directory: Path | None = None) -> list[Path]:
    directory = directory or SCENARIOS_DIR
    return sorted(directory.glob("scenario_*.yaml"))


def load_all_scenarios(directory: Path | None = None) -> dict[str, Scenario]:
    return {p.stem: load_scenario(p) for p in list_scenarios(directory)}
