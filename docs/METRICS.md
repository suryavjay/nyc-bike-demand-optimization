# Shared measures

Both tools count the same rows in `dashboard_trips.csv`. It holds every valid ride. Power BI imports it as `fact_trips`. The larger detailed schema and sampled IDs are for auditing only.

Station views use `agg_station_daily.csv` for whole-day totals. Use the same dates with no bike or rider filter when comparing those views. In Power BI the active station role is origin. Arrival calculations on the fact activate the destination relationship with `USERELATIONSHIP`. In Tableau the traffic measures come from the daily station source, and the trip source has a separate destination role.

## Matching filter context

- Group by full observed start month in chronological order for growth. Keep both months visible in Tableau and compute across Month. Power BI retrieves the previous observed month even if the date slicer hides it. These are two observed periods, which can be several calendar months apart.
- For the Tableau peak, address the table calculation by start hour across all 24 hours and partition by any other group in the view. Both tools return 0–23.
- The Top N control defaults to 10 and accepts 1 through 50. The Tableau rank fields return 1 for members of the selection. Read the corresponding count for the magnitudes. The Power BI measures return counts for the selected ranks. Routes include both station roles, so A → B and B → A count separately.
- Time uses New York wall time. Duration is rounded to four decimal places in minutes and distance to three in kilometres per ride before aggregating. Percentages divide by trips left after filters.

## Installed formulas

The build reads these expressions directly from [TMDL](../powerbi/BikeShare.SemanticModel/definition/tables/_Measures.tmdl) and [the workbook](../tableau/BikeShare.twb).

### Total Trips

Count valid rides in the current selection. Each valid source ride contributes one row.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `COUNTROWS(fact_trips)` | `COUNT([start_date_key])` |

### Average Trip Duration (min)

Mean elapsed minutes, equally weighted by ride.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `AVERAGE(fact_trips[duration_min])` | `AVG([duration_min])` |

### Median Trip Duration (min)

Middle elapsed time. For an even count take the mean of the two middle observations.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `MEDIAN(fact_trips[duration_min])` | `MEDIAN([duration_min])` |

### Average Distance (km)

Mean great-circle distance between recorded endpoints, in kilometres.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `AVERAGE(fact_trips[distance_km])` | `AVG([distance_km])` |

### Member Share %

Member rides divided by all selected rides.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `DIVIDE(CALCULATE([Total Trips], KEEPFILTERS(dim_rider_type[rider_type] = "member")) + 0, [Total Trips])` | `COUNT(IF [rider_type] = "member" THEN [start_date_key] END) / COUNT([start_date_key])` |

### Casual Share %

Casual rides divided by all selected rides.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `DIVIDE(CALCULATE([Total Trips], KEEPFILTERS(dim_rider_type[rider_type] = "casual")) + 0, [Total Trips])` | `COUNT(IF [rider_type] = "casual" THEN [start_date_key] END) / COUNT([start_date_key])` |

### E-bike Share %

Electric rides divided by all selected rides.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `DIVIDE(CALCULATE([Total Trips], KEEPFILTERS(dim_bike_type[bike_type] = "electric")) + 0, [Total Trips])` | `COUNT(IF [bike_type] = "electric" THEN [start_date_key] END) / COUNT([start_date_key])` |

### Trips per Day

Selected trips divided by distinct local start dates with valid trips in the selection.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `DIVIDE([Total Trips], DISTINCTCOUNT(fact_trips[start_date_key]))` | `COUNT([start_date_key]) / COUNTD([start_date_key])` |

### Peak Hour

Local clock hour with most starts. Choose the earliest on ties.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `VAR HoursWithRides = FILTER(ADDCOLUMNS(VALUES(dim_time[hour]), "@Trips", [Total Trips]), [@Trips] > 0) RETURN MINX(TOPN(1, HoursWithRides, [@Trips], DESC, dim_time[hour], ASC), dim_time[hour])` | `WINDOW_MIN(IF COUNT([start_date_key]) = WINDOW_MAX(COUNT([start_date_key])) THEN MIN([start_time_key]) END)` |

### Departures

Count starts at the station in the selected period.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `IF(NOT (ISFILTERED(dim_time) \|\| ISFILTERED(dim_rider_type) \|\| ISFILTERED(dim_bike_type) \|\| ISFILTERED(fact_trips)), SUM(agg_station_daily[departures]), [Total Trips])` | `SUM([daily_departures])` |

### Arrivals

Count ends at the station, attributed to the start date of the ride.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `IF(NOT (ISFILTERED(dim_time) \|\| ISFILTERED(dim_rider_type) \|\| ISFILTERED(dim_bike_type) \|\| ISFILTERED(fact_trips)), SUM(agg_station_daily[arrivals]), CALCULATE([Total Trips], USERELATIONSHIP(fact_trips[end_station_key], dim_station[station_key])))` | `SUM([daily_arrivals])` |

### Station Net Flow

Departures less arrivals. A positive number means the station lost bikes to riders.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `[Departures] - [Arrivals]` | `SUM([daily_departures]) - SUM([daily_arrivals])` |

### Round-Trip %

Fraction of rides that ended at their origin station ID.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `DIVIDE(SUM(fact_trips[is_round_trip]), [Total Trips])` | `AVG([is_round_trip])` |

### Period-over-Period Trip Growth %

