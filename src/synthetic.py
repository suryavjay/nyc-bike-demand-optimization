"""Offline demonstration only. Never combine a simulation and a real archive."""
from datetime import date, datetime, timedelta
from random import Random
import csv
import io
from zipfile import ZipFile, ZIP_DEFLATED
from .download import digest
from .ingest import HEADERS


def simulate(raw, sizes=(150000,350000)):
    rng = Random(531)
    year = date.today().year - 1
    places = {i:(f'Simulated dock {i:03d}',str(i), round(40.69+(i//12)*0.01,6),
                 round(-74.015+(i%12)*0.006,6)) for i in range(120)}
    files = []
    for month, size in zip([1,7],sizes):
        tag = f'{year}{month:02d}'
        path = raw/f'SYNTHETIC-{tag}.zip'
        with ZipFile(path,'w',ZIP_DEFLATED) as z:
            with z.open(f'SYNTHETIC-{tag}.csv','w') as f, io.TextIOWrapper(f, encoding='utf8', newline='') as tf:
                out = csv.writer(tf)
                out.writerow(HEADERS)
                for i in range(size):
                    day = datetime(year,month,1)+timedelta(days=rng.randrange(31))
                    member = rng.random() < (0.89 if month==1 else 0.72)
                    commute = member and day.weekday()<5
                    hour = rng.gauss(rng.choice([8,17]),1.25) if commute and rng.random()<0.64 else rng.gauss(14.5,4)
                    start = day+timedelta(seconds=int(hour*3600)%86400)
                    seconds = int(rng.lognormvariate(6.25 if member else 6.8,0.59))
                    a = rng.randrange(120)
                    b = a if rng.random()<0.04 else rng.randrange(120)
                    if commute and rng.random() < 0.36:
                        if start.hour<12:
                            b = rng.randrange(14)
                        else:
                            a = rng.randrange(14)
                    sn,si,slat,slng = places[a]
                    en,ei,elat,elng = places[b]
                    code = i%3500
                    if code==2: seconds=-1
                    if code==3: seconds=34
                    if code==4: seconds=92000
                    if code==5: sn=si=''
                    if code==6: en=ei=''
                    if code==7: slat=''
                    if code==8: elng=-79
                    if code==9: sn='TEST HQ'
                    ride=f'{tag}{i-int(code==1):010}'
                    bike='electric_bike' if rng.random()<(0.69 if member else 0.56) else 'classic_bike'
                    out.writerow([ride,bike,start,start+timedelta(seconds=seconds),sn,si,en,ei,slat,slng,elat,elng,
                                  'member' if member else 'casual'])
        files.append(dict(name=path.name,month=tag,size=path.stat().st_size,sha256=digest(path)))
    return files
