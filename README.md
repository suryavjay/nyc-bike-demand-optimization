# NYC Bike Demand & Fleet Optimization

**[Open the interactive dashboard](https://suryavjay.github.io/nyc-bike-demand-optimization/fleet/)** · [Methods and results](docs/fleet/README.md) · [Explore ridership](https://suryavjay.github.io/nyc-bike-demand-optimization/PREVIEW.html)

Where should bikes move before rush hour? I compared three forecasts across 500 New York City stations, then used minimum-cost flow to plan transfers before each of 14 rush-hour shifts.

[![NYC bike-share dashboard showing station transfers and daily simulation results](docs/dashboard.png)](https://suryavjay.github.io/nyc-bike-demand-optimization/fleet/)

## What worked

A simple average of recent days of the same type beat XGBoost on July 25–31, 2026. It cut forecast error by **15.0%** compared with using the same hour a week earlier.

With 30 docks per station and a limit of 500 transfers per shift, the plan prevented **5,911 simulated pickup and return failures (12.2%)** relative to leaving bikes in place. XGBoost performed better with 20 docks. Change the capacity in the dashboard to compare them.

| Transfer plan | Bikes moved | Simulated failures |
| --- | ---: | ---: |
| No transfers | 0 | 48,427 |
| Same hour last week | 6,035 | 43,741 |
| XGBoost | 4,522 | 42,847 |
| Recent day-type average | 5,297 | 42,516 |

Each shift starts with half-full stations. These estimates come from replaying recorded trips under assumed inventory limits. Actual stock levels and unmet demand were unavailable.

## How it works

```mermaid
flowchart LR
  A[6.78 million rides] --> B[DuckDB validation]
  B --> C[Hourly pickups and returns]
  C --> D[Three forecasts]
  D --> E[Minimum-cost flow]
  E --> F[Replay 14 shifts]
  F --> G[Interactive map]
  B --> H[Power BI and Tableau]
```

[Reproduce the fleet experiment](docs/fleet/README.md#reproduce) · [Read eight findings](docs/INSIGHTS.md) · [Check data quality](docs/QUALITY.md) · [Review tests](docs/VERIFICATION.md) · [Compare formulas](docs/METRICS.md)

## Build

Run this from the repository root with Make and Python 3.11+ on Linux or macOS. Allow about 8 GB of free space for downloads, staging, extracts and reports. The build uses uv when available and otherwise uses venv and pip.

```sh
make all
```

The command installs pinned dependencies in a project-local environment, discovers and verifies raw archives, profiles every CSV part, builds and validates the star schema, writes the reports and optional Hyper extract, runs tests and packages Tableau. It leaves the source archives under `data/raw/` for repeat builds. Choose a smaller memory limit if needed with `DUCKDB_MEMORY_LIMIT=2GB make all`.

| Target | What it does |
|---|---|
| `make setup` | Install the Python environment and try the optional Hyper API. |
| `make download` | List available archives, download missing files, and record sizes and SHA-256 hashes. |
| `make data` | Run acquisition, profiling, quality checks, star transformation, findings, browser preview and exports. |
| `make test` or `make all` | Rebuild, compare the models against the data, run pytest and package the workbook. |

## Explore

1. **Without a BI application**, open [the local HTML preview](docs/PREVIEW.html) in a browser. Choose one month or compare both. Select a day on the line chart or an hour on the heatmap, then switch months to compare the same selection. Use **View table** to see daily totals and **Download CSV** to save the selected months. The page contains only aggregate results. It works offline and uses a system font if the bundled [Public Sans](docs/assets/OFL.txt) is unavailable.
2. **Power BI Desktop on Windows** opens [BikeShare.pbip](powerbi/BikeShare.pbip). With Python installed, run `powerbi/Open Bike Share.cmd` for a copy with its local DataFolder resolved. Select **Refresh**, clear slicers and check the Total Trips card against [the quality report](docs/QUALITY.md). See the [Power BI guide](powerbi/README.md) for manual path settings and drill-through.
3. **Tableau Desktop** opens [BikeShare.twb](tableau/BikeShare.twb) with relative CSV connections. The build also creates `tableau/BikeShare.twbx` with all seven inputs embedded. Check Trips with both months selected, then select one month. See the [Tableau guide](tableau/README.md).

## Data flow

```mermaid
flowchart LR
  S[NYC S3 inventory] --> Z[Two monthly ZIP archives]
  Z --> I[Profile and standardize CSV parts]
  I --> A[DuckDB audit with quality codes]
  A --> F[Full audit Parquet and detailed CSV]
  A --> V[Every valid ride]
  V --> D[Compact trip projection and dimensions]
  V --> G[Daily departures and arrivals]
  D --> P[Power BI project]
  D --> T[Tableau workbook]
  G --> P
  G --> T
  D --> X[Optional Hyper extract]
  G --> X
  V --> R[Findings and offline HTML]
```

Both BI tools use `data/processed/dashboard_trips.csv`, one row per valid ride. The compact projection retains the six keys, minutes, kilometres and loop indicator. Power BI calls it `fact_trips` in the semantic model. Station views also have a daily aggregate. Positive net flow denotes depletion through customer trips.

For record-level work, `trip_audit.parquet` contains every ride and its quality reasons. The detailed `fact_trips.csv` retains all flagged records and a deterministic selection of valid records if a full export would be too large. Never count that CSV to estimate ridership. [Quality](docs/QUALITY.md) gives the exact export rule, counts and sizes. Large outputs and raw files stay outside Git. A fresh checkout rebuilds them in place.

## Data source and attribution

This independent, noncommercial study uses [public trip histories](https://citibikenyc.com/system-data) under the operator’s [data sharing policy](https://citibikenyc.com/data-sharing-policy). The operator and sponsors have no affiliation with this project and do not endorse it. The [input manifest](DATA_SOURCE.txt) lists the original archives and checksums. Raw rides stay out of Git. See the [map and font credits](docs/fleet/README.md#offline-station-map).

## Evidence and interpretation

- [File profiles](docs/INPUT_PROFILE.json) include inferred source types, row counts and timestamp ranges.
- [Assumptions and schema mapping](docs/ASSUMPTIONS.md) explain eligibility, holidays, identity matching and sampling. [Station aliases](docs/STATION_ALIASES.csv) lists every merged ID pair.
- [Comparison](docs/COMPARISON.md) gives like-for-like checks across the two applications. [Known limitations](docs/KNOWN_LIMITATIONS.md) covers interpretation and desktop verification.
