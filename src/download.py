"""Discover NYC monthly archives from the official S3 inventory and capture provenance."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256, file_digest
import json
from http.client import IncompleteRead
from pathlib import Path
import re
import time
from urllib.parse import quote, urlencode
from urllib.request import urlopen, Request
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data/raw'
URL = 'https://s3.amazonaws.com/tripdata/'
ALT = 'https://tripdata.s3.amazonaws.com/'
MANIFEST = RAW / 'manifest.json'


class Unavailable(Exception):
    pass


def retry(action):
    for attempt in range(3):
        try:
            return action()
        except (OSError, ValueError, BadZipFile, ET.ParseError, EOFError, IncompleteRead) as exc:
            print(f"Attempt {attempt+1}/3: {exc}", flush=True)
            if attempt == 2:
                raise Unavailable(str(exc)) from exc
            time.sleep(2 ** attempt)


def listing(base=URL):
    entries, marker = {}, ''
    while True:
        def get_page():
            url = base + ('?' + urlencode({'marker': marker}) if marker else '')
            with urlopen(url, timeout=40) as r:
                return ET.fromstring(r.read())
        root = retry(get_page)
        contents = root.findall('{*}Contents')
        for obj in contents:
            key = obj.findtext('{*}Key')
            entries[key] = int(obj.findtext('{*}Size'))
        if root.findtext('{*}IsTruncated') != 'true':
            return entries
        marker = root.findtext('{*}NextMarker') or contents[-1].findtext('{*}Key')


def choose(entries, today=None):
    """Return a list of (month, key, size), including part archives if needed."""
    cutoff = (today or date.today()).strftime('%Y%m')
    by_month = {}
    for key, size in entries.items():
        name = Path(key).name.lower()
        if not name.endswith('.zip') or 'citibike' not in name or size <= 0:
            continue
        if re.search(r'(^|[/_ -])jc[-_ ]', key, re.I) or 'jersey' in key.lower():
            continue
        match = re.search(r'(?<!\d)(20\d{2})[-_]?(0[1-9]|1[012])(?!\d)', name)
        if match:
            month = ''.join(match.groups())
            if month < cutoff:
                by_month.setdefault(month, []).append((month, key, size))
    available = sorted(by_month)
    target = [max((m for m in available if m.endswith(s)), default=None) for s in ('01','07')]
    if None in target:
        target = available[-2:]
    if len(target) != 2:
        raise Unavailable("Fewer than two complete monthly archives in the S3 listing")
    return [file for m in sorted(target) for file in sorted(by_month[m])]


def digest(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def ranges(url, path, size):
    """Stream disjoint byte ranges to disk. Check all boundaries before accepting a ZIP."""
    chunk = 32 * 1024 * 1024
    def write(first):
        last = min(first+chunk,size)-1
        req = Request(url, headers={'Range':f'bytes={first}-{last}'})
        with urlopen(req,timeout=80) as r:
            if r.status!=206 or r.headers.get('Content-Range')!=f'bytes {first}-{last}/{size}':
                raise ValueError('S3 byte ranges unavailable')
            with path.open('r+b') as out:
                out.seek(first)
                for block in iter(lambda:r.read(2**20), b''):
                    out.write(block)
                if out.tell()!=last+1:
                    raise ValueError('Short S3 byte range')
    with path.open('wb') as out:
        out.truncate(size)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(write,range(0,size,chunk)))
    with ZipFile(path) as z:
        if z.testzip():
            raise BadZipFile('S3 ZIP failed CRC check')
    return digest(path)


def fetch(item, previous=None):
    month, key, size = item
    path = RAW / Path(key).name
    tmp = path.with_suffix('.partial')
    cached = path.is_file() and path.stat().st_size == size
    if cached:
        check = digest(path)
        if previous and previous['sha256'] != check:
            cached = False
        else:
            try:
                with ZipFile(path) as z:
                    if not previous and z.testzip():
                        cached = False
            except BadZipFile:
                cached = False
    if not cached:
        try_ranges = size>128*2**20 and not tmp.exists()
        def transfer():
            nonlocal try_ranges
            if try_ranges:
                try_ranges = False
                check = ranges(URL+quote(key),tmp,size)
                tmp.replace(path)
                return check
            # Keep a partial stream until the complete size and ZIP CRCs verify.
            h = sha256()
            n = tmp.stat().st_size if tmp.exists() else 0
            if n >= size:
                tmp.unlink()
                n = 0
            req = Request(URL + quote(key), headers={'Range':f'bytes={n}-'} if n else {})
            with urlopen(req, timeout=80) as r:
                if n and r.status != 206:
                    n = 0
                if n:
                    with tmp.open('rb') as f:
                        for b in iter(lambda:f.read(2**20), b''):
                            h.update(b)
                with tmp.open('ab' if n else 'wb') as f:
                    for b in iter(lambda:r.read(2**20), b''):
                        f.write(b)
                        h.update(b)
            if tmp.stat().st_size != size:
                raise ValueError(f"{key}: size mismatch")
            with ZipFile(tmp) as z:
                if z.testzip():
                    raise BadZipFile(f"{key}: CRC failure")
            tmp.replace(path)
            return h.hexdigest()
        print('Downloading', key, size, flush=True)
        check = retry(transfer)
    print('Cached' if cached else 'Downloaded', key, size, 'bytes, SHA256', check, flush=True)
    return dict(month=month, name=path.name, size=size, sha256=check, url=URL + quote(key))


def acquire():
    RAW.mkdir(parents=True, exist_ok=True)
    old = json.loads(MANIFEST.read_text()) if MANIFEST.is_file() else {}
    prior = {r['name']:r for r in old.get('files', [])}
    try:
        try:
            inventory = listing()
        except Unavailable:
            inventory = listing(ALT)
        picks = choose(inventory)
        print('Selected from S3 inventory:', picks, flush=True)
        with ThreadPoolExecutor(2) as pool:
            files = list(pool.map(lambda item: fetch(item, prior.get(Path(item[1]).name)), picks))
        source = {'real':True,'files':files}
    except Unavailable as e:
        if old.get('real') and all((RAW/f['name']).is_file() and digest(RAW/f['name']) == f['sha256']
                                   for f in old['files']):
            print('Network unavailable. Reusing verified real files.', flush=True)
            source = old
        else:
            print('SYNTHETIC FALLBACK after failed acquisition:', e, flush=True)
            from .synthetic import simulate
            source = {'real':False, 'files':simulate(RAW)}
    MANIFEST.write_text(json.dumps(source, indent=2)+'\n')
    flag = 'REAL | NYC bike share' if source['real'] else 'SYNTHETIC FALLBACK | no real rides'
    (ROOT/'DATA_SOURCE.txt').write_text(flag+'\n'+'\n'.join(
        f"{f['month']}  {f['name']}  {f['size']} bytes  SHA256 {f['sha256']}  {f.get('url','seed=531')}"
        for f in source['files'])+'\n')
    for path in [ROOT/'README.md', ROOT/'docs/KNOWN_LIMITATIONS.md', ROOT/'docs/INSIGHTS.md']:
        if not path.exists():
            continue
        body = re.sub(r'\A> \*\*SYNTHETIC FALLBACK[^\n]*\n\n', '', path.read_text())
        if not source['real']:
            if path.name == 'INSIGHTS.md':
                body = 'Build the star schema to calculate the simulated results.\n'
            body = '> **SYNTHETIC FALLBACK — 500,000 simulated rides. These are not bike-share observations.**\n\n'+body
        path.write_text(body)
    return source


if __name__ == '__main__':
    acquire()
