# Bike share in Tableau

Run `make all` from the repository root, then open the generated **tableau/BikeShare.twbx** in Tableau Desktop 2025.1 or newer. The package contains a snapshot of the seven dashboard CSVs. It works independently of the project directory. The first load may take time while Tableau reads the trip records.

On **Executive Overview**, clear any selected marks. Compare **Trips** and the two month bars with the [computed findings](../docs/INSIGHTS.md). Select a month bar and check that the Trips card switches to that month's count. Select it again or click empty space to restore both months.

## Reading the views

| View | Interaction and interpretation |
|---|---|
| Executive Overview | Select a bar for month, rider or bike to filter the other worksheets. A single rider or bike selection changes the denominator of the share cards. Use the unfiltered view for the overall mix. |
| Daily trend | The metric selector changes this line between trip count, average minutes and average kilometres. Lines align on day of month so unobserved months are never connected. Match each line to its month bar by color, or hover for details. |
| Trips by month | Hover to compare trip totals with the previous observed month. The first mark has no baseline. The daily average uses dates with at least one matching trip. |
| Stations and Time Patterns | Set **Top N** from 1 through 50 for the station and directed route rankings. Both default to 10. The **Service month** filter applies to the station map, station ranking and daily net flow. The route and hour views cover the entire observation window. |
| Station map | Larger circles indicate more departures. Orange signals a loss of bikes and blue a gain. Hover over a ranked station to find it on the map. Select a circle to inspect its daily balance, then clear it to see the network total of zero. |
| Start by weekday | Each cell counts all valid trips starting in a local hour and weekday. Darker shades mean more trips. The hourly bars include peak hour and rider shares in the tooltip. |

The time and station dashboard uses the same dates and riders as a fully cleared Executive Overview. Its separate controls let you inspect station demand without changing the network baseline. If map tiles are unavailable, check Tableau's map-service access and use the ranking and tooltips for station values.

## Refreshing and reconnecting

1. Run `make all` from the project root to regenerate the data, tests and packaged workbook. In a source-only checkout the large data files and packaged workbook are generated locally.
2. Open [BikeShare.twb](BikeShare.twb) for a live connection to the current CSVs. Keep `tableau/` and `data/` beside each other. The two text connections resolve `../data/processed/` from the workbook folder.
3. If Tableau asks where the files are, choose **Edit Connection** on the Data Source page for **Trips**, then select `data/processed/dashboard_trips.csv`. Repeat for **Station activity** using `data/processed/agg_station_daily.csv`. All dimensions are in that same directory. The destination role also points to `dim_station.csv`. Refresh both data sources.
4. To package the updated live workbook, use **File → Save As → Tableau Packaged Workbook (.twbx)**. The command `.venv/bin/python tableau/package.py` creates the same kind of portable snapshot from the checked-in XML. Packaged data is readable by recipients. Check the [source terms](https://citibikenyc.com/system-data) before distributing any file.

When Hyper is available, the pipeline also creates `data/processed/BikeShare.hyper`. This multi-table extract is available for separate analysis through Tableau's Hyper connector. Both delivered workbooks use the CSV model. To cache the same logical relationships for faster repeated queries, use **Data → [data source] → Extract Data** on each live source and save a separate workbook.

## Model and reproducibility

- **Trips** includes one row for each valid ride. The table relates to the calendar, hour, rider, bike and two roles of the station dimension. Trip count uses the non-null start date key. The detailed ride-ID export is excluded from this model.
- **Station activity** relates daily arrivals and departures to station and date. The shared start date determines the day of both movements. The workbook maps CSV columns `departures` and `arrivals` to `daily_departures` and `daily_arrivals` to distinguish source fields from the aggregate measures.
- Ranking uses counts with a fractional tie-breaker for ascending numerical station keys. Directed routes break ties by origin and then destination. Both roles use five-digit key space. The native Top N filter reduces the candidate set before the matching table-calculation filter. See [metric definitions](../docs/METRICS.md) for the actual formulas.
- Edit `tableau/generate.py` and run `.venv/bin/python tableau/generate.py` to regenerate the version-controlled XML. Direct edits to the generated file get overwritten. Run `.venv/bin/python tableau/validate_workbook.py` from the project root to check the generated file, CSV headers, logical fields, relationships, formula references, shelves, action targets, parameter bindings and dashboard layout. The package builder verifies ZIP integrity and the embedded data links.
- Desktop import, calculation execution, mark rendering, map tiles, tooltips and interactions require a Tableau Desktop smoke test. XML parsing alone cannot certify these behaviors.

Tableau's guides cover [relationships](https://help.tableau.com/current/pro/desktop/en-us/relate_tables.htm), [filter actions](https://help.tableau.com/current/pro/desktop/en-us/actions_filter.htm), [table calculations](https://help.tableau.com/current/pro/desktop/en-us/functions_functions_tablecalculation.htm) and [packaging](https://help.tableau.com/current/pro/desktop/en-us/save_savework_packagedworkbooks.htm).
