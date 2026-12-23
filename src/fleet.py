"""Rolling rush-hour forecasts and constrained pre-positioning on observed bike-share trips."""

import csv
import json
from pathlib import Path

import duckdb
import numpy as np
from ortools.graph.python import min_cost_flow
from xgboost import XGBRegressor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/fleet"
SHIFTS = (7, 16)
N = 500
# Forecast each of the following three hours at the start of the shift.
# Each archive stands alone. A departure can finish the next day.
MONTHS = ("2026-01", "2026-07")
FEATURES = [
    "hour",
    "weekday",
    "weekend",
    "month",
    "prior_day",
    "prior_week",
    "prior_7_mean",
    "day_type_mean",
    "opposite_flow_mean",
    "last_hour",
    "two_hours_ago",
    "recent_opposite",
    "network_last_hour",
    "network_activity_ratio",
    "recent_station_activity",
    "same_hour_std",
    "holiday",
]


def load():
    db = duckdb.connect(config={"threads": 4})
    db.read_parquet(str(ROOT / "data/processed/trip_audit.parquet")).create_view(
        "audit"
    )
    validation = json.loads((ROOT / "docs/VALIDATION.json").read_text())
    total = db.sql("select count(*) from audit where is_valid").fetchall()[0][0]
    if not validation["real"] or total != 6780883 or total != validation["valid_rows"]:
        raise ValueError("Expected the real January and July 2026 project snapshot")
    db.sql("""create temp table events as
       select started_at as ts, start_station_key as k, 0 as kind from audit where is_valid
       union all
       select ended_at, end_station_key, 1 from audit where is_valid""")
    db.sql("""create temp table selected as
       select k, row_number() over(order by count(*) desc,k)-1 as idx from events
       where ts >= '2026-07-01' and ts < '2026-07-08' and k>0 group by k
       order by idx limit 500""")
    db.read_csv(str(ROOT / "data/processed/dim_station.csv")).create_view("stations")
    stations = db.sql("""select k,latitude,longitude from selected join stations on k=station_key
                        order by idx""").df()
    stations = {c: stations[c].to_numpy() for c in stations}
    assert len(stations["k"]) == N
    db.sql("""create temp table sample as select ts,idx,kind from events join selected using(k)
        where (ts >= '2026-01-01' and ts < '2026-02-01')
        or (ts >= '2026-07-01' and ts < '2026-08-01')""")
    a = db.sql("""select month(ts) as m,day(ts)-1 as d,hour(ts) as h,idx,kind,count(*) as n
            from sample group by all""").df()
    a = {c: a[c].to_numpy() for c in a}
    y = np.zeros((2, 31, 24, N, 2), dtype=np.float32)
    y[(a["m"] == 7).astype(int), a["d"], a["h"], a["idx"], a["kind"]] = a["n"]
    e = db.sql("""select day(ts)-1 as d, hour(ts) as h,idx,kind from sample
        where ts >= '2026-07-25' and (hour(ts) between 7 and 9 or hour(ts) between 16 and 18)
        order by ts,kind,idx""").df()
    e = {c: e[c].to_numpy() for c in e}
    db.close()
    return stations, y, e


def features(y, m, d, h):
    """All history ends strictly before h on zero-based day d, even for hour h+2."""
    dates = np.arange(
        np.datetime64(MONTHS[m] + "-01"), np.datetime64(MONTHS[m] + "-01") + 31
    )
    dow = (dates.astype(int) + 3) % 7
    holiday = np.isin(
        dates,
        np.array(
            ["2026-01-01", "2026-01-19", "2026-07-03", "2026-07-04"],
            dtype="datetime64[D]",
        ),
    )
    weekend = (dow >= 5) | holiday
    past = y[m, max(0, d - 21) : d]
    group = past[weekend[max(0, d - 21) : d] == weekend[d]]
    mean = group.mean(axis=0)
    recent = y[m, d, h - 1]
    cols = []
    for hour in range(h, h + 3):
        hist = mean[hour]
        columns = [
            hour,
            dow[d],
            weekend[d],
            m,
            past[-1, hour],
            past[-7, hour],
            past[-7:, hour].mean(0),
            hist,
            hist[:, ::-1],
            recent,
            y[m, d, h - 2],
            recent[:, ::-1],
            recent.sum(0),
            (recent.sum(0) + 1) / (mean[h - 1].sum(0) + 1),
            mean[h - 1],
            past[:, hour].std(0),
            holiday[d],
        ]
        cols.append(np.stack(np.broadcast_arrays(*columns), axis=-1))
    return np.array(cols, dtype="float32")


