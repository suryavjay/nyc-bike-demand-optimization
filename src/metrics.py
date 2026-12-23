"""Publish the installed formulas alongside their shared business definitions."""
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from .download import ROOT

DEFINITIONS = {
    'Total Trips':'Count valid rides in the current selection. Each valid source ride contributes one row.',
    'Average Trip Duration (min)':'Mean elapsed minutes, equally weighted by ride.',
    'Median Trip Duration (min)':'Middle elapsed time. For an even count take the mean of the two middle observations.',
    'Average Distance (km)':'Mean great-circle distance between recorded endpoints, in kilometres.',
    'Member Share %':'Member rides divided by all selected rides.',
    'Casual Share %':'Casual rides divided by all selected rides.',
    'E-bike Share %':'Electric rides divided by all selected rides.',
    'Trips per Day':'Selected trips divided by distinct local start dates with valid trips in the selection.',
    'Peak Hour':'Local clock hour with most starts. Choose the earliest on ties.',
    'Departures':'Count starts at the station in the selected period.',
    'Arrivals':'Count ends at the station, attributed to the start date of the ride.',
    'Station Net Flow':'Departures less arrivals. A positive number means the station lost bikes to riders.',
    'Round-Trip %':'Fraction of rides that ended at their origin station ID.',
    'Period-over-Period Trip Growth %':'Percent change in counts between consecutive observed months. The first month is blank.',
    'Top N Stations':'Rank origins by departures, then by ascending station key. Show ranks 1 through N.',
    'Top N Routes':'Rank directed station pairs by trip count, then ascending origin and destination keys. Include loops.'
}


def formulas(root):
    directory=root/'powerbi/BikeShare.SemanticModel/definition/tables'
    dax=dict(re.findall(r"^\tmeasure '([^']+)' = (.+)$",(directory/'_Measures.tmdl').read_text(),re.M))
    workbook=ET.parse(root/'tableau/BikeShare.twb')
    tableau={}
    for col in workbook.findall('./datasources/datasource/column'):
        calc=col.find('calculation')
        if calc is not None and calc.get('formula'):
            tableau[col.get('caption') or col.get('name').strip('[]')]=calc.get('formula')
    for label, model in [('DAX',dax),('Tableau',tableau)]:
        missing=set(DEFINITIONS)-set(model)
        if missing:
            raise ValueError(f'Missing {label} metric(s): {missing}')
    return dax,tableau


def render(root=ROOT):
    dax,tableau=formulas(root)
    lines=['# Shared measures', '',
        'Both tools count the same rows in `dashboard_trips.csv`. It holds every valid ride. '
        'Power BI imports it as `fact_trips`. The larger detailed schema and sampled IDs are for auditing only.',
        '',
        'Station views use `agg_station_daily.csv` for whole-day totals. Use the same dates with no bike or rider filter '
        'when comparing those views. In Power BI the active station role is origin. Arrival calculations on the fact '
        'activate the destination relationship with `USERELATIONSHIP`. In Tableau the traffic measures come from the '
        'daily station source, and the trip source has a separate destination role.',
        '',
        '## Matching filter context','',
        '- Group by full observed start month in chronological order for growth. Keep both months visible in Tableau and '
        'compute across Month. Power BI retrieves the previous observed month even if the date slicer hides it. '
        'These are two observed periods, which can be several calendar months apart.',
        '- For the Tableau peak, address the table calculation by start hour across all 24 hours and partition by '
        'any other group in the view. Both tools return 0–23.',
        '- The Top N control defaults to 10 and accepts 1 through 50. The Tableau rank fields return 1 for members '
        'of the selection. Read the corresponding count for the magnitudes. The Power BI measures return counts '
        'for the selected ranks. Routes include both station roles, so A → B and B → A count separately.',
        '- Time uses New York wall time. Duration is rounded to four decimal places in minutes and distance to three '
        'in kilometres per ride before aggregating. Percentages divide by trips left after filters.','',
        '## Installed formulas','',
        'The build reads these expressions directly from [TMDL](../powerbi/BikeShare.SemanticModel/definition/tables/_Measures.tmdl) '
        'and [the workbook](../tableau/BikeShare.twb).','']
    def fmt(value):
        return '`'+value.replace('|','\\|')+'`' if value else '—'
    for name, meaning in DEFINITIONS.items():
        lines += ['### '+name,'',meaning,'','| Power BI · DAX | Tableau · calculated field |','|---|---|',
                  f'| {fmt(dax[name])} | {fmt(tableau[name])} |','']
    lines += ['## Supporting expressions','','| Helper | DAX | Tableau |','|---|---|---|']
    for name in sorted((set(dax)|set(tableau))-set(DEFINITIONS)):
        lines.append(f'| {name} | {fmt(dax.get(name))} | {fmt(tableau.get(name))} |')
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    (ROOT/'docs/METRICS.md').write_text(render())
    print(f'{len(DEFINITIONS)} shared metrics extracted from both models')
