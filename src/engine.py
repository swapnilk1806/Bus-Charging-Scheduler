"""Charging scheduler: plan selection + event-driven charger simulation."""

from __future__ import annotations

import heapq
from datetime import datetime, timedelta

from src.models import (
    BusSpec,
    BusTimeline,
    ChargeEvent,
    ScheduleResult,
    Scenario,
    StationSlot,
)
from src.plans import default_plan, feasible_charging_plans
from src.route_utils import cumulative_distances, distance_between, ordered_stops
from src.rules import HARD_RULES, SchedulingContext, priority_score


def schedule(scenario: Scenario) -> ScheduleResult:
    """Build charging plans and simulate charger queues for all buses."""
    feasible: dict[str, list[tuple[str, ...]]] = {}
    for bus in scenario.buses:
        all_plans = feasible_charging_plans(scenario.route, bus.direction, scenario.physics)
        feasible[bus.id] = _shortlist_plans(all_plans)

    plans = _initial_plans(scenario, feasible)
    plans = _optimize_plans(scenario, plans, feasible)
    timelines = _simulate_all(scenario, plans)
    station_queues = _build_station_queues(timelines)
    errors = _validate(scenario, plans)

    return ScheduleResult(
        scenario_id=scenario.id,
        timelines=timelines,
        station_queues=station_queues,
        metrics=_compute_metrics(timelines),
        valid=len(errors) == 0,
        validation_errors=errors,
    )


def _shortlist_plans(plans: list[tuple[str, ...]]) -> list[tuple[str, ...]]:
    """Keep minimum-charge plans only (typically 2 for this route)."""
    if not plans:
        return []
    min_len = len(plans[0])
    return [p for p in plans if len(p) == min_len]


def _initial_plans(
    scenario: Scenario,
    feasible: dict[str, list[tuple[str, ...]]],
) -> dict[str, tuple[str, ...]]:
    """Alternate between feasible plans per direction to spread station load."""
    plans: dict[str, tuple[str, ...]] = {}
    alt: dict = {}
    for bus in sorted(scenario.buses, key=lambda b: b.departure):
        options = feasible[bus.id] or [
            default_plan(scenario.route, bus.direction, scenario.physics)
        ]
        n = alt.get(bus.direction, 0)
        plans[bus.id] = options[n % len(options)]
        alt[bus.direction] = n + 1
    return plans


def _optimize_plans(
    scenario: Scenario,
    plans: dict[str, tuple[str, ...]],
    feasible: dict[str, list[tuple[str, ...]]],
) -> dict[str, tuple[str, ...]]:
    """One-pass coordinate descent over shortlisted plans."""
    best_cost = _objective(scenario, _simulate_all(scenario, plans))

    for bus in sorted(scenario.buses, key=lambda b: b.departure):
        current = plans[bus.id]
        for alt in feasible[bus.id]:
            if alt == current:
                continue
            trial = {**plans, bus.id: alt}
            cost = _objective(scenario, _simulate_all(scenario, trial))
            if cost < best_cost - 1e-6:
                plans = trial
                best_cost = cost
                current = alt

    return plans


def _objective(scenario: Scenario, timelines: list[BusTimeline]) -> float:
    w = scenario.weights
    waits = [t.total_wait_min for t in timelines]
    max_wait = max(waits) if waits else 0.0
    total_wait = sum(waits)

    op_waits: dict[str, list[float]] = {}
    for t in timelines:
        op_waits.setdefault(t.operator, []).append(t.total_wait_min)
    op_penalty = sum(max(v) - min(v) for v in op_waits.values() if len(v) > 1)

    arrivals = [t.arrival.timestamp() for t in timelines]
    span_h = (max(arrivals) - min(arrivals)) / 3600.0 if arrivals else 0.0

    return w.individual * max_wait + w.operator * op_penalty + w.overall * (
        total_wait / 60.0 + span_h
    )


