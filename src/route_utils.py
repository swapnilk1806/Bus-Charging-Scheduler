"""Route distance and stop-order helpers."""

from __future__ import annotations

from src.models import Direction, Route


def ordered_stops(route: Route, direction: Direction) -> list[str]:
    return list(route.stops if direction == Direction.FORWARD else reversed(route.stops))


def cumulative_distances(route: Route, direction: Direction) -> dict[str, float]:
    """Km from trip origin (first stop in direction) to each stop."""
    stops = ordered_stops(route, direction)
    cum: dict[str, float] = {stops[0]: 0.0}
    for i in range(len(stops) - 1):
        d = segment_km(route, stops[i], stops[i + 1], direction)
        cum[stops[i + 1]] = cum[stops[i]] + d
    return cum


def segment_km(route: Route, a: str, b: str, direction: Direction) -> float:
    for seg in route.segments:
        if direction == Direction.FORWARD and seg.from_stop == a and seg.to_stop == b:
            return seg.distance_km
        if direction == Direction.REVERSE and seg.to_stop == a and seg.from_stop == b:
            return seg.distance_km
    raise ValueError(f"No segment {a} -> {b} for direction {direction}")


def distance_between(route: Route, from_stop: str, to_stop: str, direction: Direction) -> float:
    cum = cumulative_distances(route, direction)
    if from_stop not in cum or to_stop not in cum:
        raise ValueError(f"Stop not on route: {from_stop}, {to_stop}")
    if cum[to_stop] < cum[from_stop]:
        raise ValueError(f"{from_stop} must precede {to_stop} along route")
    return cum[to_stop] - cum[from_stop]


def charging_stops_in_order(route: Route, direction: Direction) -> list[str]:
    return [s for s in ordered_stops(route, direction)[1:-1]]
