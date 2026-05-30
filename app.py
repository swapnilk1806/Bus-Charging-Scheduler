"""Streamlit UI for the bus charging scheduler."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.engine import schedule
from src.loader import list_scenarios, load_scenario
from src.models import Direction, ScheduleResult, Scenario

st.set_page_config(page_title="Bus Charging Scheduler", layout="wide")
st.title("Bus Charging Scheduler")
st.caption("Bengaluru ↔ Kochi · 4 charging stations · tunable weights")


@st.cache_data(show_spinner="Scheduling…")
def run_schedule(scenario_path: str) -> tuple[Scenario, ScheduleResult]:
    scenario = load_scenario(scenario_path)
    result = schedule(scenario)
    return scenario, result


scenario_paths = list_scenarios()
labels: list[str] = []
path_by_label: dict[str, str] = {}
for p in scenario_paths:
    sc = load_scenario(p)
    labels.append(sc.name)
    path_by_label[sc.name] = str(p)

choice = st.selectbox("Scenario", labels, index=0)
scenario, result = run_schedule(path_by_label[choice])

if not result.valid:
    st.error("Schedule validation failed")
    for err in result.validation_errors:
        st.write(f"- {err}")
else:
    st.success(
        f"Valid schedule · {int(result.metrics['bus_count'])} buses · "
        f"max wait {result.metrics['max_wait_min']:.1f} min · "
        f"total wait {result.metrics['total_wait_min']:.1f} min"
    )

tab_input, tab_buses, tab_stations = st.tabs(
    ["Scenario input", "Per-bus timetable", "Per-station view"]
)

with tab_input:
    st.subheader(scenario.name)
    st.write(scenario.description)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Buses", len(scenario.buses))
    c2.metric("Individual weight", scenario.weights.individual)
    c3.metric("Operator weight", scenario.weights.operator)
    c4.metric("Overall weight", scenario.weights.overall)

    bus_rows = [
        {
            "Bus ID": b.id,
            "Operator": b.operator,
            "Direction": (
                "Bengaluru→Kochi"
                if b.direction == Direction.FORWARD
                else "Kochi→Bengaluru"
            ),
            "Departure": b.departure.strftime("%H:%M"),
        }
        for b in sorted(scenario.buses, key=lambda x: x.departure)
    ]
    st.dataframe(pd.DataFrame(bus_rows), use_container_width=True, hide_index=True)

    with st.expander("Route & physics (from scenario file)"):
        st.json(
            {
                "route_stops": list(scenario.route.stops),
                "segments_km": [s.distance_km for s in scenario.route.segments],
                "battery_range_km": scenario.physics.battery_range_km,
                "speed_kmh": scenario.physics.speed_kmh,
                "charge_minutes": scenario.stations[0].charge_duration_min if scenario.stations else 25,
                "stations": [
                    {"id": s.id, "stop": s.stop_name, "chargers": s.chargers}
                    for s in scenario.stations
                ],
            }
        )

with tab_buses:
    st.subheader("Per-bus timetable")
    for tl in sorted(result.timelines, key=lambda t: t.departure):
        dir_label = (
            "Bengaluru→Kochi" if tl.direction == Direction.FORWARD else "Kochi→Bengaluru"
        )
        stations = " → ".join(tl.charging_stations)
        st.markdown(
            f"**{tl.bus_id}** · {tl.operator} · {dir_label} · "
            f"dep **{tl.departure.strftime('%H:%M')}** → arr **{tl.arrival.strftime('%H:%M')}** · "
            f"wait **{tl.total_wait_min:.0f} min** · plan: **{stations}**"
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Station": ev.stop_name,
                        "Arrival": ev.arrival.strftime("%H:%M"),
                        "Wait (min)": round(ev.wait_min, 1),
                        "Charge start": ev.charge_start.strftime("%H:%M"),
                        "Charge end": ev.charge_end.strftime("%H:%M"),
                    }
                    for ev in tl.events
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
        st.divider()

with tab_stations:
    st.subheader("Charger order at each station")
    for station in scenario.stations:
        st.markdown(f"### Station **{station.stop_name}**")
        slots = result.station_queues.get(station.id, [])
        if not slots:
            st.caption("No charging events.")
            continue
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Order": i + 1,
                        "Bus": s.bus_id,
                        "Operator": s.operator,
                        "Arrival": s.arrival.strftime("%H:%M"),
                        "Wait (min)": round(s.wait_min, 1),
                        "Charge start": s.charge_start.strftime("%H:%M"),
                        "Charge end": s.charge_end.strftime("%H:%M"),
                    }
                    for i, s in enumerate(slots)
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
