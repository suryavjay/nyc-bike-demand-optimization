"""Build an audited row set. A single source row can fail multiple checks."""
RULES = {
    'outside_archive_month':"strftime(started_at, '%Y%m') <> archive_month",
    'missing_ride_id':'ride_id is null',
    'duplicate_ride_id':'is_copy',
    'bad_timestamp':'started_at is null or ended_at is null',
    'negative_duration':'seconds < 0',
    'under_60s':'seconds >= 0 and seconds < 60',
    'over_24h':'seconds > 86400',
    'missing_start_station':'start_station_id is null or start_station_name is null',
    'missing_end_station':'end_station_id is null or end_station_name is null',
    'missing_coordinates':'start_lat is null or start_lng is null or end_lat is null or end_lng is null',
    'outside_nyc':'''start_lat not between 40.47 and 40.93 or end_lat not between 40.47 and 40.93
                 or start_lng not between -74.27 and -73.68 or end_lng not between -74.27 and -73.68''',
    'test_maintenance':"regexp_matches(upper(concat_ws(' ',start_station_name,end_station_name)),'TEST|HQ')",
    'unknown_rider':'rider_type_key=0',
    'unknown_bike':'bike_type_key=0'
}


def clean(con):
    con.execute('''CREATE OR REPLACE TEMP TABLE duplicates AS
        SELECT ride_id, min(source_part*1000000000::BIGINT + source_row) AS keep_row
        FROM rides WHERE ride_id IS NOT NULL GROUP BY ride_id HAVING count(*)>1''')
    rules = ', '.join(f"if({sql},'{code}',NULL)" for code,sql in RULES.items())
    con.execute(f'''CREATE OR REPLACE TABLE audited AS WITH labeled AS (
        SELECT r.*, coalesce(source_part*1000000000::BIGINT+source_row<>keep_row,false) AS is_copy,
            epoch(ended_at-started_at) AS seconds,
            CASE lower(member_casual) WHEN 'member' THEN 1 WHEN 'subscriber' THEN 1
                WHEN 'casual' THEN 2 WHEN 'customer' THEN 2 ELSE 0 END::INTEGER AS rider_type_key,
            CASE lower(rideable_type) WHEN 'classic_bike' THEN 1 WHEN 'classic' THEN 1
                WHEN 'docked_bike' THEN 1 WHEN 'electric_bike' THEN 2 WHEN 'electric' THEN 2
                ELSE 0 END::INTEGER AS bike_type_key
        FROM rides r LEFT JOIN duplicates USING (ride_id)
        ), scored AS (
        SELECT *, concat_ws('|',{rules}) AS reason_code FROM labeled
        )
        SELECT * EXCLUDE(is_copy), reason_code='' AS is_valid FROM scored''')
    con.execute('DROP TABLE duplicates')
    con.execute('DROP TABLE rides')
    counts = dict(con.execute("""SELECT issue, count(*) FROM (
        SELECT unnest(string_split(reason_code,'|')) AS issue FROM audited WHERE NOT is_valid) GROUP BY issue""").fetchall())
    report = {reason:counts.get(reason,0) for reason in RULES}
    for reason, n in report.items():
        print(f'  {reason:26} {n:>10,}')
    return report
