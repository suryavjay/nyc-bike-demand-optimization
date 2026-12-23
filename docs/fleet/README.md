# NYC Bike Demand & Fleet Optimization

[Open the interactive dashboard](https://suryavjay.github.io/nyc-bike-demand-optimization/fleet/)

**500 NYC stations · July 25–31, 2026 · 14 independent rush-hour replays**

Should an operator use an ML forecast or a recent average to decide where to move bikes? The recent day-type average had the smallest error this week. Paired with min-cost flow, it avoided 5,911 simulated failed pickups and returns versus doing nothing. Across seven days, that difference is evidence about this replay only.

## Forecast comparison

Each model predicts pickups and returns separately for the next three hours starting at 07:00 and 16:00 New York time. Lower mean absolute error (MAE) is better. Each column uses 21,000 station-hours, including zeros. The final column gives equal weight to the two targets.

| Predictor | Pickup MAE | Return MAE | Mean MAE |
|---|---:|---:|---:|
| Same hour last week | 5.376 | 5.208 | 5.292 |
| XGBoost | 4.579 | 4.552 | 4.565 |
| Recent day-type mean | 4.526 | 4.468 | 4.497 |

The day-type mean reduced average error by **15.0%** versus last week. XGBoost reduced it by **13.7%** versus last week but trailed the day-type mean. These are observed ride counts. Unrecorded demand from people who could not rent or return a bike is unknown.

- Used the [original archives](archives.json) and the repository's full validated DuckDB audit of 6,780,883 rides. Counted each departure at start time and each arrival at end time, including cross-hour trips. The existing station dimension uses full-snapshot ID cleanup and median coordinates. Coordinates are used for transfer costs only.
- Fixed the station set by total starts plus returns on July 1–7 before evaluation. Used January 8–31 and July 8–24 for training, with a separate seven-day history warm-up per month. The 123,000 training rows per target include zero counts. January and July are separate blocks, with no imputed dates in between.
- Used the mean for the same hour and day type across the previous 21 days within each month, grouping weekends and listed US holidays together. XGBoost used Poisson loss, 180 trees, depth 5 and 17 features including lagged demand, time, recent station volumes and activity across the 500 stations. No future weather, contemporaneous shift totals or inventory labels enter the model.
- Held model parameters fixed during the test week. Earlier test-period observations become available to later forecasts. The model comparison informed the recommendation, so a subsequent month is needed to verify it. This week is a temporal holdout for fitting, not an independent replication of the selected strategy.

## Simulated dispatch

Every shift starts with 15 bikes at each of 500 hypothetical 30-dock stations. Up to 500 bikes may move before that shift. The replay uses 303,034 observed pickups and 302,104 returns. A pickup at zero stock or a return at capacity counts as one failed event and leaves stock unchanged.

| Forecast used to plan transfers | Bikes moved | Empty | Full | Total failures | Reduction vs. no moves |
|---|---:|---:|---:|---:|---:|
| None | 0 | 25,178 | 23,249 | 48,427 | Baseline |
| Same hour last week | 6,035 | 22,861 | 20,880 | 43,741 | 9.7% |
| XGBoost | 4,522 | 22,477 | 20,370 | 42,847 | 11.5% |
| Recent day-type mean | 5,297 | 22,150 | 20,366 | 42,516 | 12.2% |

The day-type plan beat no moves on all 14 shifts. The failure rate fell from 8.00% to 7.03% of observed events. XGBoost used fewer transfers and had fewer failures at 20 docks, so the preferred policy depends on operating constraints. All policies have the same budget ceiling, not the same actual number of moves.

### Allocation and distance

1. Round predicted three-hour net inflow at each station. A predicted inflow above one third of capacity makes a station a donor. A matching outflow makes it a recipient. Move only the excess over the threshold, capped at half the station capacity. This is a buffer heuristic.
2. Maximize feasible transfers up to the bike budget and use OR-Tools minimum-cost flow to minimize total straight-line bike-metres for that volume. The solver does not directly minimize failed events.
3. Hold the resulting per-station quantities fixed and compare the solver with filling the largest requests first from the nearest available donors. Across 5,297 bike moves the optimized plan used 3,543.215 bike-km versus 4,282.141, a **17.3%** reduction. A bike-km represents one bike moved one kilometre. This comparison measures assignment cost, not truck routes, travel time, emissions or fuel savings.

### Sensitivity

| Docks | Bike limit per shift | No moves | Day-type plan | Reduction |
|---:|---:|---:|---:|---:|
| 20 | 500 | 66,262 | 61,086 | 7.8% |
| 30 | 250 | 48,427 | 45,347 | 6.4% |
| 30 | 500 | 48,427 | 42,516 | 12.2% |
| 30 | 1,000 | 48,427 | 36,393 | 24.8% |
| 40 | 500 | 36,084 | 30,286 | 16.1% |

The network is open. A recorded return is replayed even if the corresponding departure was outside this station set or failed in the simulation. The simulation resets each shift, treats bikes as interchangeable and assumes transfers occur before each window. Actual dock capacity, inventory, truck availability and rider substitution are unknown. The results do not measure real bike-share service improvements.

## Reproduce

Use Python 3.11 in the project environment. macOS users need OpenMP available to XGBoost. Run from the repo root. The optional input builder downloads the fixed pair of archives and verifies both hashes. Use it in a fresh clone only, as it regenerates the BI exports. Allow about 8 GB for a full rebuild.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-fleet.txt
# Skip this line when the original 2026 audit already exists.
python -m src.fleet_inputs
python -m src.fleet
python -m src.fleet_report
python -m pytest -q tests/test_fleet.py
```

[Model scores](forecast.csv) · [Errors by shift](forecast_by_shift.csv) · [Predictions and observations](predictions.parquet) · [Scenario totals](simulation.csv) · [Shift outcomes](shifts.csv) · [Station transfers](transfers.csv)

Join transfer keys to data/processed/dim_station.csv. Each prediction horizon is one-based, so horizon 1 at 07:00 covers 07:00–07:59. The fitted models are saved locally under data/work. The forecast test mutates future counts to check for leakage. Other tests check event order, stock limits, flow conservation, a known optimal solution, and recomputed scores and transfer totals.

## Offline station map

Open [index.html](index.html) locally. Select a day in the chart or choose one of the 14 shifts on the map. The Stations tab lists senders and recipients. The CSV button exports the selected period and capacity across all methods, including no transfers.

The report embeds the local Instrument Sans font and its license, plus simplified census block outlines from [NYC Planning](https://data.cityofnewyork.us/d/wmsu-5muw) and the [US Census Bureau](https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/tl_2020_34_tabblock20.zip). The geographic backdrop is for orientation. Only the station coordinates enter distance calculations. Each ring in blocks.json uses x = (longitude + 74) × 16800 and y = (40.75 − latitude) × 22200. The first path contains land blocks and the second highlights park areas. The moves.json file stores the solver output by scenario, forecast and shift in source station, destination station, bike count order.
