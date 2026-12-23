"""Assemble the offline atlas from simulation outputs and local geographic assets."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/fleet"
ASSETS = ROOT / "docs/assets/fleet"


def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def build():
    moves = json.loads((OUT / "moves.json").read_text())
    shifts = rows(OUT / "shifts.csv")
    for key, runs in moves.items():
        series = [
            r
            for r in shifts
            if key == "-".join(r[k] for k in ("capacity", "budget", "method"))
        ]
        assert len(runs) == len(series) == 14
        for run, r in zip(runs, series):
            assert sum(t[2] for t in run) == int(r["moved"])
    keys = {
        i for runs in moves.values() for run in runs for a, b, q in run for i in (a, b)
    }
    stations = {
        int(s["station_key"]): [
            s["station_name"],
            float(s["longitude"]),
            float(s["latitude"]),
        ]
        for s in rows(ROOT / "data/processed/dim_station.csv")
        if int(s["station_key"]) in keys
    }
    assert keys == set(stations)
    payload = dict(
        stations=stations,
        moves=moves,
        shifts=shifts,
        scores=rows(OUT / "forecast.csv"),
        blocks=json.loads((ASSETS / "blocks.json").read_text()),
    )
    report = Path(__file__).with_name("fleet_report.html").read_text()
    report = report.replace("/*__FONT__*/", (ASSETS / "font.css").read_text()).replace(
        "__LICENSE__", (ASSETS / "OFL.txt").read_text()
    )
    (OUT / "index.html").write_text(
        report.replace(
            "__PAYLOAD__",
            json.dumps(payload, separators=(",", ":")).replace("<", r"\u003c"),
        )
    )


if __name__ == "__main__":
    build()
