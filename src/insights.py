"""Render docs/INSIGHTS.md from the complete, validated fact, before any export sampling."""

from pathlib import Path
from types import SimpleNamespace


def _query(con, sql):
    cursor = con.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [SimpleNamespace(**dict(zip(columns, row))) for row in cursor.fetchall()]


def _station(name):
    """Keep source names intact inside Markdown tables, including pipe characters."""
    return name.replace("|", "&#124;").replace("<", "&lt;").replace("\n", " ")


def _window(hour):
    return f"{hour:02d}:00–{(hour + 1) % 24:02d}:00"


def _change(ratio):
    if ratio == 0:
        return "held steady"
    direction = "rose" if ratio > 0 else "fell"
    return f"{direction} {abs(ratio):.2%}"


def _compare(difference, units):
    if abs(difference) < 0.005:
        return "about the same"
    return f"{abs(difference):,.2f}{units} {'higher' if difference > 0 else 'lower'}"


def write_insights(con, root: Path, real: bool):
    """Generate the eight findings. The dashboard projection and sample never enter these queries."""
    counts = _query(con, """
        SELECT count(*) AS raw_n, count(*) FILTER (WHERE is_valid) AS valid_n
        FROM trips
    """)[0]
    n = counts.valid_n
    if n == 0:
        raise ValueError("Cannot report ridership on an empty set of valid trips")

    periods = _query(con, """
        WITH daily AS (
            SELECT d."date" AS ride_date, count(*) AS rides,
                   count(*) FILTER (WHERE r.rider_type = 'member') AS members,
                   count(*) FILTER (WHERE b.bike_type = 'electric') AS electric
            FROM trips t
            JOIN dim_date d ON d.date_key = t.start_date_key
            JOIN dim_rider_type r USING (rider_type_key)
            JOIN dim_bike_type b USING (bike_type_key)
            WHERE t.is_valid GROUP BY 1
        )
        SELECT date_trunc('month', ride_date)::DATE AS period, count(*) AS days,
               sum(rides) AS rides, sum(members) AS members, sum(electric) AS electric,
               median(rides) AS typical, min(rides) AS low,
               first(ride_date ORDER BY rides, ride_date) AS quiet_day
        FROM daily GROUP BY 1 ORDER BY 1
    """)
    if len(periods) != 2 or sum(p.rides for p in periods) != n:
        raise ValueError("Expected two months with valid rides and matching date, rider and bike keys")
    first, last = periods
    a, b = (p.period.strftime("%B %Y") for p in periods)
    quiet = min(periods, key=lambda p: p.low)
    growth = last.rides / first.rides - 1
    per_day_growth = (last.rides / last.days) / (first.rides / first.days) - 1

    hours = _query(con, """
        SELECT h."hour" AS hr, h.day_part, count(*) AS rides,
               count(*) FILTER (WHERE d.is_weekend = 0) AS weekday_rides
        FROM trips t
        JOIN dim_date d ON d.date_key = t.start_date_key
        JOIN dim_time h ON h.time_key = t.start_time_key
        WHERE t.is_valid GROUP BY 1, 2 ORDER BY 1
    """)
    peak = max(hours, key=lambda h: h.rides)
    am, pm = [
        max((h for h in hours if h.day_part == label), key=lambda h: h.weekday_rides)
        for label in ("Morning Peak", "Evening Peak")
    ]

    workdays, weekends = _query(con, """
        SELECT d.is_weekend, count(DISTINCT d.date_key) AS days, count(*) AS rides,
               avg(duration_min) AS mean_mins, median(duration_min) AS median_mins
        FROM trips t JOIN dim_date d ON d.date_key = t.start_date_key
        WHERE t.is_valid GROUP BY 1 ORDER BY 1
    """)
    members, casuals = _query(con, """
        SELECT rider_type, count(*) AS rides, avg(duration_min) AS mean_mins,
               median(duration_min) AS median_mins, avg(distance_km) AS km,
               sum(is_round_trip::INTEGER) AS loops
        FROM trips JOIN dim_rider_type USING (rider_type_key)
        WHERE is_valid AND rider_type IN ('member', 'casual')
        GROUP BY 1 ORDER BY rider_type DESC
    """)
    if (
        sum(h.rides for h in hours) != n
        or workdays.rides + weekends.rides != n
        or members.rides + casuals.rides != n
        or first.members + last.members != members.rides
    ):
        raise ValueError("Insight denominators disagree across dimensions")

    stations = _query(con, """
        SELECT s.station_name AS station, s.station_id, sum(a.departures) AS dep,
               sum(a.arrivals) AS arr, sum(a.net_flow) AS net
        FROM agg_station_daily a JOIN dim_station s USING (station_key)
        GROUP BY 1, 2 ORDER BY dep DESC, s.station_id
    """)
    if (sum(s.dep for s in stations) != n or sum(s.arr for s in stations) != n
            or any(s.dep - s.arr != s.net for s in stations)):
        raise ValueError("Station movements do not reconcile to the full valid trip count")
    busiest = stations[0]
    drain = min(stations, key=lambda s: (-s.net, s.station_id))
    gain = min(stations, key=lambda s: (s.net, s.station_id))

    routes = _query(con, """
        WITH pairs AS MATERIALIZED (
            SELECT start_station_key, end_station_key, count(*) AS rides,
                   start_station_key = end_station_key AS is_loop
            FROM trips WHERE is_valid GROUP BY 1, 2
        ), maxima AS (
            SELECT is_loop, max(rides) AS rides FROM pairs GROUP BY 1
        )
        SELECT s.station_name AS origin, e.station_name AS destination, p.rides, p.is_loop
        FROM pairs p JOIN maxima USING (is_loop, rides)
        JOIN dim_station s ON s.station_key = p.start_station_key
        JOIN dim_station e ON e.station_key = p.end_station_key
        QUALIFY row_number() OVER (PARTITION BY is_loop ORDER BY rides DESC,
                                     s.station_id, e.station_id) = 1
        ORDER BY rides DESC, s.station_id, e.station_id
    """)
    best = routes[0]
    route_detail = ""
    if best.is_loop and len(routes) > 1:
        runner = routes[1]
        route_detail = (
            f" Among trips between distinct stations, **{_station(runner.origin)} → "
            f"{_station(runner.destination)}** led with **{runner.rides:,}** rides."
        )

    source = ("**REAL DATA** · NYC bike share public trip records." if real else
              "**SYNTHETIC DATA ONLY** · This seeded simulation cannot establish actual bike-share ridership.")
    daily_change = (weekends.rides / weekends.days) / (workdays.rides / workdays.days) - 1
    electric = first.electric + last.electric
    electric_delta = 100 * (last.electric / last.rides - first.electric / first.rides)
    top_rows = "\n".join(
        f"| {rank} | {_station(s.station)} | {s.dep:,} | {s.arr:,} | {s.net:+,} |"
        for rank, s in enumerate(stations[:5], 1)
    )

    report = f"""# NYC bike share • {a} and {b}

> {source}

**{n:,} valid trips** across **{first.days + last.days} riding days**. The quality checks
flagged {counts.raw_n - n:,} of {counts.raw_n:,} records. All figures use the full valid population.

## 1. Trips per day {_change(per_day_growth)} from {a} to {b}

| Start month | Days with trips | Trips | Trips per day | Member share | E-bike share |
|---|---:|---:|---:|---:|---:|
| {a} | {first.days} | {first.rides:,} | {first.rides / first.days:,.2f} | {first.members / first.rides:.2%} | {first.electric / first.rides:.2%} |
| {b} | {last.days} | {last.rides:,} | {last.rides / last.days:,.2f} | {last.members / last.rides:.2%} | {last.electric / last.rides:.2%} |

Total ridership {_change(growth)}, a difference of **{abs(last.rides - first.rides):,} trips**.
The quietest active day was **{quiet.quiet_day:%B %d, %Y}** with **{quiet.low:,} trips**,
compared with a median of **{quiet.typical:,.1f}** per day that month. Two months alone
cannot establish a recurring seasonal pattern or explain the change.

## 2. The busiest hour was {_window(peak.hr)}

That hour accounted for **{peak.rides:,} starts** ({peak.rides / n:.2%}) across all days.
On weekdays, the busiest hour of the morning peak was **{_window(am.hr)}**
({am.weekday_rides:,} starts). The evening peak reached **{pm.weekday_rides:,} starts**
at **{_window(pm.hr)}**. These are totals across the selected dates in New York local time.

## 3. Average daily ridership was {_compare(100 * daily_change, "%")} on weekends

| Day type | Days | Trips | Trips per day | Mean minutes | Median minutes |
|---|---:|---:|---:|---:|---:|
| Monday–Friday | {workdays.days} | {workdays.rides:,} | {workdays.rides / workdays.days:,.2f} | {workdays.mean_mins:.2f} | {workdays.median_mins:.2f} |
| Saturday–Sunday | {weekends.days} | {weekends.rides:,} | {weekends.rides / weekends.days:,.2f} | {weekends.mean_mins:.2f} | {weekends.median_mins:.2f} |

Compared with weekdays, average trip duration was **{_compare(weekends.mean_mins - workdays.mean_mins, " minutes")}** on weekends.
Holidays stay in their calendar day group.

## 4. Members accounted for {members.rides / n:.2%} of starts

| Rider | Trips | Share | Mean minutes | Median minutes | Mean distance (km) | Round trips |
|---|---:|---:|---:|---:|---:|---:|
| Member | {members.rides:,} | {members.rides / n:.2%} | {members.mean_mins:.2f} | {members.median_mins:.2f} | {members.km:.2f} | {members.loops / members.rides:.2%} |
| Casual | {casuals.rides:,} | {casuals.rides / n:.2%} | {casuals.mean_mins:.2f} | {casuals.median_mins:.2f} | {casuals.km:.2f} | {casuals.loops / casuals.rides:.2%} |

Compared with members, casual riders recorded a median duration **{_compare(casuals.median_mins - members.median_mins, " minutes")}**.
Distance measures straight-line displacement between endpoints. A longer ride can cover little ground by this measure.

## 5. E-bikes carried {electric / n:.2%} of trips

Riders took **{electric:,} electric trips** across the two months, including {first.electric:,} in {a}
and {last.electric:,} in {b}. E-bike share changed by **{electric_delta:+.2f} percentage points**.
Fleet availability would help separate supply effects from rider preference.

## 6. {_station(busiest.station)} led departures

The busiest origin recorded **{busiest.dep:,} departures** ({busiest.dep / n:.2%} of all starts).
The top {min(5, len(stations))} origins together accounted for **{sum(s.dep for s in stations[:5]) / n:.2%}**.

| Rank | Station | Departures | Arrivals | Net flow |
|---:|---|---:|---:|---:|
{top_rows}

## 7. {_station(drain.station)} had the largest net outflow

**{drain.dep:,} departures** and **{drain.arr:,} arrivals** left a gap of **{drain.net:+,} trips**.
At the other extreme, **{_station(gain.station)}** had {gain.dep:,} departures and
{gain.arr:,} arrivals ({gain.net:+,} net). Positive flow means departures exceeded arrivals.
These are candidates for a closer look at rebalancing. Trip records alone cannot reveal
how often bikes or empty docks ran out.

## 8. The busiest directed route carried {best.rides:,} trips

**{_station(best.origin)} → {_station(best.destination)}** accounted for **{best.rides / n:.3%}**
of all trips.{route_detail} Across the network, **{members.loops + casuals.loops:,} trips**
({(members.loops + casuals.loops) / n:.2%}) returned to their starting station.

---

[Reproduce the queries](../src/insights.py) · [Metric definitions](METRICS.md) · [Source and scope](../DATA_SOURCE.txt)

Dates and hours follow trip starts. Daily averages use dates with at least one valid trip.
Each route is an ordered station pair, including same-station
returns. Ties use the earliest hour or lowest station ID in text order. Calculations use unrounded
values. Displayed rates and means are rounded.
"""
    output = root / "docs" / "INSIGHTS.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding="utf-8")
