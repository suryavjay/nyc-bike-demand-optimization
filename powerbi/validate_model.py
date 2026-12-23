"""Offline preflight of the checked-in project. Run with the repository's Python."""
import csv
import json
from pathlib import Path
import re
from itertools import combinations
from uuid import UUID

from jsonschema import Draft7Validator
from referencing import Registry, Resource

HERE = Path(__file__).resolve().parent
MODEL = HERE / 'BikeShare.SemanticModel' / 'definition'
REPORT = HERE / 'BikeShare.Report' / 'definition'
DATA = HERE.parent / 'data' / 'processed'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, f'Duplicate JSON key {key}')
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_text('utf-8-sig'), object_pairs_hook=unique)


def check_json():
    # Exact URL keys preserve the schema-embedded.json alias used by relative $refs.
    schemas = read(HERE / 'checks' / 'fabric-schemas.json')
    registry = Registry().with_resources((key, Resource.from_contents(value))
                                        for key, value in schemas.items())
    for schema in schemas.values():
        Draft7Validator.check_schema(schema)
    counts = {'schema': 0, 'theme': 0}
    files = [HERE / 'BikeShare.pbip']
    for folder in [REPORT.parent, MODEL.parent]:
        files.extend(p for p in folder.rglob('*') if '.pbi' not in p.parts and
                     (p.suffix in {'.json', '.pbir', '.pbism'} or p.name == '.platform'))
    for path in files:
        doc = read(path)
        if 'StaticResources' in path.parts:
            check(doc['name'] in (path.stem, path.name) and len(doc['dataColors']) >= 4, path)
            counts['theme'] += 1
        else:
            validator = Draft7Validator(schemas[doc['$schema']], registry=registry)
            for error in validator.iter_errors(doc):
                raise ValueError(f'{path}:{error.json_path} {error.message}')
            counts['schema'] += 1
    project = read(HERE / 'BikeShare.pbip')
    check(HERE / project['artifacts'][0]['report']['path'] == REPORT.parent, 'Report path')
    ref = read(REPORT.parent / 'definition.pbir')['datasetReference']['byPath']['path']
    check((REPORT.parent / ref).resolve() == MODEL.parent, 'Model path')
    for package in read(REPORT / 'report.json')['resourcePackages']:
        for item in package['items']:
            check((REPORT.parent / 'StaticResources' / package['name'] / item['path']).is_file(),
                  f"Missing {item['name']}")
    print(f"Power BI • {counts['schema']} project JSON files valid against Microsoft schemas, "
          f"{counts['theme']} themes parsed. {len(schemas)} offline schemas checked.")


def balanced(expr):
    # DAX and M escape string delimiters by doubling them.
    stripped = re.sub(r'"(?:[^"]|"")*"|\'(?:[^\']|\'\')*\'', '', expr)
    stack = []
    pairs = {')': '(', ']': '[', '}': '{'}
    for c in stripped:
        if c in '"\'':
            return False
        if c in pairs.values():
            stack.append(c)
        if c in pairs and (not stack or stack.pop() != pairs[c]):
            return False
    return not stack


