"""Domain models for routes, buses, and schedules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any


class Direction(str, Enum):
    FORWARD = "forward"  # first endpoint -> last endpoint
    REVERSE = "reverse"


@dataclass(frozen=True)
class Segment:
    from_stop: str
    to_stop: str
    distance_km: float


@dataclass(frozen=True)
class Route:
    """Ordered stops and segment distances."""

    id: str
    name: str
    stops: tuple[str, ...]
    segments: tuple[Segment, ...]
    endpoints: tuple[str, str]  # (origin_slow_charge, destination_slow_charge)

    @property
    def total_distance_km(self) -> float:
        return sum(s.distance_km for s in self.segments)

    def charging_stations(self) -> tuple[str, ...]:
        """Intermediate stops that may host schedulable chargers."""
        return self.stops[1:-1]


@dataclass(frozen=True)
class Station:
    id: str
    stop_name: str
    chargers: int = 1
    charge_duration_min: float = 25.0
    charge_to_full: bool = True


@dataclass(frozen=True)
class Physics:
    battery_range_km: float = 240.0
    speed_kmh: float = 60.0

    @property
    def minutes_per_km(self) -> float:
        return 60.0 / self.speed_kmh


@dataclass(frozen=True)
class Weights:
    individual: float = 1.0
    operator: float = 1.0
    overall: float = 1.0


@dataclass(frozen=True)
class BusSpec:
    id: str
    operator: str
    direction: Direction
    departure: datetime


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    description: str
    route: Route
    stations: tuple[Station, ...]
    physics: Physics
    weights: Weights
    buses: tuple[BusSpec, ...]
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass
class ChargeEvent:
    station_id: str
    stop_name: str
    arrival: datetime
    wait_min: float
    charge_start: datetime
    charge_end: datetime


@dataclass
class BusTimeline:
    bus_id: str
    operator: str
    direction: Direction
    departure: datetime
    charging_stations: tuple[str, ...]
    events: list[ChargeEvent]
    arrival: datetime
    total_travel_min: float
    total_wait_min: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "bus_id": self.bus_id,
            "operator": self.operator,
            "direction": self.direction.value,
            "departure": self.departure.isoformat(),
            "charging_stations": list(self.charging_stations),
            "arrival": self.arrival.isoformat(),
            "total_travel_min": round(self.total_travel_min, 1),
            "total_wait_min": round(self.total_wait_min, 1),
            "events": [
                {
                    "station": e.station_id,
                    "stop": e.stop_name,
                    "arrival": e.arrival.isoformat(),
                    "wait_min": round(e.wait_min, 1),
                    "charge_start": e.charge_start.isoformat(),
                    "charge_end": e.charge_end.isoformat(),
                }
                for e in self.events
            ],
        }


@dataclass
class StationSlot:
    bus_id: str
    operator: str
    arrival: datetime
    charge_start: datetime
    charge_end: datetime
    wait_min: float


@dataclass
class ScheduleResult:
    scenario_id: str
    timelines: list[BusTimeline]
    station_queues: dict[str, list[StationSlot]]
    metrics: dict[str, float]
    valid: bool
    validation_errors: list[str]
