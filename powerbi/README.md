# NYC bike share in Power BI

Open the project with a current **Power BI Desktop for Windows** build that supports [PBIP and the enhanced PBIR format](https://learn.microsoft.com/en-us/power-bi/developer/projects/projects-report). The project stores the model and report as text. The first refresh loads the rides.

## First open

1. Keep the `powerbi` and `data` folders together in their original positions. A fresh clone needs `make all` at the repository root to populate `data/processed`. A built copy already contains the inputs.
2. On Windows with Python 3.11 or newer, double-click **Open Bike Share.cmd**. It runs [open_project.py](open_project.py), which prepares a separate project under `.local/` with the CSV folder resolved and opens it in Desktop. A second launch reuses the copy for the same source revision. The script leaves tracked files alone.
3. Choose **Home → Refresh**. If prompted about a local folder, confirm that it is your checkout’s `data/processed` folder. After refresh, clear the three slicers and compare **Total Trips** with the valid count in [Insights](../docs/INSIGHTS.md). The date slicer spans full calendar years. Dates outside the downloaded periods can show empty results.
4. On **Stations & Geography**, right-click a station in the bar chart or station table and choose **Drill through → Station detail**. In Desktop edit mode, Ctrl-click **Back** to return.

## Direct open and changing the data folder

Open [BikeShare.pbip](BikeShare.pbip) directly if you want to edit the version-controlled project. In **Home → Transform data → Edit parameters**, set **DataFolder** to the full local path of `data/processed`, without a CSV filename. Apply changes and refresh. If Desktop opens Power Query first, select **Manage parameters**, update **DataFolder**, then **Close & Apply**.

The checked-in [parameter](BikeShare.SemanticModel/definition/expressions.tmdl) is relative to this folder. Power Query may require a fully qualified path when resolving `File.Contents`. The launcher sets that path only in the local copy. Keep machine-specific parameter values and Desktop’s `.pbi` cache out of source control.

## What the report shows

| Page | How to read it |
| --- | --- |
| Executive Overview | Compare the daily lines by day of month. Each line represents one observed month. Growth compares the latest full observed month with the previous available one. The first month is blank. |
| Time Patterns | Read down the matrix by local start hour and across by weekday. Darker cells indicate more starts. The columns alongside it compare average and median minutes on weekdays and weekends. |
| Stations & Geography | Larger circles mean more departures. Orange indicates a net loss of bikes, teal a gain. Set **Top N** between 1 and 50 to change the station and route rankings. The default is 10. Sort the station table on net flow to compare both extremes. |
| Station detail | The hidden drill-through target shows one station’s departures, arrivals, hourly activity, routes and rider mix. Arrival dates use the trip start date. |

The date, rider and bike slicers stay in sync across the three main pages. The map uses Azure Maps and needs that visual enabled for your tenant and access to its map service. The ranked table and charts still work if map rendering is unavailable.

## Model and checks

- `fact_trips` loads **every valid ride** from `dashboard_trips.csv`. It omits high-cardinality IDs and timestamps. The detailed audit CSV has a different purpose and sample size.
- Both station relationships point to `dim_station`. The start role is active. Fact-based arrival counts activate the end role with `USERELATIONSHIP`. Whole-day station measures use `agg_station_daily` until the selection requires ride-level data.
- `dim_date[date]` is the marked calendar key. The relationships use integer date keys. The two disconnected tables **Top N** and **Route rank** drive deterministic rankings of stations and ordered station pairs. The latter avoids storing a separate route string on every ride.
- Read the [business definitions and installed formulas](../docs/METRICS.md) before comparing filtered totals with Tableau.

The standard build runs [validate_model.py](validate_model.py) offline. It checks the project schemas, report bindings, visual bounds, TMDL declarations, model references and CSV headers. The [schema bundle](checks/fabric-schemas.json) contains the Microsoft schemas keyed by their published URLs, including the exact dependency aliases used in the files. The [Microsoft license](checks/Microsoft-LICENSE.txt) covers the [schema sources](https://github.com/microsoft/json-schemas) and the base theme supplied with Microsoft’s [authoring CLI](https://github.com/microsoft/skills-for-fabric).

Additional authoring checks used for this version are optional. These commands run from `powerbi/` with the indicated packages installed in a development environment.

| Check | Reproduce |
| --- | --- |
| PBIR structure and visual properties | `npx --yes --package @microsoft/powerbi-report-authoring-cli@0.5.0 powerbi-report-author validate BikeShare.pbip` |
| Power Query syntax | `node checks/check_m.cjs` with `@microsoft/powerquery-parser@0.18.4` available to Node |
| TMDL deserialization and `Model.Validate()` | `python checks/check_tmdl.py path/to/lib/net8.0` with Python.NET 3.2.1, .NET 8 and the extracted [Microsoft.AnalysisServices 19.120.4](https://www.nuget.org/packages/Microsoft.AnalysisServices/19.120.4) assemblies |

The native checks passed. Desktop refresh, DAX evaluation against a live model, map rendering, control behavior and the Windows file association still require a Desktop run.
