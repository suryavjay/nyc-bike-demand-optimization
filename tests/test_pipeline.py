import csv
from datetime import date, timedelta
import io
import json
from pathlib import Path
from zipfile import ZipFile
import duckdb
import pytest

from src import download
from src.ingest import ingest, parts, HEADERS
from src.clean import clean, RULES
from src.build_star import calendar
from src.validate import validate
from src.download import ROOT
from src.synthetic import simulate


def test_month_selection():
    inventory={'JC-202607-citibike-tripdata.zip':1,'2025-citibike-tripdata.zip':99,
               '2025-07-citibike-tripdata.zip':1,'202601-citibike-tripdata.zip':1,
               '202607-citibike-tripdata.zip':8,'202701-citibike-tripdata.zip':14,
               '202612-citibike-tripdata.zip':0,'index.html':3}
    assert [p[0] for p in download.choose(inventory,date(2026,12,2))]==['202601','202607']
    assert [p[0] for p in download.choose(inventory,date(2026,7,31))]==['202507','202601']
    missing={f'2025{month:02d}-citibike-tripdata.zip':10 for month in [3,4,5]}
    assert [p[0] for p in download.choose(missing,date(2025,6,1))]==['202504','202505']


def test_inventory_pagination(monkeypatch):
    xml='<ListBucketResult xmlns="ns"><IsTruncated>{}</IsTruncated><Contents><Key>{}</Key><Size>42</Size></Contents></ListBucketResult>'
    calls=[]
    def page(url,timeout):
        calls.append(url)
        return io.BytesIO(xml.format('true' if len(calls)==1 else 'false',str(len(calls))).encode())
    monkeypatch.setattr(download,'urlopen',page)
    assert download.listing()=={'1':42,'2':42}
    assert calls[-1].endswith('?marker=1')


def test_retry_and_skip(monkeypatch,tmp_path):
    monkeypatch.setattr(download,'RAW',tmp_path)
    monkeypatch.setattr(download.time,'sleep',lambda _:None)
    calls=[]
    data=io.BytesIO()
    with ZipFile(data,'w') as z:
        z.writestr('trips.csv','a,b\n1,2\n')
    def transfer(url,timeout):
        calls.append(1)
        if len(calls)<3:
            raise OSError('simulated outage')
        return io.BytesIO(data.getvalue())
    monkeypatch.setattr(download,'urlopen',transfer)
    entry=('202601','archive.zip',len(data.getvalue()))
    first=download.fetch(entry)
    assert download.fetch(entry,first)==first
    assert len(calls)==3
    assert first['sha256']==download.digest(tmp_path/'archive.zip')


def test_nested_legacy_mapping(tmp_path):
    (tmp_path/'docs').mkdir()
    legacy=('tripduration,starttime,stoptime,start station id,start station name,start station latitude,'
            'start station longitude,end station id,end station name,end station latitude,end station longitude,usertype\n'
            '180,01/02/2018 14:04:00,01/02/2018 14:07:00,004.01,West,40.75,-74,9,East,40.76,-74,Subscriber\n')
    nested=io.BytesIO()
    with ZipFile(nested,'w') as z:
        z.writestr('folder/a.csv',legacy)
        z.writestr('__MACOSX/._a.csv','ignore')
    with ZipFile(tmp_path/'input.zip','w') as z:
        z.writestr('outer.zip',nested.getvalue())
        z.writestr('b.csv',legacy.replace('Subscriber','Customer'))
    with duckdb.connect() as con:
        meta={'real':False,'files':[{'name':'input.zip','month':'201801'}]}
        assert ingest(con,meta,tmp_path,tmp_path,tmp_path)==2
        assert all(i==0 for i in clean(con).values())
        assert con.execute("select distinct start_station_id from audited").fetchall()==[('004.01',)]
        assert con.execute('select sum(seconds),sum(rider_type_key),count(distinct ride_id) from audited').fetchone()==(360,3,2)


