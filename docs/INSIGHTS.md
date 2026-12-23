# NYC bike share • January 2026 and July 2026

> **REAL DATA** · NYC bike share public trip records.

**6,780,883 valid trips** across **62 riding days**. The quality checks
flagged 28,645 of 6,809,528 records. All figures use the full valid population.

## 1. Trips per day rose 175.40% from January 2026 to July 2026

| Start month | Days with trips | Trips | Trips per day | Member share | E-bike share |
|---|---:|---:|---:|---:|---:|
| January 2026 | 31 | 1,806,316 | 58,268.26 | 91.07% | 72.42% |
| July 2026 | 31 | 4,974,567 | 160,469.90 | 79.57% | 73.46% |

Total ridership rose 175.40%, a difference of **3,168,251 trips**.
The quietest active day was **January 25, 2026** with **3,039 trips**,
compared with a median of **54,777.0** per day that month. Two months alone
cannot establish a recurring seasonal pattern or explain the change.

## 2. The busiest hour was 17:00–18:00

That hour accounted for **590,981 starts** (8.72%) across all days.
On weekdays, the busiest hour of the morning peak was **08:00–09:00**
(403,731 starts). The evening peak reached **487,005 starts**
at **17:00–18:00**. These are totals across the selected dates in New York local time.

## 3. Average daily ridership was 20.06% lower on weekends

| Day type | Days | Trips | Trips per day | Mean minutes | Median minutes |
|---|---:|---:|---:|---:|---:|
| Monday–Friday | 45 | 5,208,019 | 115,733.76 | 11.95 | 8.66 |
| Saturday–Sunday | 17 | 1,572,864 | 92,521.41 | 13.89 | 9.65 |

Compared with weekdays, average trip duration was **1.94 minutes higher** on weekends.
Holidays stay in their calendar day group.

## 4. Members accounted for 82.63% of starts

| Rider | Trips | Share | Mean minutes | Median minutes | Mean distance (km) | Round trips |
|---|---:|---:|---:|---:|---:|---:|
| Member | 5,603,223 | 82.63% | 11.20 | 8.28 | 1.96 | 1.54% |
| Casual | 1,177,660 | 17.37% | 18.08 | 12.37 | 2.15 | 4.87% |

Compared with members, casual riders recorded a median duration **4.09 minutes higher**.
Distance measures straight-line displacement between endpoints. A longer ride can cover little ground by this measure.

## 5. E-bikes carried 73.18% of trips

Riders took **4,962,368 electric trips** across the two months, including 1,308,078 in January 2026
and 3,654,290 in July 2026. E-bike share changed by **+1.04 percentage points**.
Fleet availability would help separate supply effects from rider preference.

## 6. Pier 61 at Chelsea Piers led departures

The busiest origin recorded **25,125 departures** (0.37% of all starts).
The top 5 origins together accounted for **1.64%**.

| Rank | Station | Departures | Arrivals | Net flow |
|---:|---|---:|---:|---:|
| 1 | Pier 61 at Chelsea Piers | 25,125 | 25,219 | -94 |
| 2 | W 21 St & 6 Ave | 24,218 | 24,308 | -90 |
| 3 | 9 Ave & W 33 St | 20,882 | 20,978 | -96 |
| 4 | W 31 St & 7 Ave | 20,853 | 20,923 | -70 |
| 5 | Broadway & E 14 St | 20,003 | 19,894 | +109 |

## 7. Eastern Pkwy & Kingston Ave had the largest net outflow

**4,941 departures** and **4,249 arrivals** left a gap of **+692 trips**.
At the other extreme, **Greenwich St & W Houston St** had 10,474 departures and
11,119 arrivals (-645 net). Positive flow means departures exceeded arrivals.
These are candidates for a closer look at rebalancing. Trip records alone cannot reveal
how often bikes or empty docks ran out.

## 8. The busiest directed route carried 2,844 trips

**Central Park S & 6 Ave → Central Park S & 6 Ave** accounted for **0.042%**
of all trips. Among trips between distinct stations, **55 Ave & Center Blvd → Vernon Blvd & 50 Ave** led with **1,533** rides. Across the network, **143,858 trips**
(2.12%) returned to their starting station.

---

[Reproduce the queries](../src/insights.py) · [Metric definitions](METRICS.md) · [Source and scope](../DATA_SOURCE.txt)

Dates and hours follow trip starts. Daily averages use dates with at least one valid trip.
Each route is an ordered station pair, including same-station
returns. Ties use the earliest hour or lowest station ID in text order. Calculations use unrounded
values. Displayed rates and means are rounded.
