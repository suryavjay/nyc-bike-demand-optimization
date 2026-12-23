"""Cross-check materialized exports, reports and documentation independently of the build."""
import json
from datetime import datetime
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from collections import Counter
import duckdb
from src.download import ROOT
from src.metrics import render,formulas,DEFINITIONS

DATA=ROOT/'data/processed'
DOCS=ROOT/'docs'


def test_documented_formulas_are_exact():
    assert (DOCS/'METRICS.md').read_text()==render()
    dax,tableau=formulas(ROOT)
    assert len(DEFINITIONS)==16
    assert 'USERELATIONSHIP' in dax['Arrivals']
    assert 'daily_departures' in tableau['Station Net Flow']
    assert 'daily_arrivals' in tableau['Station Net Flow']


def test_xml_and_json():
    files=[p for d in ('tableau','powerbi','docs','data/raw') for p in (ROOT/d).rglob('*') if p.is_file()]
    counts=Counter()
    for path in files:
        if path.suffix in ('.xml','.twb'):
            ET.parse(path)
            counts['xml']+=1
        if path.suffix in ('.json','.pbip','.pbir','.pbism') or path.name=='.platform':
            json.loads(path.read_text('utf-8-sig'))
            counts['json']+=1
    print('Parse counts',dict(counts))
    assert counts['xml'] and counts['json']>=10


def test_full_export_and_audit_agree():
    report=json.loads((DOCS/'VALIDATION.json').read_text())
    profile=json.loads((DOCS/'INPUT_PROFILE.json').read_text())
    assert sum(f['rows'] for f in profile['parts'])==report['source_rows']
    with duckdb.connect() as con:
        con.execute("SET threads=4; SET memory_limit='1800MB'")
        audit=con.read_parquet(str(DATA/'trip_audit.parquet'))
        lean=con.read_csv(str(DATA/'dashboard_trips.csv'),header=True)
        # Compare row counts and independent sums, at each date/hour/rider/bike grain.
        keys='start_date_key,start_time_key,rider_type_key,bike_type_key'
        query=f'''SELECT {keys},count(*),sum(is_round_trip),sum(start_station_key),
            sum(end_station_key),sum(round(distance_km*1000)::BIGINT),sum(round(duration_min*10000)::BIGINT)
            FROM {{}} GROUP BY ALL ORDER BY 1,2,3,4'''
        a=con.execute(query.format('audit where is_valid')).fetchall()
        b=con.execute(query.format('lean')).fetchall()
        assert a==b
        assert sum(row[4] for row in b)==report['valid_rows']
        expected=con.execute('''select count(*) from audit where not is_valid or
                 md5_number_lower(ride_id) % ? = 0''',[report['sample_divisor']]).fetchone()[0]
        assert expected==report['files']['fact_trips.csv']['rows']
        assert report['files']['fact_trips.csv']['bytes']<=300_000_000
        flows=con.read_csv(str(DATA/'agg_station_daily.csv'),header=True)
        assert con.execute('select sum(net_flow),sum(departures),sum(arrivals) from flows').fetchone()==(
            0,report['valid_rows'],report['valid_rows'])


def test_source_and_report_labels():
    report=json.loads((DOCS/'VALIDATION.json').read_text())
    label='REAL' if report['real'] else 'SYNTHETIC'
    assert (ROOT/'DATA_SOURCE.txt').read_text().startswith(label)
    insights=(DOCS/'INSIGHTS.md').read_text()
    assert label in insights and f"{report['valid_rows']:,}" in insights
    assert len(re.findall(r'^## \d+\.',insights,re.M))==8
    preview=(DOCS/'PREVIEW.html').read_text()
    assert str(report['valid_rows']) in preview and '@@DATA@@' not in preview
    if not report['real']:
        assert all('SYNTHETIC FALLBACK' in p.read_text() for p in [ROOT/'README.md',DOCS/'KNOWN_LIMITATIONS.md'])


def test_preview_matches_complete_daily_and_hourly_counts():
    """Check the offline chart, table and heatmap inputs against the full BI export."""
    html = (DOCS / 'PREVIEW.html').read_text()
    assert not re.search(r'@@[A-Z]+@@', html)
    match = re.search(r'<script type="application/json" id="data">(.+?)</script>', html, re.S)
    assert match, 'Missing dashboard data'
    data = json.loads(match.group(1))
    daily = {}
    hours = {'all': [0] * 168}
    with duckdb.connect() as con:
        con.execute("SET threads=4")
        trips = con.read_csv(str(DATA / 'dashboard_trips.csv'), header=True)
        counts = con.execute("""SELECT start_date_key, start_time_key, count(*)
                                FROM trips GROUP BY 1, 2""").fetchall()
    for date_key, hour, n in counts:
        day = datetime.strptime(str(date_key), '%Y%m%d')
        month = day.strftime('%Y-%m')
        daily.setdefault(month, Counter())[str(day.day)] += n
        assert 0 <= hour < 24
        slot = day.weekday() * 24 + hour
        hours.setdefault(month, [0] * 168)[slot] += n
        hours['all'][slot] += n
    assert data['months'] == sorted(daily)
    assert data['series'] == daily
    assert set(data['views']) == set(hours)
    for period, expected in hours.items():
        assert data['views'][period]['hours'] == expected
        assert data['views'][period]['count'] == sum(expected)


def test_static_paths():
    for d in ['powerbi','tableau']:
        for p in (ROOT/d).rglob('*'):
            if p.suffix in ('.json','.tmdl','.twb','.pbir','.pbip','.pbism','.xml'):
                raw=p.read_text()
                assert str(ROOT) not in raw and '/Users/' not in raw and not re.search(r'[A-Z]:\\Users\\',raw)