def test_issue_codes_and_boundaries(tmp_path):
    (tmp_path/'docs').mkdir()
    base=dict(zip(HEADERS,['id','classic_bike','2024-07-01 00:00:00','2024-07-01 00:01:00','West','001','East',
                           '002','40.75','-74','40.76','-74','member']))
    examples=[{},dict(ride_id='0'),dict(ride_id=''),dict(started_at='2024-06-30 23:59:59'),
              dict(ended_at='invalid'),dict(ended_at='2024-06-30 23:59:59'),dict(ended_at='2024-07-01 00:00:59.999'),
              dict(ended_at='2024-07-02 00:00:00.001'),dict(start_station_id=''),dict(end_station_name=''),
              dict(end_lat=''),dict(start_lat='42'),dict(start_station_name='hq'),dict(rideable_type='skateboard'),
              dict(member_casual='unknown'),dict(ended_at='2024-07-02 00:00:00'),dict(start_station_name='Test Dock',end_lng='')]
    buf=io.StringIO()
    writer=csv.DictWriter(buf,fieldnames=HEADERS)
    writer.writeheader()
    for i,fields in enumerate(examples):
        writer.writerow({**base,'ride_id':str(i),**fields})
    with ZipFile(tmp_path/'input.zip','w') as z:
        z.writestr('rides.csv',buf.getvalue())
    with duckdb.connect() as con:
        meta={'real':False,'files':[{'name':'input.zip','month':'202407'}]}
        total=ingest(con,meta,tmp_path,tmp_path,tmp_path)
        issues=clean(con)
        assert all(issues[k]>0 for k in RULES)
        assert issues['test_maintenance']==2 and issues['missing_coordinates']==2
        con.execute((ROOT/'src/star.sql').read_text())
        calendar(con)
        assert validate(con,total,issues)==(len(examples),2)
        assert con.execute('select round(min(distance_km),2) from trips where is_valid').fetchone()==(1.11,)
        assert con.execute("select is_holiday from dim_date where date_key=20240704").fetchone()==(1,)
        assert con.execute("select count(*) from dim_date").fetchone()==(366,)
        con.execute('UPDATE trips SET end_station_key=999999')
        with pytest.raises(ValueError,match='orphaned'):
            validate(con,total,issues)


def test_synthetic_is_deterministic_and_labelled(tmp_path):
    first=simulate(tmp_path,(400,700))
    def contents(files):
        blobs=[]
        for f in files:
            assert 'SYNTHETIC' in f['name']
            with ZipFile(tmp_path/f['name']) as z:
                blobs.append(z.read(z.namelist()[0]))
        return blobs
    assert contents(first)==contents(simulate(tmp_path,(400,700)))


def test_station_normalization_requires_corroboration(tmp_path):
    (tmp_path/'docs').mkdir()
    buf=io.StringIO()
    w=csv.writer(buf)
    w.writerow(HEADERS)
    for i,(short,label,lat) in enumerate([('101.1','Pier',40.76),('102.1','South',40.76),('103.1','Pier',40.72)]):
        w.writerow([i,'classic_bike','2026-01-05 12:00:00','2026-01-05 12:05:00','Pier',short+'0',
                    label,short,40.76,-74,lat,-74,'casual'])
    with ZipFile(tmp_path/'alias.zip','w') as z:
        z.writestr('dock.csv',buf.getvalue())
    with duckdb.connect() as con:
        meta={'real':False,'files':[{'name':'alias.zip','month':'202601'}]}
        ingest(con,meta,tmp_path,tmp_path,tmp_path)
        clean(con)
        con.execute((ROOT/'src/star.sql').read_text())
        assert con.execute('select source_id,station_id from station_aliases').fetchall()==[('101.1','101.10')]
        assert con.execute('select sum(is_round_trip) from trips').fetchone()==(1,)
