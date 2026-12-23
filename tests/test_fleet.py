"""Run with the optional requirements-fleet.txt dependencies."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("ortools")
pytest.importorskip("xgboost")
from src.fleet import FEATURES, distance, features, plan, replay


def test_no_lookahead():
    a = np.random.default_rng(12).poisson(4, (2, 31, 24, 5, 2)).astype(float)
    x = features(a, 1, 24, 7)
    a[1, 24, 7:] = 500
    a[1, 25:] = 600
    np.testing.assert_array_equal(x, features(a, 1, 24, 7))
    np.testing.assert_array_equal(x[..., FEATURES.index("prior_week")], a[1, 17, 7:10])


def test_event_limits_and_order():
    assert replay([(0, 0), (0, 0), (0, 1), (0, 1), (0, 1)], np.array([1]), 2) == (1, 1)
    assert replay([(0, 1), (0, 0)], np.array([0]), 2) == (0, 0)


def test_transport_min_cost():
    # Supply at 0,1. Demand at 2,3. A greedy 0->2 choice forces 1->3.
    m = np.array([[0, 2, 1, 2], [2, 0, 2, 5], [1, 2, 0, 4], [2, 5, 4, 0]])
    p = np.array([[[0, 3], [0, 3], [3, 0], [3, 0]]])
    du, r = plan(p, 6, 2, m)
    assert du.tolist() == [-1, -1, 1, 1]
    assert sum(q * d for _, _, q, d in r) == 4
    du, r = plan(p, 6, 1, m)
    assert r == [(0, 2, 1, 1)]
    assert plan(p * 0, 6, 4, m)[1] == []


def test_conservation():
    rng = np.random.default_rng(42)
    m = distance(rng.uniform(40, 41, 50), rng.uniform(-74, -73, 50))
    for cap in (20, 30, 40):
        p = rng.poisson(9, (3, 50, 2))
        delta, moves = plan(p, cap, 12, m)
        assert delta.sum() == 0 and max(abs(delta)) <= cap // 2
        assert sum(q for i, j, q, d in moves) <= 12
        assert all(i != j for i, j, q, d in moves)


def test_nearest_cost():
    from src.fleet import nearest

    m = np.array([[0, 2, 1, 2], [2, 0, 2, 5], [1, 2, 0, 4], [2, 5, 4, 0]])
    assert nearest(np.array([-1, -1, 1, 1]), m) == 6


def test_report():
    import csv

    import duckdb

    from src.fleet import OUT

    with (OUT / "forecast.csv").open() as f:
        scores = list(csv.DictReader(f))
    assert len(scores) == 6
    pred = duckdb.read_parquet(str(OUT / "predictions.parquet")).df()
    assert (
        len(pred) == 21000
        and not pred.duplicated(["at", "station_key", "horizon"]).any()
    )
    for row in scores:
        t = row["target"]
        diff = pred[row["method"] + "_" + t].astype(float) - pred["observed_" + t]
        assert np.isfinite(diff).all()
        assert abs(diff).mean() == pytest.approx(float(row["mae"]))
        assert np.sqrt((diff**2).mean()) == pytest.approx(float(row["rmse"]))
    with (OUT / "shifts.csv").open() as f:
        shifts = list(csv.DictReader(f))
    with (OUT / "transfers.csv").open() as f:
        transfers = list(csv.DictReader(f))
    assert len(shifts) == 280
    for r in shifts:
        assert int(r["empty"]) + int(r["full"]) == int(r["misses"]) <= int(r["events"])
        assert int(r["moved"]) <= int(r["budget"])
        if r["capacity"] == "30" and r["budget"] == "500":
            routes = [
                x
                for x in transfers
                if x["at"] == r["at"] and x["method"] == r["method"]
            ]
            assert sum(int(x["bikes"]) for x in routes) == int(r["moved"])
            assert sum(int(x["bikes"]) * int(x["meters"]) for x in routes) == round(
                float(r["bike_km"]) * 1000
            )
    assert (
        sum(
            int(r["events"])
            for r in shifts
            if r["method"] == "none" and r["budget"] == "500" and r["capacity"] == "30"
        )
        == pred.observed_departures.sum() + pred.observed_arrivals.sum()
    )


def test_offline_station_map():
    import csv
    import json

    from src.fleet import OUT

    moves = json.loads((OUT / "moves.json").read_text())
    assert len(moves) == 15
    with (OUT / "shifts.csv").open() as f:
        rows = list(csv.DictReader(f))
    for key, shifts in moves.items():
        selected = [
            r
            for r in rows
            if "-".join(r[k] for k in ("capacity", "budget", "method")) == key
        ]
        assert len(selected) == len(shifts) == 14
        for r, legs in zip(selected, shifts):
            assert sum(q for _, _, q in legs) == int(r["moved"])
            assert all(a != b and n > 0 for a, b, n in legs)
    page = (OUT / "index.html").read_text()
    assert "data:font/woff2" in page and "__PAYLOAD__" not in page