def check_tmdl():
    files = {p.relative_to(MODEL).as_posix(): p.read_text('utf-8-sig')
             for p in MODEL.rglob('*.tmdl')}
    check(re.fullmatch(r'database\s+compatibilityLevel: 16\d{2}\s*', files['database.tmdl']),
          'Unexpected database definition')
    tables = re.findall(r"^ref table '([^']+)'$", files['model.tmdl'], re.M)
    check(len(tables) == len(set(tables)) and len(tables) >= 10, 'Table declarations')
    expected = {'model.tmdl', 'database.tmdl', 'relationships.tmdl', 'expressions.tmdl'}
    check(set(files) == expected | {f'tables/{t}.tmdl' for t in tables}, 'TMDL inventory')
    check('expression DataFolder = ' in files['expressions.tmdl'] and
          'IsParameterQuery=true' in files['expressions.tmdl'], 'Missing DataFolder')
    tags = set()
    for path, text in files.items():
        check('\r' not in text and '\0' not in text and balanced(text), path)
        for tag in re.findall(r'lineageTag: (.*)', text):
            check(UUID(tag) not in tags, f'{path} has duplicate tag')
            tags.add(UUID(tag))
    columns = {}
    measures = {}
    imports = 0
    for t in tables:
        text = files[f'tables/{t}.tmdl']
        check(text.startswith(f"table '{t}'\n"), f'Table {t}')
        prefix, sep, source = text.partition(
            f"\tpartition '{t}' = m\n\t\tmode: import\n\t\tsource =\n")
        check(sep and source.strip(), f'Partition for {t}')
        names = re.findall(r'^\tcolumn (.+?)(?: = .*|)$', prefix, re.M)
        columns[t] = {name.strip("'") for name in names}
        check(len(columns[t]) == len(names) and names, f'Columns of {t}')
        for m, expr in re.findall(r"^\tmeasure '([^']+)' = (.+)$", prefix, re.M):
            check(t == '_Measures' and m not in measures and balanced(expr), m)
            measures[m] = expr
        if 'File.Contents' in source:
            imports += 1
            filename = ('dashboard_trips' if t == 'fact_trips' else t) + '.csv'
            check('DataFolder' in source and f'"/{filename}"' in source, f'Input file for {t}')
            cols = re.findall(r'^\t\tsourceColumn: (.+)$', prefix, re.M)
            m_cols = re.findall(r'\{"(\w+)", (?:Int64.Type|type \w+)\}', source)
            check(cols == m_cols and set(cols) <= columns[t], f'M types for {t}')
            if (DATA / filename).exists():
                with (DATA / filename).open(encoding='utf-8-sig', newline='') as f:
                    check(next(csv.reader(f)) == cols, f'Schema mismatch in {filename}')
        else:
            check(source.strip().startswith('#table('), f'Unexpected source in {t}')
    check(imports == 7, 'Expected seven CSV inputs')
    check('dataCategory: Time' in files['tables/dim_date.tmdl'] and
          'column date\n\t\tdataType: dateTime\n\t\tisKey' in files['tables/dim_date.tmdl'],
          'Date table must use a unique daily date')
    for name, expr in measures.items():
        for t, col in re.findall(r"(\w+|'[^']+')\[([^\]]+)\]", expr):
            check(col in columns[t.strip("'")], f'{name} references {t}[{col}]')
        for dep in re.findall(r"(?<![\w'])\[([^\]@][^\]]*)\]", expr):
            check(dep in measures, f'{name} references [{dep}]')
    check('USERELATIONSHIP(fact_trips[end_station_key]' in measures['Arrivals'],
          'Arrivals must activate the destination relationship')
    rels = files['relationships.tmdl'].strip().split('\n\n')
    check(len(rels) == 8, 'Expected eight relationships')
    for rel in rels:
        UUID(rel.splitlines()[0].split()[1])
        ends = re.findall(r'(?:from|to)Column: (\w+)\.(\w+)', rel)
        check(len(ends) == 2 and all(c in columns[t] for t, c in ends), rel)
        check(('isActive: false' in rel) == ('end_station_key' in rel), rel)
    print(f'Power BI • structural preflight passed for {len(files)} TMDL files, '
          f'{len(measures)} measures, {len(rels)} relationships, {imports} CSV bindings.')
    return columns, measures


def nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    if isinstance(value, list):
        for child in value:
            yield from nodes(child)


def check_visuals(columns, measures):
    root = REPORT / 'pages'
    index = read(root / 'pages.json')
    pages = index['pageOrder']
    check(index['activePageName'] == pages[0] and len(set(pages)) == 4, 'Page order')
    check(set(pages) == {p.parent.name for p in root.glob('*/page.json')}, 'Missing page')
    n = 0
    for page in pages:
        directory = root / page
        metadata = read(directory / 'page.json')
        check(metadata['name'] == page, page)
        visuals = []
        for path in (directory / 'visuals').glob('*/visual.json'):
            spec = read(path)
            check(spec['name'] == path.parent.name, path)
            sources = {f['Name']: f['Entity'] for o in nodes(spec) for f in o.get('From', [])}
            for node in nodes(spec):
                for kind in ('Column', 'Measure'):
                    if kind in node:
                        source = node[kind]['Expression']['SourceRef']
                        table = source.get('Entity') or sources[source['Source']]
                        field = node[kind]['Property']
                        check(field in columns[table] if kind == 'Column' else
                              table == '_Measures' and field in measures, f'{table}.{field}')
            r = spec['position']
            for axis, size in [('x', 'width'), ('y', 'height')]:
                check(r[axis] >= 0 and r[size] > 0 and r[axis] + r[size] <= metadata[size], path)
            visuals.append(spec)
        for a, b in combinations(visuals, 2):
            u, v = a['position'], b['position']
            check(any(u[axis]+u[size] <= v[axis] or v[axis]+v[size] <= u[axis]
                      for axis, size in [('x', 'width'), ('y', 'height')]),
                  f"Overlapping visuals in {metadata['displayName']}")
        n += len(visuals)
        types = {v['visual']['visualType'] for v in visuals}
        if page == pages[0]:
            check({'cardVisual', 'slicer', 'lineChart', 'donutChart'} <= types, page)
        if page == pages[1]:
            matrix = next(v['visual'] for v in visuals if v['visual']['visualType'] == 'pivotTable')
            check('FillRule' in str(matrix['objects']['values']), 'Matrix color scale')
        if page == pages[2]:
            geo = next(v['visual'] for v in visuals if v['visual']['visualType'] == 'azureMap')
            check({'Category','X','Y','Size'} <= geo['query']['queryState'].keys() and
                  'Station Net Flow' in str(geo['objects']), 'Map roles and color')
        if page == pages[3]:
            binding = metadata['pageBinding']
            check(binding['type'] == 'Drillthrough' and binding['parameters'][0]['boundFilter']
                  == metadata['filterConfig']['filters'][0]['name'], 'Drillthrough binding')
    print(f'Power BI • {n} visuals on {len(pages)} pages, field references, '
          'canvas bounds, overlap and drillthrough checks passed.')


if __name__ == '__main__':
    check_json()
    check_visuals(*check_tmdl())
