# Data quality and reconciliation

**REAL • NYC bike share** · 6,809,528 source rows, 6,780,883 valid, 28,645 excluded (0.42%). Every source record is in the Parquet audit.

A trip can fail more than one check. Counts below overlap.

| Check | Flagged rows |
|---|---:|
| `outside_archive_month` | 1,135 |
| `missing_ride_id` | 0 |
| `duplicate_ride_id` | 0 |
| `bad_timestamp` | 0 |
| `negative_duration` | 0 |
| `under_60s` | 3 |
| `over_24h` | 1,787 |
| `missing_start_station` | 4,362 |
| `missing_end_station` | 23,980 |
| `missing_coordinates` | 27,480 |
| `outside_nyc` | 0 |
| `test_maintenance` | 0 |
| `unknown_rider` | 0 |
| `unknown_bike` | 0 |

## Saved files

| File | Rows | MB |
|---|---:|---:|
| dim_date.csv | 730 | 0.04 |
| dim_time.csv | 24 | 0.00 |
| dim_station.csv | 2,410 | 0.13 |
| dim_rider_type.csv | 2 | 0.00 |
| dim_bike_type.csv | 2 | 0.00 |
| agg_station_daily.csv | 133,836 | 2.91 |
| dashboard_trips.csv | 6,780,883 | 271.98 |
| trip_audit.parquet | 6,809,528 | 218.51 |
| fact_trips.csv | 1,723,480 | 195.47 |

**Detailed CSV.** Every flagged ride plus valid rides where `md5_number_lower(ride_id) % 4 = 0`. Do not use this file for ridership totals.

**Dashboard CSV.** Every valid ride, with the nine fields used by both BI models.

**Hyper.** BikeShare.hyper contains 7 tables. All row counts match their CSVs.

Checks covered source counts, unique valid ride IDs, orphan and null keys, calendar continuity, flags, duration bounds, distance bounds, station-day movements, and CSV round trips.
