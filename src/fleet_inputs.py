"""Rebuild the fixed fleet inputs in a fresh checkout without rotating to the latest months."""

import json

from .build_star import build
from .download import RAW, ROOT, fetch


def main():
    if (ROOT / "data/processed/trip_audit.parquet").exists():
        raise SystemExit(
            "Existing audit found. Run python -m src.fleet or use a fresh checkout."
        )
    RAW.mkdir(parents=True, exist_ok=True)
    meta = json.loads((ROOT / "docs/fleet/archives.json").read_text())
    for item in meta["files"]:
        got = fetch((item["month"], item["name"], item["size"]), item)
        if got["sha256"] != item["sha256"]:
            raise ValueError("Archive changed since the experiment")
    build(metadata=meta, with_hyper=False)


if __name__ == "__main__":
    main()
