"""Raise on lost or multiplied rows, invalid foreign keys, and inconsistent aggregates."""
from pathlib import Path
import json


def require(condition, message):
    if not condition:
        raise ValueError(message)


def scalar(con, sql):
    return con.execute(sql).fetchone()[0]


def validate(con, source_rows, issues):
    n, good, unique_valid = con.execute('''SELECT count(*),count(*) FILTER (WHERE is_valid),
        count(DISTINCT ride_id) FILTER (WHERE is_valid) FROM trips''').fetchone()
    require(n==source_rows and 0<good<=n, 'Source-to-fact row reconciliation failed')
    require(unique_valid==good,'Null or duplicate valid ride IDs')
    require(not scalar(con, '''SELECT count(*) FROM trips WHERE is_valid IS NULL OR reason_code IS NULL
        OR is_valid <> (reason_code='') OR is_round_trip NOT IN (0,1)
        OR (is_valid AND (started_at IS NULL OR ended_at IS NULL OR duration_min NOT BETWEEN 1 AND 1440
            OR distance_km IS NULL OR distance_km NOT BETWEEN 0 AND 100 OR rider_type_key=0 OR bike_type_key=0
            OR start_station_key=0 OR end_station_key=0 OR is_round_trip<>(start_station_key=end_station_key)::INT
            OR abs(epoch(ended_at-started_at)/60-duration_min)>0.000051))'''), 'Invalid status, duration or distance')
    require(sum(issues.values())==scalar(con, """SELECT coalesce(sum(len(string_split(reason_code,'|'))),0)
        FROM trips WHERE NOT is_valid"""), 'Issue counts do not reconcile')
    for dim, keys in {'date':['start_date_key'], 'time':['start_time_key'], 'station':['start_station_key','end_station_key'],
                      'rider_type':['rider_type_key'], 'bike_type':['bike_type_key']}.items():
        k=dim+'_key'
        require(scalar(con,f'SELECT count(*)=count(DISTINCT {k}) FROM dim_{dim}'), 'Nonunique '+k)
        for fk in keys:
            require(not scalar(con,f'SELECT count(*) FROM trips t ANTI JOIN dim_{dim} d ON t.{fk}=d.{k}'),
                    'Null or orphaned key '+fk)
    require(scalar(con,'SELECT count(*)=date_diff(\'day\',min(date),max(date))+1 FROM dim_date'), 'Calendar gaps')
    require(scalar(con,'SELECT count(*)=24 AND min(hour)=0 AND max(hour)=23 FROM dim_time'), 'Time gaps')
    require(scalar(con,'SELECT count(*)=count(DISTINCT lower(station_name)) FROM dim_station'), 'Station label collisions')
    require(scalar(con,f'''SELECT sum(departures)=sum(arrivals) AND sum(net_flow)=0
        AND bool_and(net_flow=departures-arrivals) AND count(*)=count(DISTINCT (station_key,date_key))
        AND sum(departures)={good} FROM agg_station_daily'''),
        'Invalid station flow')
    for role, measure in [('start','departures'),('end','arrivals')]:
        bad=scalar(con,f'''SELECT count(*) FROM (
            SELECT {role}_station_key AS station_key,start_date_key AS date_key,count(*) AS n
            FROM dashboard_trips GROUP BY 1,2
        ) a FULL JOIN agg_station_daily b USING (station_key,date_key)
        WHERE coalesce(n,0)<>coalesce({measure},0)''')
        require(bad==0,f'Wrong {role} counts at {bad} station-days')
    require(scalar(con,'SELECT count(*) FROM dashboard_trips')==good, 'Dashboard rows do not match')
    return n,good


def check_csv(con, path, expected):
    rows = con.execute("SELECT count(*) FROM read_csv(?,header=true,all_varchar=true)",[str(path)]).fetchone()[0]
    require(rows==expected,f'{path.name}: expected {expected} rows, found {rows}')
    return dict(rows=rows,bytes=path.stat().st_size)


def write_report(root, real, n, good, issues, exports, divisor, hyper):
    report = dict(real=real, source_rows=n, valid_rows=good, invalid_rows=n-good, issue_counts=issues,
                  sample_divisor=divisor, files=exports, hyper=hyper)
    (root/'docs/VALIDATION.json').write_text(json.dumps(report,indent=2)+'\n')
    label = 'REAL • NYC bike share' if real else 'SYNTHETIC SIMULATION ONLY'
    lines=['# Data quality and reconciliation','',f'**{label}** · {n:,} source rows, {good:,} valid, '
           f'{n-good:,} excluded ({(n-good)/n:.2%}). Every source record is in the Parquet audit.','',
           'A trip can fail more than one check. Counts below overlap.','',
           '| Check | Flagged rows |','|---|---:|']
    lines += [f'| `{issue}` | {count:,} |' for issue,count in issues.items()]
    lines += ['', '## Saved files','','| File | Rows | MB |','|---|---:|---:|']
    lines += [f'| {name} | {stats["rows"]:,} | {stats["bytes"]/1e6:.2f} |' for name,stats in exports.items()]
    sample = (f"Every flagged ride plus valid rides where `md5_number_lower(ride_id) % {divisor} = 0`."
              if divisor>1 else "All source records, including flagged rides.")
    lines += ['', '**Detailed CSV.** '+sample+' Do not use this file for ridership totals.',
              '', '**Dashboard CSV.** Every valid ride, with the nine fields used by both BI models.',
              '', f'**Hyper.** {hyper}', '', 'Checks covered source counts, unique valid ride IDs, orphan and null keys, '
              'calendar continuity, flags, duration bounds, distance bounds, station-day movements, and CSV round trips.']
    (root/'docs/QUALITY.md').write_text('\n'.join(lines)+'\n')
    print(label, report,flush=True)
