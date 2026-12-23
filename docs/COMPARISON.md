# Working with both reports

| Task | Power BI | Tableau |
|---|---|---|
| Verify demand | Refresh the import, clear date, rider and bike slicers, and check Total Trips. | Use the packaged workbook or reconnect the CSVs. Clear dashboard selections and read Total Trips. |
| Compare months | DAX finds the prior observed month even if a slicer hides it. | Keep both month marks in view so LOOKUP can see the prior mark. |
| Find peaks | The matrix uses a conditional background and a start-hour measure. | The heatmap uses color at the weekday and hour grain. Use the metric parameter for a different view of demand. |
| Explore a station | Start is the active relationship. The arrival measure activates the end role for trip-level filters. Drill through to inspect one station. | Separate start and destination roles describe routes. The station views use the daily source, with highlight actions for comparison. |
| Share the result | The project separates the report layout and semantic model. Refreshing a new checkout requires local CSVs. | The XML workbook is easy to diff. The packaged workbook travels with a snapshot of the seven inputs. |

For a like-for-like check, start with both months, clear rider and bike filters, and use N = 10.
Match total trips, each month's count, the peak hour and departures at the busiest origin to
[the computed findings](INSIGHTS.md). The sum of station net flow across the network must be zero.
The shared [metric guide](METRICS.md) shows the exact formulas used by both tools.