def _simulate_all(
    scenario: Scenario,
    plans: dict[str, tuple[str, ...]],
) -> list[BusTimeline]:
    """
    Event-driven simulation: charge requests processed in arrival-time order.

  Tie-breaking at the same timestamp uses weighted soft-rule priority.
    """
    station_by_stop = {s.stop_name: s for s in scenario.stations}
    mpk = scenario.physics.minutes_per_km
    route = scenario.route

    operator_wait: dict[str, float] = {}
    operator_counts: dict[str, int] = {}
    for b in scenario.buses:
        operator_counts[b.operator] = operator_counts.get(b.operator, 0) + 1

    wait_accum: dict[str, float] = {b.id: 0.0 for b in scenario.buses}
    charger_free: dict[str, datetime] = {}
    network_end: datetime | None = None

    # heap entries: (arrival, priority, seq, bus_id, charge_idx)
    heap: list[tuple[datetime, float, int, str, int]] = []
    seq = 0
    bus_by_id = {b.id: b for b in scenario.buses}

    for bus in scenario.buses:
        plan = plans[bus.id]
        arr = _arrival_at_charge(route, bus, plan, 0, bus.departure, mpk)
        if arr is not None:
            pr = _priority(bus, plan, 0, arr, wait_accum, operator_wait, operator_counts, network_end, station_by_stop, scenario)
            heapq.heappush(heap, (arr, pr, seq, bus.id, 0))
            seq += 1

    resolved: dict[str, dict[int, ChargeEvent]] = {}

    while heap:
        arr, _, _, bus_id, idx = heapq.heappop(heap)
        bus = bus_by_id[bus_id]
        plan = plans[bus_id]
        stop = plan[idx]
        st = station_by_stop[stop]

        free_at = charger_free.get(st.id, arr)
        charge_start = arr if free_at <= arr else free_at
        wait_min = max(0.0, (charge_start - arr).total_seconds() / 60.0)
        charge_end = charge_start + timedelta(minutes=st.charge_duration_min)

        wait_accum[bus_id] += wait_min
        operator_wait[bus.operator] = operator_wait.get(bus.operator, 0.0) + wait_min
        charger_free[st.id] = charge_end
        network_end = charge_end if network_end is None else max(network_end, charge_end)

        resolved.setdefault(bus_id, {})[idx] = ChargeEvent(
            station_id=st.id,
            stop_name=stop,
            arrival=arr,
            wait_min=wait_min,
            charge_start=charge_start,
            charge_end=charge_end,
        )

        next_idx = idx + 1
        if next_idx < len(plan):
            next_arr = _arrival_at_charge(route, bus, plan, next_idx, charge_end, mpk)
            if next_arr is not None:
                pr = _priority(
                    bus, plan, next_idx, next_arr, wait_accum, operator_wait,
                    operator_counts, network_end, station_by_stop, scenario,
                )
                heapq.heappush(heap, (next_arr, pr, seq, bus_id, next_idx))
                seq += 1

    timelines: list[BusTimeline] = []
    for bus in sorted(scenario.buses, key=lambda b: b.departure):
        plan = plans[bus.id]
        events = [resolved[bus.id][i] for i in range(len(plan))]
        arrival = _final_arrival(scenario, bus, plan, events)
        timelines.append(
            BusTimeline(
                bus_id=bus.id,
                operator=bus.operator,
                direction=bus.direction,
                departure=bus.departure,
                charging_stations=plan,
                events=events,
                arrival=arrival,
                total_travel_min=(arrival - bus.departure).total_seconds() / 60.0,
                total_wait_min=sum(e.wait_min for e in events),
            )
        )
    return timelines


def _arrival_at_charge(
    route,
    bus: BusSpec,
    plan: tuple[str, ...],
    idx: int,
    from_time: datetime,
    mpk: float,
) -> datetime | None:
    """When the bus reaches plan[idx] given it left `from_time` from previous stop."""
    if idx >= len(plan):
        return None
    stops = ordered_stops(route, bus.direction)
    if idx == 0:
        prev = stops[0]
    else:
        prev = plan[idx - 1]
        from_time = from_time  # already charge_end of previous
    stop = plan[idx]
    d = distance_between(route, prev, stop, bus.direction)
    return from_time + timedelta(minutes=d * mpk)


def _priority(
    bus, plan, idx, arr, wait_accum, operator_wait, operator_counts, network_end, station_by_stop, scenario
) -> float:
    stop = plan[idx]
    st = station_by_stop[stop]
    ctx = SchedulingContext(
        bus=bus,
        station_id=st.id,
        arrival=arr,
        wait_so_far_min=wait_accum[bus.id],
        operator_wait_totals=dict(operator_wait),
        operator_bus_counts=dict(operator_counts),
        network_charge_end=network_end,
    )
    return priority_score(ctx, scenario)


def _final_arrival(
    scenario: Scenario,
    bus: BusSpec,
    plan: tuple[str, ...],
    events: list[ChargeEvent],
) -> datetime:
    route = scenario.route
    mpk = scenario.physics.minutes_per_km
    stops = ordered_stops(route, bus.direction)
    dest = stops[-1]
    t = events[-1].charge_end if events else bus.departure
    prev = plan[-1] if plan else stops[0]
    d = distance_between(route, prev, dest, bus.direction)
    return t + timedelta(minutes=d * mpk)


def _build_station_queues(timelines: list[BusTimeline]) -> dict[str, list[StationSlot]]:
    queues: dict[str, list[StationSlot]] = {}
    for tl in timelines:
        for ev in tl.events:
            queues.setdefault(ev.station_id, []).append(
                StationSlot(
                    bus_id=tl.bus_id,
                    operator=tl.operator,
                    arrival=ev.arrival,
                    charge_start=ev.charge_start,
                    charge_end=ev.charge_end,
                    wait_min=ev.wait_min,
                )
            )
    for sid in queues:
        queues[sid].sort(key=lambda s: s.charge_start)
    return queues


def _validate(scenario: Scenario, plans: dict[str, tuple[str, ...]]) -> list[str]:
    errors: list[str] = []
    cum_cache: dict = {}

    for bus in scenario.buses:
        plan = plans[bus.id]
        dkey = bus.direction
        if dkey not in cum_cache:
            cum_cache[dkey] = cumulative_distances(scenario.route, dkey)
        cum = cum_cache[dkey]
        stops = ordered_stops(scenario.route, bus.direction)
        origin, dest = stops[0], stops[-1]
        prev = origin
        for s in plan:
            dist = cum[s] - cum[prev]
            for rule in HARD_RULES:
                if rule.applies(scenario):
                    msg = rule.check(scenario, dist, list(plan))
                    if msg:
                        errors.append(f"{bus.id}: {msg}")
            prev = s
        dist = cum[dest] - cum[prev]
        for rule in HARD_RULES:
            if rule.applies(scenario):
                msg = rule.check(scenario, dist, list(plan))
                if msg:
                    errors.append(f"{bus.id}: {msg}")

    return errors


def _compute_metrics(timelines: list[BusTimeline]) -> dict[str, float]:
    waits = [t.total_wait_min for t in timelines]
    return {
        "max_wait_min": max(waits) if waits else 0.0,
        "total_wait_min": sum(waits),
        "avg_wait_min": sum(waits) / len(waits) if waits else 0.0,
        "bus_count": float(len(timelines)),
    }
