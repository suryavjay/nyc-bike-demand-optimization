"""Open an isolated project with DataFolder resolved for this checkout."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile


SOURCE = Path(__file__).resolve().parent
PARAMETER = Path('BikeShare.SemanticModel/definition/expressions.tmdl')
PROJECT = Path('BikeShare.pbip')
FOLDERS = ('BikeShare.Report', 'BikeShare.SemanticModel')


def prepare(root, data, working):
    """Create one copy per source revision, leaving previous user edits alone."""
    data = data.resolve()
    for name in ('dim_date', 'dim_time', 'dim_station', 'dim_bike_type',
                 'dim_rider_type', 'agg_station_daily', 'dashboard_trips'):
        if not (data / f'{name}.csv').is_file():
            raise FileNotFoundError(f'Missing {name}.csv in {data}. Build the data with make all.')
    digest = sha256(str(data).encode())
    files = [PROJECT]
    for folder in FOLDERS:
        files.extend(sorted(p.relative_to(root) for p in (root / folder).rglob('*')
                            if p.is_file() and '.pbi' not in p.parts))
    for relpath in files:
        digest.update(relpath.as_posix().encode())
        digest.update((root / relpath).read_bytes())
    working.mkdir(parents=True, exist_ok=True)
    dest = working / digest.hexdigest()[:12]
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=working) as tmp:
            stage = Path(tmp) / 'staged'
            for relpath in files:
                new = stage / relpath
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / relpath, new)
            template = (stage / PARAMETER).read_text(encoding='utf-8')
            old = '"../data/processed"'
            if template.count(old) != 1:
                raise ValueError('Expected the original relative DataFolder in expressions.tmdl.')
            # Keep M escape introducers, quotes and path separators literal.
            escaped = data.as_posix().replace('#(', '#(#)(').replace('"', '""')
            (stage / PARAMETER).write_text(template.replace(old, f'"{escaped}"'), encoding='utf-8')
            stage.rename(dest)
    return dest / PROJECT


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare-only', action='store_true', help='Prepare the local copy without opening Desktop.')
    args = parser.parse_args()
    pbip = prepare(SOURCE, SOURCE.parent / 'data' / 'processed', SOURCE / '.local')
    print(pbip)
    if os.name == 'nt' and not args.prepare_only:
        os.startfile(str(pbip))
