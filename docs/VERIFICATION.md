# Release checks

This record covers the January and July 2026 build. For the latest run, use [the current input manifest](../DATA_SOURCE.txt), [machine-readable validation](VALIDATION.json) and [quality report](QUALITY.md).

## Reproduction

A fresh, local Git clone with no raw archives and no Python environment ran `make all` on macOS ARM with Python 3.11. It retrieved the S3 listing, selected the two files and downloaded 1,328,131,233 bytes. Both SHA-256 hashes matched the original downloads. The next runs used the verified local copies. A separate offline test checkout ran through the simulated-data branch after failed connections and passed the same tests with the synthetic warnings in place.

| Check | Evidence |
|---|---|
| Source and eligibility | Seven CSV parts contained 6,809,528 rows. The pipeline admitted 6,780,883 and kept 28,645 excluded rows in the audit. |
| Dimensions and station accounting | No orphaned or null fact keys. All station-day movements reconcile in both directions. The sum of net flow across the 133,836 station-days was zero. |
| Station identity | 70 trailing-zero ID pairs had the same preferred label and matching median coordinates. The alias regression test keeps pairs with conflicting names or locations separate. |
| Export parity | The tests compare the complete BI projection with the valid audit rows at date, hour, rider and bike grain. The comparisons cover trips, station keys, loop counts, duration and distance. Hyper copied and recounted all seven sources. |
| Project syntax | 56 JSON documents, including JSON-based project files and manifests, parsed successfully. All 50 modeled Power BI project documents passed Microsoft schemas. Two theme files and 13 reference schemas were checked separately. |
| Power BI | Microsoft’s report authoring CLI reported zero errors and warnings. TOM deserialized 14 TMDL files and validated 10 tables, 19 measures and 8 relationships. The Microsoft M parser accepted 11 expressions. Local checks covered 38 visuals on the three report pages and hidden drill-through target. |
| Tableau | Tableau’s Document API read both source and packaged workbooks. The XML validator checked eight relationships, 24 calculated fields, 19 worksheets, two dashboards, two parameters and six actions. The package builder checked CRCs and all seven embedded CSV references. |
| Metrics and preview | The build read all 16 shared measures from both artifacts into the metric guide. DOM tests exercised the offline preview’s month buttons, keyboard navigation, 168 heatmap cells and station sorting. |

## Values to verify in Desktop

| Selection | Expected value |
|---|---:|
| Clear all filters | 6,780,883 trips |
| January 2026 | 1,806,316 trips |
| July 2026 | 4,974,567 trips |
| All dates, 17:00–18:00 | 590,981 trips |
| Pier 61 at Chelsea Piers | 25,125 departures |
| Eastern Pkwy & Kingston Ave | +692 net flow |

The BI applications were unavailable. The checks do not establish that either application rendered its layouts, executed formulas and interactions correctly, refreshed against a particular installation or reached map services.

## Offline dashboard

The HTML preview renders independently of Power BI and Tableau. Each build checks daily counts and every heatmap cell against the complete trip export, including both monthly filters and the combined view.

For this release, UI UX Pro Max guided the interaction changes. Taste Skill checked the layout at widths from 320 to 1440 pixels. At 320 pixels the layout also passed checks with 16, 20 and 32 pixel browser text. The desktop and phone checks covered month switching, day and hour controls, table opening and dismissal, keyboard navigation and focus return.

Separate DOM tests compared every daily count in the table and CSV export with the embedded series, checked the three station rankings and stepped through all 504 heatmap cells across the three views. The CSV tests decoded the download in memory. The embedded trip data matched the prior release byte for byte.
