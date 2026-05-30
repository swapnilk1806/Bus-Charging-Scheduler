# Architecture

## Approach

The scheduler uses two layers:

1. **Plan selection** — For each bus, enumerate feasible station sequences (route order, every leg ≤ 240 km). Prefer minimum number of charges; alternate plans by direction to spread load; refine with one-pass coordinate descent against a weighted objective.
2. **Charger simulation** — Event-driven queue: charge requests enter a min-heap by arrival time; ties break via **pluggable soft rules** × scenario weights. One charger per station; 25-minute sessions; delays propagate to later charges on the same bus.

This fits the problem because:

- Hard constraints (range, route order, single charger) are enforced by construction or simulation.
- Soft goals (individual wait, operator fairness, network time) are tunable without touching the engine.
- Growth in buses/stations is data-driven YAML + same algorithms.

## Data structure

### Scenario YAML (input)

A scenario is self-contained:

```yaml
id, name, description
simulation_date          # optional anchor for departure times
route: { stops, segments, endpoints }
physics: { battery_range_km, speed_kmh }
weights: { individual, operator, overall }
stations: [{ id, stop, chargers, charge_duration_min }]
buses: [{ id, operator, direction, departure }]
```

- **direction**: `forward` (Bengaluru→Kochi) or `reverse` (Kochi→Bengaluru) — not hard-coded city names in code.
- **Route** is ordered stops + segment list — not a fixed 5-segment assumption in Python.
- **Stations** reference `stop` names on the route; charger count is per station.

### Schedule output (in memory)

- `BusTimeline`: bus id, operator, direction, departure, `charging_stations`, list of `ChargeEvent` (arrival, wait, charge start/end), final arrival, total wait.
- `station_queues`: per `station_id`, ordered list of who charged when.

## Framework diagram

```mermaid
flowchart LR
  YAML[scenario YAML] --> Loader
  Loader --> Scenario
  Scenario --> Plans[feasible plans]
  Plans --> Optimizer[plan optimizer]
  Optimizer --> Sim[event simulator]
  Rules[rules registry] --> Sim
  Sim --> Result[ScheduleResult]
  Result --> UI[Streamlit]
```

## Anticipated changes (data-only or small registration)

| Future change | How design handles it |
|---------------|------------------------|
| New route / segment lengths | Edit `route.segments` in YAML; cumulative distances recompute |
| New charging station (e.g. E) | Add stop to `route.stops` + segment; add `stations` entry |
| More chargers at one stop | Set `chargers: 2` on station (engine extension: track N parallel slots — field already in model) |
| New operator | Use new `operator` string on buses — no enum in code |
| Different bus count / asymmetric directions | Change `buses` list only (Scenario 3 pattern) |
| Per-scenario weights | `weights` block in YAML (Scenario 4: `operator: 2.0`) |
| Faster/slower road speed | `physics.speed_kmh` |
| Longer/shorter charge time | `charge_duration_min` per station |
| Priority operator or bus | New `SoftRule` + optional YAML flags on bus |
| Time-of-day electricity cost | New `SoftRule` scoring by `arrival.hour` |
| Multiple routes sharing stations | Multiple scenario files or future `route_id` on station; stations already keyed by stop name |
| Driver shift limits | New `HardRule` checking cumulative driving time on timeline |
| New soft objective | Add weight field to `Weights` + YAML + new `SoftRule` with `weight_key` |

## Change a weight (example)

In `scenarios/scenario_04.yaml`:

```yaml
weights:
  individual: 1.0
  operator: 2.0
  overall: 1.0
```

Higher `operator` increases priority for buses whose operator already has high average wait, spreading pain across fleets (visible in per-station order for KPN-heavy BK traffic).

## Add a new rule (example)

```python
# src/rules.py
class MinimizeWaitRule(SoftRule):
    name = "minimize_wait"
    weight_key = "individual"

    def applies(self, scenario):
        return True

    def score(self, ctx, scenario):
        return ctx.wait_so_far_min + (ctx.arrival.hour - 19) * 0.1

SOFT_RULES.append(MinimizeWaitRule())
```

Register once; engine unchanged.

## Assumptions

1. **60 km/h** everywhere → minutes = km.
2. **Full charge** at origin and after every charge (240 km range reset).
3. **No scheduling** at Bengaluru/Kochi depots (only A–D).
4. Buses never overtake; order along route is fixed by departure and simulation.
5. When two buses arrive at the same instant, charger order uses weighted soft-rule priority (lower score first).
6. Plan optimization considers only **minimum-length** feasible plans (2 charges for 540 km / 240 km range) to keep runtime predictable; 3+ charge plans remain in `feasible_charging_plans` if range rules tighten.
7. Scenario 3 intentionally has **14 buses**, not 20.

## What’s not done

- Multi-charger simulation (data field exists; logic assumes 1 busy slot per station — extend simulator to N slots).
- Cross-route station sharing in one run (single route per scenario today).
- Persistent API / database (in-memory per Streamlit session).

## Correctness checks

After simulation, `RangeLimitRule` validates every driving leg in the chosen plan. Invalid plans cannot be selected if they appear in the feasible set.
