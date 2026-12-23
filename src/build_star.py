"""Build two dashboard inputs from a single full trip audit. All paths are repo-relative."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import tempfile
import duckdb
import holidays
from .download import ROOT, MANIFEST
from .ingest import ingest
from .clean import clean
from .validate import validate, check_csv, write_report, require
from .extract import build_hyper
from .insights import write_insights

ORDERING = {'dim_date':'date_key','dim_time':'time_key','dim_station':'station_key',
            'dim_rider_type':'rider_type_key','dim_bike_type':'bike_type_key',
            'agg_station_daily':'date_key,station_key'}
TABLES = [*ORDERING,'dashboard_trips']


def calendar(con):
    lo,hi = con.execute('''SELECT min(start_date_key)//10000,max(start_date_key)//10000 FROM trips''').fetchone()
    start,end = date(lo,1,1),date(hi+1,1,1)
    usa = holidays.country_holidays('US', years=range(lo,hi+1), observed=True)
    con.execute('''CREATE TABLE dim_date(date_key INT PRIMARY KEY,date DATE,year INT,quarter INT,month INT,
        month_name VARCHAR,week INT,day_of_week INT,day_name VARCHAR,is_weekend INT,is_holiday INT)''')
    entries=[]
    for i in range((end-start).days):
        day=start+timedelta(days=i)
        entries.append((int(day.strftime('%Y%m%d')),day,day.year,(day.month-1)//3+1,day.month,day.strftime('%B'),
                        day.isocalendar().week,day.isoweekday(),day.strftime('%A'),int(day.weekday()>4),int(day in usa)))
    con.executemany('INSERT INTO dim_date VALUES (?,?,?,?,?,?,?,?,?,?,?)',entries)


def export_data(con, folder, total, valid):
    # Keep the analytical extracts reproducible even when DuckDB scans parts concurrently.
    con.execute("SET preserve_insertion_order=true")
    files={}
    for table in TABLES:
        path=folder/(table+'.csv')
        order=' ORDER BY '+ORDERING.get(table,'ALL')
        count = con.execute(f"COPY (SELECT * FROM {table}{order}) TO ? (FORMAT CSV,HEADER)",[str(path)]).fetchone()[0]
        files[path.name] = check_csv(con,path,count)
    require(files['dashboard_trips.csv']['rows']==valid,'Lost rows in the BI projection')
    audit=folder/'trip_audit.parquet'
    con.execute("COPY (SELECT * FROM trips ORDER BY source_part,source_row) TO ? (FORMAT PARQUET,COMPRESSION ZSTD)",[str(audit)])
    audit_rows=con.execute('SELECT count(*) FROM read_parquet(?)',[str(audit)]).fetchone()[0]
    require(audit_rows==total,'Audit row loss')
    files[audit.name]=dict(rows=total,bytes=audit.stat().st_size)
    divisor = 1 if total<=2_000_000 else max(2, (valid+1_799_999)//1_800_000)
    path=folder/'fact_trips.csv'
    while True:
        cond = 'TRUE' if divisor==1 else f'NOT is_valid OR md5_number_lower(ride_id) % {divisor}=0'
        count=con.execute(f'''COPY (SELECT * EXCLUDE(source_part,source_row) FROM trips WHERE {cond} ORDER BY source_part,source_row)
            TO ? (FORMAT CSV,HEADER)''',[str(path)]).fetchone()[0]
        if path.stat().st_size<=300_000_000:
            break
        if divisor>=128:
            raise ValueError('Detailed CSV exceeds 300 MB with mandatory flagged rows')
        divisor*=2
    files[path.name]=check_csv(con,path,count)
    return files,divisor


def build(root=ROOT, metadata=None, with_hyper=True):
    metadata=metadata or json.loads(MANIFEST.read_text())
    real=metadata['real']
    folder = root/'data/processed'
    work=root/'data/work'
    for p in (folder,work,root/'docs'):
        p.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp, duckdb.connect(str(Path(tmp)/'stage.duckdb')) as con:
        con.execute("SET threads=4; SET preserve_insertion_order=false; SET enable_progress_bar=false")
        con.execute("SET memory_limit=?", [os.environ.get('DUCKDB_MEMORY_LIMIT','3GB')])
        print('Inspecting archive parts',flush=True)
        total=ingest(con,metadata,tmp,root=root,raw=root/'data/raw')
        print('Auditing',total,'raw records',flush=True)
        issues=clean(con)
        print('Building dimensions and trip facts',flush=True)
        con.execute(Path(__file__).with_name('star.sql').read_text())
        calendar(con)
        aliases = con.execute("COPY (SELECT * FROM station_aliases ORDER BY source_id) TO ? (FORMAT CSV,HEADER)",
                              [str(root/'docs/STATION_ALIASES.csv')]).fetchone()[0]
        print('Confirmed station ID aliases:',aliases,flush=True)
        n,valid=validate(con,total,issues)
        print(f'Validated {valid:,} rides. Writing analysis and exports.',flush=True)
        write_insights(con,root,real)
        from .preview import write_preview
        write_preview(con,root,real)
        files,divisor=export_data(con,folder,n,valid)
        hyper=build_hyper(con,folder,TABLES,files) if with_hyper else 'Disabled for test.'
        write_report(root,real,n,valid,issues,files,divisor,hyper)


if __name__=='__main__':
    build()