Percent change in counts between consecutive observed months. The first month is blank.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `VAR LastKey = MAX(fact_trips[start_date_key]) VAR FirstKey = INT(LastKey / 100) * 100 + 1 VAR PriorKey = CALCULATE(MAX(fact_trips[start_date_key]), REMOVEFILTERS(dim_date), fact_trips[start_date_key] < FirstKey) VAR PriorFirst = INT(PriorKey / 100) * 100 + 1 VAR PriorTrips = CALCULATE([Total Trips], REMOVEFILTERS(dim_date), fact_trips[start_date_key] >= PriorFirst, fact_trips[start_date_key] <= PriorKey) VAR NowTrips = CALCULATE([Total Trips], REMOVEFILTERS(dim_date), fact_trips[start_date_key] >= FirstKey, fact_trips[start_date_key] < FirstKey + 100) RETURN IF(NOT ISBLANK(PriorKey) && NOT ISBLANK(LastKey), DIVIDE(NowTrips - PriorTrips, PriorTrips))` | `IF LOOKUP([Total Trips], -1) > 0 THEN [Total Trips] / LOOKUP([Total Trips], -1) - 1 END` |

### Top N Stations

Rank origins by departures, then by ascending station key. Show ranks 1 through N.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `VAR Cutoff = [Selected N] VAR Ranked = TOPN(Cutoff, ADDCOLUMNS(ALLSELECTED(dim_station[station_name]), "@Departures", [Departures], "@Key", CALCULATE(MIN(dim_station[station_key]))), [@Departures], DESC, [@Key], ASC) RETURN IF(CONTAINS(Ranked, dim_station[station_name], SELECTEDVALUE(dim_station[station_name])) && [Departures] > 0, [Departures])` | `INT(RANK_UNIQUE(SUM([daily_departures]) - MIN([station_key]) / 100000.0, "desc") <= [Parameters].[Top N])` |

### Top N Routes

Rank directed station pairs by trip count, then ascending origin and destination keys. Include loops.

| Power BI · DAX | Tableau · calculated field |
|---|---|
| `VAR Slot = SELECTEDVALUE('Route rank'[Position]) VAR GroupsByRoute = SUMMARIZE(fact_trips, fact_trips[start_station_key], fact_trips[end_station_key], "@Trips", COUNTROWS(fact_trips)) VAR RankedPairs = TOPN(Slot, GroupsByRoute, [@Trips], DESC, fact_trips[start_station_key], ASC, fact_trips[end_station_key], ASC) VAR ThisRoute = TOPN(1, RankedPairs, [@Trips], ASC, fact_trips[start_station_key], DESC, fact_trips[end_station_key], DESC) RETURN IF(Slot > 0 && Slot <= [Selected N] && COUNTROWS(RankedPairs) = Slot, MAXX(ThisRoute, [@Trips]))` | `INT(RANK_UNIQUE(COUNT([start_date_key]) - MIN([start_station_key]) / 100000.0 - MIN([end_station_key]) / 10000000000.0, "desc") <= [Parameters].[Top N])` |

## Supporting expressions

| Helper | DAX | Tableau |
|---|---|---|
| Day class | — | `IF [is_weekend] = 1 THEN "Weekend" ELSE "Weekday" END` |
| Day of month | — | `[start_date_key] % 100` |
| Metric selector | — | `"Trips"` |
| Month | — | `LEFT(STR([start_date_key]), 4) + "-" + MID(STR([start_date_key]), 5, 2)` |
| Route | — | `IF NOT ISNULL([start_date_key]) THEN [station_name] + " → " + [destination_station_name] END` |
| Route name | `VAR Slot = SELECTEDVALUE('Route rank'[Position]) VAR GroupsByRoute = SUMMARIZE(fact_trips, fact_trips[start_station_key], fact_trips[end_station_key], "@Trips", COUNTROWS(fact_trips)) VAR RankedPairs = TOPN(Slot, GroupsByRoute, [@Trips], DESC, fact_trips[start_station_key], ASC, fact_trips[end_station_key], ASC) VAR ThisRoute = TOPN(1, RankedPairs, [@Trips], ASC, fact_trips[start_station_key], DESC, fact_trips[end_station_key], DESC) VAR OriginKey = MAXX(ThisRoute, fact_trips[start_station_key]) VAR DestinationKey = MAXX(ThisRoute, fact_trips[end_station_key]) RETURN IF(Slot > 0 && Slot <= [Selected N] && COUNTROWS(RankedPairs) = Slot, LOOKUPVALUE(dim_station[station_name], dim_station[station_key], OriginKey) & " → " & LOOKUPVALUE(dim_station[station_name], dim_station[station_key], DestinationKey))` | — |
| Route score | — | `COUNT([start_date_key]) - MIN([start_station_key]) / 100000.0 - MIN([end_station_key]) / 10000000000.0` |
| Selected N | `SELECTEDVALUE('Top N'[N], 10)` | — |
| Selected metric | — | `CASE [Parameters].[Metric selector] WHEN "Trips" THEN [Total Trips] WHEN "Average minutes" THEN [Average Trip Duration (min)] WHEN "Average km" THEN [Average Distance (km)] END` |
| Selected station | `SELECTEDVALUE(dim_station[station_name], "Select a station")` | — |
| Service month | — | `LEFT(STR([date_key]), 4) + "-" + MID(STR([date_key]), 5, 2)` |
| Station score | — | `SUM([daily_departures]) - MIN([station_key]) / 100000.0` |
| Top N | — | `10` |