def forecast(y):
    train = []
    truth = []
    keys = []
    test = []
    for m in range(2):
        for d in range(7, 31):
            for h in SHIFTS:
                x = features(y, m, d, h)
                if m == 1 and d >= 24:
                    keys.append((d, h))
                    test.append(x)
                else:
                    train.append(x)
                    truth.append(y[m, d, h : h + 3])
    train, truth, test = map(np.array, (train, truth, test))
    pred = np.empty(test.shape[:-1])
    for i, label in enumerate(["departures", "arrivals"]):
        model = XGBRegressor(
            objective="count:poisson",
            max_depth=5,
            n_estimators=180,
            learning_rate=0.075,
            min_child_weight=20,
            n_jobs=4,
            random_state=42,
            tree_method="hist",
        )
        model.fit(train[..., i, :].reshape(-1, len(FEATURES)), truth[..., i].ravel())
        pred[..., i] = model.predict(
            test[..., i, :].reshape(-1, len(FEATURES))
        ).reshape(pred[..., i].shape)
        model.save_model(ROOT / f"data/work/{label}.json")
    return keys, {"week_lag": test[..., 5], "day_type": test[..., 7], "xgboost": pred}


def distance(lat, lon):
    lat, lon = np.radians(lat), np.radians(lon)
    a = (
        np.sin((lat[:, None] - lat) / 2) ** 2
        + np.cos(lat[:, None]) * np.cos(lat) * np.sin((lon[:, None] - lon) / 2) ** 2
    )
    return np.rint(12742000 * np.arcsin(np.sqrt(a))).astype(int)


def plan(pred, cap, budget, meters):
    """Maximize matched bikes subject to forecast buffers, then minimize bike-metres."""
    n = len(meters)
    # Positive net implies anticipated accumulation. Protect a third of the half-stock.
    net = np.rint((pred[..., 1] - pred[..., 0]).sum(axis=0)).astype(int)
    threshold = cap // 3
    limit = cap // 2
    supply = np.clip(net - threshold, 0, limit)
    demand = np.clip(-net - threshold, 0, limit)
    count = min(budget, int(supply.sum()), int(demand.sum()))
    delta = np.zeros(n, dtype=int)
    if not count:
        return delta, []
    flow = min_cost_flow.SimpleMinCostFlow()
    src, sink = n, n + 1
    for i in np.flatnonzero(supply):
        flow.add_arc_with_capacity_and_unit_cost(src, int(i), int(supply[i]), 0)
    for j in np.flatnonzero(demand):
        flow.add_arc_with_capacity_and_unit_cost(int(j), sink, int(demand[j]), 0)
    donors, receivers = np.nonzero((supply[:, None] > 0) & (demand > 0))
    arcs = flow.add_arcs_with_capacity_and_unit_cost(
        donors, receivers, np.full(len(donors), limit), meters[donors, receivers]
    )
    flow.set_node_supply(src, count)
    flow.set_node_supply(sink, -count)
    if flow.solve() != flow.OPTIMAL:
        raise RuntimeError("infeasible transport")
    moves = []
    for idx, num in enumerate(flow.flows(arcs)):
        if num:
            i, j = int(donors[idx]), int(receivers[idx])
            delta[i] -= num
            delta[j] += num
            moves.append((i, j, int(num), int(meters[i, j])))
    assert (
        delta.sum() == 0
        and delta.clip(min=0).sum() == count
        and abs(delta).max() <= limit
    )
    return delta, moves


def nearest(delta, meters):
    """Same station totals as the optimizer, but fill largest requests first from nearest donors."""
    supply = (-delta).clip(min=0)
    cost = 0
    for j in np.argsort(-delta, kind="stable"):
        need = delta[j]
        if need <= 0:
            break
        for i in np.argsort(meters[:, j], kind="stable"):
            if not supply[i]:
                continue
            q = min(need, supply[i])
            cost += int(q * meters[i, j])
            supply[i] -= q
            need -= q
            if not need:
                break
    assert not supply.any()
    return cost


def replay(events, starts, cap):
    """Independent observed pickups and returns. Failed events leave inventory unchanged."""
    stock = starts.tolist()
    empty = full = 0
    for i, kind in events:
        if kind == 0:
            if stock[i]:
                stock[i] -= 1
            else:
                empty += 1
        elif stock[i] < cap:
            stock[i] += 1
        else:
            full += 1
    return empty, full


