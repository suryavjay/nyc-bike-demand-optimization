"""Optional multi-table Tableau Hyper extract. The workbook uses the portable CSV sources."""
from pathlib import Path
from .validate import require


def build_hyper(con, folder, tables, exports):
    target = folder/'BikeShare.hyper'
    target.unlink(missing_ok=True)
    try:
        from tableauhyperapi import (HyperProcess, Telemetry, Connection, CreateMode, TableDefinition,
                                     TableName, SqlType, escape_string_literal)
    except (ImportError, OSError) as exc:
        return f'CSV only. The optional Hyper library could not load ({type(exc).__name__}).'
    kinds = {'VARCHAR':SqlType.text(),'INTEGER':SqlType.int(),'BIGINT':SqlType.big_int(),
             'DOUBLE':SqlType.double(),'DATE':SqlType.date(),'SMALLINT':SqlType.small_int()}
    try:
        server = HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={'log_config':''})
    except Exception as exc:
        print('Hyper server unavailable:',exc)
        return 'CSV only. Hyper could not start on this host.'
    with server, Connection(server.endpoint, str(target), CreateMode.CREATE_AND_REPLACE) as db:
        db.catalog.create_schema('Extract')
        for name in tables:
            sql_name = TableName('Extract',name)
            fields = con.execute(f'DESCRIBE {name}').fetchall()
            definition = TableDefinition(sql_name, [TableDefinition.Column(col[0],kinds[col[1]]) for col in fields])
            db.catalog.create_table(definition)
            source = escape_string_literal(str((folder/(name+'.csv')).resolve()))
            db.execute_command(f'COPY {sql_name} FROM {source} WITH (FORMAT CSV, HEADER)')
            actual = db.execute_scalar_query(f'SELECT COUNT(*) FROM {sql_name}')
            require(actual==exports[name+'.csv']['rows'], f'Hyper row count mismatch for {name}')
            print('Hyper checked',name,actual,flush=True)
    return f'BikeShare.hyper contains {len(tables)} tables. All row counts match their CSVs.'
