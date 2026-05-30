"""Generate feasible charging station sequences."""

from __future__ import annotations

from itertools import combinations

from src.models import Direction, Physics, Route
from src.route_utils import charging_stops_in_order, cumulative_distances


def feasible_charging_plans(
    route: Route,
    direction: Direction,
    physics: Physics,
    max_charges: int = 4,
) -> list[tuple[str, ...]]:
    """
    All station subsets (in route order) where every leg between charges <= range.

    Origin starts full; each charge restores full range.
    """
    stops = charging_stops_in_order(route, direction)
    cum = cumulative_distances(route, direction)
    origin = list(route.stops if direction == Direction.FORWARD else reversed(route.stops))[0]
    destination = list(route.stops if direction == Direction.FORWARD else reversed(route.stops))[-1]
    total = cum[destination]
    max_range = physics.battery_range_km

    feasible: list[tuple[str, ...]] = []

    for r in range(1, min(max_charges, len(stops)) + 1):
        for combo in combinations(stops, r):
            plan = tuple(combo)
            if _plan_is_feasible(origin, destination, plan, cum, max_range):
                feasible.append(plan)

    # Prefer fewer charges (less downtime), then lexicographic
    feasible.sort(key=lambda p: (len(p), p))
    return feasible


def _plan_is_feasible(
    origin: str,
    destination: str,
    plan: tuple[str, ...],
    cum: dict[str, float],
    max_range: float,
) -> bool:
    """Check each driving leg between charges respects range."""
    legs: list[tuple[str, str]] = []
    prev = origin
    for stop in plan:
        legs.append((prev, stop))
        prev = stop
    legs.append((prev, destination))

    for a, b in legs:
        dist = cum[b] - cum[a]
        if dist > max_range + 1e-9:
            return False
    return True


def default_plan(
    route: Route,
    direction: Direction,
    physics: Physics,
) -> tuple[str, ...]:
    """Prefer minimal charges; tie-break toward evenly spaced stations."""
    plans = feasible_charging_plans(route, direction, physics)
    if not plans:
        raise RuntimeError("No feasible charging plan for route/direction")

    # Among plans with fewest charges, pick stations spread along route
    min_len = len(plans[0])
    candidates = [p for p in plans if len(p) == min_len]
    cum = cumulative_distances(route, direction)
    dest = list(cum.keys())[-1]

    def spread_score(plan: tuple[str, ...]) -> float:
        positions = [0.0] + [cum[s] for s in plan] + [cum[dest]]
        gaps = [positions[i + 1] - positions[i] for i in range(len(positions) - 1)]
        return max(gaps) - min(gaps)  # lower = more even

    return min(candidates, key=spread_score)
