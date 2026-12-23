"""Optional Microsoft TOM validation. See the Power BI README for dependencies."""
import argparse
from pathlib import Path
import sys

from pythonnet import load


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assemblies', type=Path, help='Extracted Microsoft.AnalysisServices lib/net8.0 directory')
    args = parser.parse_args()
    sys.path.insert(0, str(args.assemblies.resolve()))
    load('coreclr')
    import clr
    for name in ('Core', 'Tabular', 'Tabular.Json'):
        clr.AddReference('Microsoft.AnalysisServices.' + name)
    from Microsoft.AnalysisServices.Tabular import TmdlSerializer
    root = Path(__file__).resolve().parents[1] / 'BikeShare.SemanticModel' / 'definition'
    db = TmdlSerializer.DeserializeDatabaseFromFolder(str(root))
    model = db.Model
    result = model.Validate()
    if result.ContainsErrors:
        raise ValueError('\n'.join(str(error.Message) for error in result.Errors))
    if model.Tables['dim_date'].DataCategory != 'Time' or not model.Tables['dim_date'].Columns['date'].IsKey:
        raise ValueError('The date table is missing its calendar designation.')
    print(f'Microsoft TOM • model metadata valid for {len(list(root.rglob("*.tmdl")))} TMDL files, '
          f'{model.Tables.Count} tables, {sum(t.Measures.Count for t in model.Tables)} measures, '
          f'{model.Relationships.Count} relationships.')


if __name__ == '__main__':
    main()
