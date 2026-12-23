# Analysis choices

## Which rides count

- The input is the NYC monthly archive series. We discover names from the S3 inventory, skip Jersey City releases and annual bundles, and require a positive file size and an elapsed calendar month. We select the latest January and July independently. If the pair is unavailable, we take the latest two elapsed months. A file qualifies after download only if its size, ZIP integrity and readable parts check out.
- The month comes from the ride's local start. Some published records start just before the named month. We label these `outside_archive_month` and retain them in the audit. We never move those records into the comparison month. An end time in the next month is allowed.
- Timestamps are New York local wall times as supplied. Duration uses the timestamp difference with fractional seconds. A ride must last at least 60 seconds and at most 24 hours. The checks distinguish a negative duration from one in [0, 60). Dates and station flows use the start date even for overnight trips.
- Duplicate IDs keep the first source record in sorted archive, member and physical row order. Later occurrences fail `duplicate_ride_id`. Missing IDs have their own flag. A row can carry multiple pipe-separated reasons. The audit records source part and row, which together identify the raw record. Row numbering starts at one after the header.
- A station requires both ID and name. A coordinate requires a finite latitude and longitude at each endpoint. The inclusive screening box is 40.47–40.93° N and −74.27 to −73.68° longitude. It covers the NYC service area and nearby waterfronts. It is a coarse outlier check. We also flag TEST or HQ anywhere in either station name, ignoring case, as requested.
- The BI fact includes only records passing every rule. Missing stations use key 0 in the audit. Unknown rider or bike categories receive key 0 and a reason. If a start timestamp cannot be parsed, its audit keys default to the first day of the file month and hour zero, with `bad_timestamp`. These placeholder keys never affect a BI metric.

## Fields and grain

| Source | Standardized use |
|---|---|
| Current headers | Preserve ride IDs and station IDs as strings, including leading zeros and decimal suffixes. Trim whitespace and normalize empty values to null. |
| Older starttime and stoptime | Parse as started_at and ended_at. Use tripduration in seconds to derive a missing end column. |
| Older start/end station id, name, latitude and longitude | Remove spaces and punctuation from column names for matching, then map to the corresponding station and coordinate columns. |
| usertype | Subscriber → member and Customer → casual. Legacy records without a ride ID get a deterministic part and row identity. Duplicate detection on those IDs cannot find repeated legacy source trips. |
| rideable_type | classic_bike and docked_bike → classic, electric_bike → electric. Older tripduration files without a bike type are treated as classic. The source profile identifies those files. |

- Station ID defines identity across both roles. Some arrival IDs lose a trailing zero. Merge a one-decimal ID into its two-decimal equivalent only when both appear and their preferred names and median coordinates agree to seven decimal places. See [the complete crosswalk](STATION_ALIASES.csv). Other suffixes, different coordinates and unpaired IDs remain separate. Pick its most frequent valid label, then overall frequency and alphabetical order. Append the ID to repeated labels. Location is the median of valid endpoint readings for each coordinate. Keys are assigned by ascending text ID and can change on a refresh. No administrative boundary data was supplied, so boroughs and neighborhoods are omitted.
- Distance uses haversine displacement between raw endpoints, with a spherical Earth radius of 6,371.0088 km. We store three decimal places for kilometres and four for minutes. A round trip uses matching station IDs independent of GPS differences.
- The calendar includes complete years spanning the source starts, with ISO week numbers, Monday = 1 and observed US federal holidays. Saturday and Sunday define weekends. Morning Peak spans hours 07–09, Midday 10–15, Evening Peak 16–19, and Night all other hours.
- The daily average denominator counts dates with valid rides in scope. Dates between the comparison months have no observations. Growth compares the two observed periods, even when they are nonadjacent.
- A station-day exists if a station had at least one movement. Positive net flow means bikes left the station. A loop contributes a departure and an arrival. Tied routes sort by origin then destination key. Top N ranges from 1 through 50 and defaults to 10.
- The detailed CSV keeps flagged records and deterministically samples valid rows when needed. The [quality report](QUALITY.md) records the exact filter and counts. This file is intentionally unsuitable for estimating issue rates or total traffic. For both BI tools the narrower dashboard projection keeps every valid ride. The complete audit and both BI imports can be rebuilt from source.

## Execution

The build uses Python 3.11+ and Make. It was run on macOS ARM with portable Python and DuckDB, without either desktop BI application. The shell targets are designed for Linux and macOS. Dates, counts and hashes in the build reports identify the data actually used. The offline HTML preview is a third, aggregate-only check on the same facts. The managed cloud environment is private and keeps its package manager preset alongside the four additional allowed hosts.