def write(name, rows):
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    OUT.mkdir(exist_ok=True, parents=True)
    (ROOT / "data/work").mkdir(exist_ok=True)
    stations, y, events = load()
    print("Loaded", y.sum(), flush=True)
    ids = stations["k"]
    meters = distance(stations["latitude"], stations["longitude"])
    keys, preds = forecast(y)
    errors = []
    scores = []
    routes = []
    runs = []
    actual = np.array([y[1, d, h : h + 3] for d, h in keys])
    for method, pred in preds.items():
        for j, label in enumerate(["departures", "arrivals"]):
            diff = pred[..., j].astype(float) - actual[..., j]
            scores.append(
                {
                    "method": method,
                    "target": label,
                    "n": diff.size,
                    "mae": abs(diff).mean(),
                    "rmse": np.sqrt((diff**2).mean()),
                    "events": int(actual[..., j].sum()),
                }
            )
    import pandas as pd

    frame = pd.DataFrame(
        {
            "at": np.repeat([f"2026-07-{d + 1}T{h:02d}:00" for d, h in keys], 3 * N),
            "horizon": np.tile(np.repeat(np.arange(1, 4), N), len(keys)),
            "station_key": np.tile(ids, len(keys) * 3),
        }
    )
    for method, values in {"observed": actual, **preds}.items():
        for i, target in enumerate(("departures", "arrivals")):
            frame[f"{method}_{target}"] = values[..., i].reshape(-1)
    db = duckdb.connect()
    db.register("frame", frame)
    db.sql("select * from frame").write_parquet(str(OUT / "predictions.parquet"))
    db.close()
    write("forecast.csv", scores)
    print(scores, flush=True)
    scenario_moves = {}
    for z, (d, h) in enumerate(keys):
        at = f"2026-07-{d + 1}T{h:02d}:00"
        mask = (events["d"] == d) & (events["h"] >= h) & (events["h"] < h + 3)
        stream = list(zip(events["idx"][mask].tolist(), events["kind"][mask].tolist()))
        assert len(stream) == actual[z].sum()
        for method, pred in preds.items():
            err = pred[z] - actual[z]
            errors.append(
                {
                    "at": at,
                    "method": method,
                    "departures_mae": abs(err[..., 0]).mean(),
                    "arrivals_mae": abs(err[..., 1]).mean(),
                }
            )
        for cap, budget in [(30, 500), (20, 500), (40, 500), (30, 250), (30, 1000)]:
            for method in ["none", *preds]:
                delta, moves = (
                    (np.zeros(N, int), [])
                    if method == "none"
                    else plan(preds[method][z], cap, budget, meters)
                )
                if method != "none":
                    scenario_moves.setdefault(f"{cap}-{budget}-{method}", []).append(
                        [[int(ids[i]), int(ids[j]), q] for i, j, q, _ in moves]
                    )
                greedy = nearest(delta, meters)
                assert greedy >= sum(q * r for _, _, q, r in moves)
                empty, full = replay(stream, cap // 2 + delta, cap)
                runs.append(
                    {
                        "at": at,
                        "capacity": cap,
                        "budget": budget,
                        "method": method,
                        "events": len(stream),
                        "empty": empty,
                        "full": full,
                        "misses": empty + full,
                        "moved": sum(m[2] for m in moves),
                        "nearest_km": greedy / 1000,
                        "bike_km": sum(q * r for _, _, q, r in moves) / 1000,
                    }
                )
                if (cap, budget) == (30, 500):
                    for i, j, q, r in moves:
                        routes.append(
                            {
                                "at": at,
                                "method": method,
                                "from_station_key": ids[i],
                                "to_station_key": ids[j],
                                "bikes": q,
                                "meters": r,
                            }
                        )
    (OUT / "moves.json").write_text(json.dumps(scenario_moves, separators=(",", ":")))
    write("shifts.csv", runs)
    write("forecast_by_shift.csv", errors)
    write("transfers.csv", routes)
    db = duckdb.connect()
    db.read_csv(str(OUT / "shifts.csv")).create_view("runs")
    summary = db.sql("""select capacity,budget,method,sum(events)::bigint as events,sum(empty)::bigint as empty,
        sum("full")::bigint as full_docks,sum(misses)::bigint as misses,sum(moved)::bigint as moved,round(sum(nearest_km),3) as nearest_km,round(sum(bike_km),3) as bike_km
        from runs group by all order by capacity,budget,method""")
    summary.write_csv(str(OUT / "simulation.csv"), header=True)
    print(summary)


if __name__ == "__main__":
    main()
