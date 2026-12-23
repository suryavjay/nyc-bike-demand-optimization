"""Profile each part before normalization. Never extract an archive by its paths."""
from contextlib import contextmanager
from pathlib import Path
import json
import re
import shutil
import tempfile
from zipfile import ZipFile
from .download import RAW, ROOT

HEADERS = ('ride_id rideable_type started_at ended_at start_station_name start_station_id '
           'end_station_name end_station_id start_lat start_lng end_lat end_lng member_casual').split()
ALIASES = {
    'started_at':['starttime','startdate','startdatetime'],
    'ended_at':['stoptime','endtime','stopdate','enddate','enddatetime'],
    'member_casual':['usertype','membertype'],
    'start_lat':['startstationlatitude'], 'start_lng':['startstationlongitude'],
    'end_lat':['endstationlatitude'], 'end_lng':['endstationlongitude'],
}


def parts(archive, temp, prefix=''):
    with ZipFile(archive) as z:
        for entry in sorted(z.infolist(), key=lambda e:e.filename):
            name = entry.filename
            if entry.is_dir() or any(x.startswith(('.', '__MACOSX')) for x in Path(name).parts):
                continue
            suffix = Path(name).suffix.lower()
            if suffix not in ('.csv','.zip'):
                continue
            with tempfile.NamedTemporaryFile(dir=temp, suffix=suffix, delete=False) as f:
                with z.open(entry) as stream:
                    shutil.copyfileobj(stream, f, 2**20)
            path = Path(f.name)
            try:
                if suffix == '.zip':
                    yield from parts(path, temp, prefix+name+' / ')
                else:
                    yield prefix+name, path
            finally:
                path.unlink(missing_ok=True)


def quote_id(name):
    return '"'+name.replace('"','""')+'"'


def projections(names, part):
    source = {re.sub('[^a-z0-9]', '', n.lower()):quote_id(n) for n in names}
    def field(name):
        for alias in [name.replace('_','')] + ALIASES.get(name, []):
            if alias in source:
                return f"nullif(trim({source[alias]}),'')"
        return None
    values = {name:field(name) for name in HEADERS}
    if values['started_at'] is None:
        raise ValueError(f'No start timestamp: {names}')
    for key in ['started_at','ended_at']:
        if values[key]:
            v = values[key]
            values[key] = (f"coalesce(try_cast({v} as timestamp),"
                           f"try_strptime({v},['%m/%d/%Y %H:%M:%S','%m/%d/%Y %H:%M',"
                           "'%m/%d/%Y %I:%M:%S %p','%m/%d/%Y %H:%M:%S.%f']))")
    if not values['ended_at'] and 'tripduration' in source:
        values['ended_at'] = values['started_at'] + ' + try_cast('+source['tripduration']+' as double)*interval 1 second'
    if not values['ride_id'] and 'tripduration' in source:
        values['ride_id'] = f"concat('legacy-', {part}, '-', ord)"
    if not values['rideable_type'] and 'tripduration' in source:
        values['rideable_type'] = "'classic_bike'"
    if any(not v for v in values.values()):
        raise ValueError(f"Unmapped CSV fields: {[k for k,v in values.items() if not v]}, got {names}")
    for k in ['start_lat','start_lng','end_lat','end_lng']:
        v = f'try_cast({values[k]} as double)'
        values[k] = f'if(isfinite({v}), {v}, NULL)'
    return values


def ingest(con, metadata, tmp, root=ROOT, raw=RAW):
    profiles = []
    con.execute('DROP TABLE IF EXISTS rides')
    # Use WITH ORDINALITY for reproducible source rows even on multithreaded scans.
    for file in metadata['files']:
        count = 0
        for internal, path in parts(raw/file['name'], tmp):
            part = len(profiles) + 1
            count += 1
            names, types = zip(*[(row[0],row[1]) for row in con.execute(
                "DESCRIBE SELECT * FROM read_csv(?,header=true,sample_size=50000)",[str(path)]).fetchall()])
            expressions = projections(names, part)
            file_sql = "'"+str(path).replace("'","''")+"'"
            select = ', '.join(f'{expr} AS {key}' for key,expr in expressions.items())
            cols = ', '.join([quote_id(n) for n in names] + ['ord'])
            period = int(file['month'])
            statement = (f"SELECT '{period}' AS archive_month, {part}::INTEGER as source_part, ord::BIGINT as source_row, {select} "
                         f"FROM read_csv({file_sql}, header=true, all_varchar=true) WITH ORDINALITY t({cols})")
            con.execute('CREATE OR REPLACE TEMP TABLE incoming AS '+statement)
            n, lo, hi, missing = con.execute('''SELECT count(*), min(started_at), max(started_at),
                count(*) filter (where started_at is null) FROM incoming''').fetchone()
            profile = dict(source_part=part, archive=file['name'], member=internal,
                           columns=dict(zip(names, types)), rows=n, first_start=str(lo), last_start=str(hi),
                           unparsed_starts=missing)
            print(json.dumps(profile, ensure_ascii=False), flush=True)
            profiles.append(profile)
            con.execute(('CREATE TABLE rides AS ' if part == 1 else 'INSERT INTO rides ')+'SELECT * FROM incoming')
            con.execute('DROP TABLE incoming')
        if not count:
            raise ValueError('Archive has no CSV parts: '+file['name'])
    (root/'docs/INPUT_PROFILE.json').write_text(json.dumps({'real':metadata['real'], 'parts':profiles},indent=2)+'\n')
    return sum(p['rows'] for p in profiles)
