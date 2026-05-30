"""Pluggable scheduling rules (hard constraints and soft scoring)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.models import BusSpec, Scenario, Weights


@dataclass
class SchedulingContext:
    """Mutable state visible to rules during simulation."""

    bus: BusSpec
    station_id: str
    arrival: datetime
    wait_so_far_min: float
    operator_wait_totals: dict[str, float]
    operator_bus_counts: dict[str, int]
    network_charge_end: datetime | None  # latest charger release across network


class Rule(ABC):
    """Base class for hard and soft rules."""

    name: str = "rule"

    @abstractmethod
    def applies(self, scenario: "Scenario") -> bool:
        ...


class HardRule(Rule):
    """Must never be violated; engine rejects invalid schedules."""

    @abstractmethod
    def check(
        self,
        scenario: "Scenario",
        leg_km: float,
        stations_visited: list[str],
    ) -> str | None:
        """Return error message if violated, else None."""
        ...


class SoftRule(Rule):
    """Contributes to queue priority / plan cost via score (lower = higher priority)."""

    weight_key: str  # maps to Weights field name

    @abstractmethod
    def score(self, ctx: SchedulingContext, scenario: "Scenario") -> float:
        ...


class RangeLimitRule(HardRule):
    name = "range_limit"

    def applies(self, scenario: "Scenario") -> bool:
        return True

    def check(
        self,
        scenario: "Scenario",
        leg_km: float,
        stations_visited: list[str],
    ) -> str | None:
        if leg_km > scenario.physics.battery_range_km + 1e-9:
            return (
                f"Leg {leg_km:.1f} km exceeds battery range "
                f"{scenario.physics.battery_range_km} km"
            )
        return None


class RouteOrderRule(HardRule):
    name = "route_order"

    def applies(self, scenario: "Scenario") -> bool:
        return True

    def check(
        self,
        scenario: "Scenario",
        leg_km: float,
        stations_visited: list[str],
    ) -> str | None:
        return None  # enforced structurally by plan generation


class IndividualWaitRule(SoftRule):
    name = "individual_wait"
    weight_key = "individual"

    def applies(self, scenario: "Scenario") -> bool:
        return True

    def score(self, ctx: SchedulingContext, scenario: "Scenario") -> float:
        return ctx.wait_so_far_min


class OperatorFairnessRule(SoftRule):
    name = "operator_fairness"
    weight_key = "operator"

    def applies(self, scenario: "Scenario") -> bool:
        return True

    def score(self, ctx: SchedulingContext, scenario: "Scenario") -> float:
        op = ctx.bus.operator
        count = max(ctx.operator_bus_counts.get(op, 1), 1)
        avg_wait = ctx.operator_wait_totals.get(op, 0.0) / count
        return avg_wait


class OverallMakespanRule(SoftRule):
    name = "overall_makespan"
    weight_key = "overall"

    def applies(self, scenario: "Scenario") -> bool:
        return True

    def score(self, ctx: SchedulingContext, scenario: "Scenario") -> float:
        if ctx.network_charge_end is None:
            return 0.0
        delta = (ctx.arrival - ctx.network_charge_end).total_seconds() / 60.0
        return max(0.0, -delta)  # buses arriving earlier get slight boost


# Registry — add new rules here
HARD_RULES: list[HardRule] = [
    RangeLimitRule(),
    RouteOrderRule(),
]

SOFT_RULES: list[SoftRule] = [
    IndividualWaitRule(),
    OperatorFairnessRule(),
    OverallMakespanRule(),
]


def priority_score(ctx: SchedulingContext, scenario: "Scenario") -> float:
    """Lower score = higher priority in charger queue."""
    w = scenario.weights
    total = 0.0
    for rule in SOFT_RULES:
        if not rule.applies(scenario):
            continue
        weight = getattr(w, rule.weight_key, 1.0)
        total += weight * rule.score(ctx, scenario)
    return total
