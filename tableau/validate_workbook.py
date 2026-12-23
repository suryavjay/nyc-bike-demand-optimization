"""Fail on malformed, stale or disconnected Tableau artifacts without opening Desktop.

This is a static validation pass. Tableau Desktop remains the authority for its
calculation grammar, rendering engine, authoring UI and interactive actions.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
import xml.etree.ElementTree as ET

try:
    from .generate import OUTPUT, render
except ImportError:
    from generate import OUTPUT, render

NAMESPACE = "{http://www.tableausoftware.com/xml/user}"
EXPECTED_FILES = {"dashboard_trips", "agg_station_daily", "dim_station", "dim_date",
                  "dim_time", "dim_rider_type", "dim_bike_type"}
METRICS = {
    "Total Trips", "Average Trip Duration (min)", "Median Trip Duration (min)",
    "Average Distance (km)", "Member Share %", "Casual Share %", "E-bike Share %",
    "Trips per Day", "Round-Trip %", "Peak Hour", "Period-over-Period Trip Growth %",
    "Departures", "Arrivals", "Station Net Flow", "Top N Stations", "Top N Routes",
}


def require(condition, error):
    if not condition:
        raise ValueError(error)


def indexed(parent, expr, key="name"):
    items = parent.findall(expr)
    out = {obj.get(key):obj for obj in items}
    require(None not in out and len(out) == len(items), f"Missing or duplicate {key} for {expr}")
    return out


def verify_source(source, root_dir, params):
    fields = indexed(source, "column")
    require(len(fields) == len(set(k.lower() for k in fields)), "Case collision in data source fields")
    connection = source.find("connection")
    links = indexed(connection, "./named-connections/named-connection")
    rels = indexed(connection, "relation/relation")
    records = {r.findtext("local-name"):r for r in connection.findall("./metadata-records/metadata-record[@class='column']")}
    mappings = {m.get("value"):m.get("key") for m in connection.findall("cols/map")}
    nodes = indexed(source, "object-graph/objects/object", key="id")
    owners = {}
    files = set()
    for name, rel in rels.items():
        con = links[rel.get("connection")].find("connection")
        directory = con.get("directory")
        require(con.get("class") == "textscan" and directory == "../data/processed", "Nonportable connection")
        require(Path(con.get("filename")).name == con.get("filename"), "Machine path in filename")
        require(con.get("filename") in rels, "Unresolved primary connection")
        file_key = re.fullmatch(r"\[(\w+)#csv\]", rel.get("table"))
        require(file_key is not None, f"Invalid CSV name for {name}")
        filename = file_key[1]
        files.add(filename)
        csv_path = root_dir / directory / (filename + ".csv")
        cols = rel.findall("columns/column")
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            require(next(reader) == [c.get("name") for c in cols], f"Header mismatch for {name}")
            require(len(next(reader)) == len(cols), f"Missing first record for {name}")
        for i,c in enumerate(cols):
            remote = c.get("name")
            key = mappings[f"[{name}].[{remote}]"]
            record = records[key]
            owner = record.findtext("object-id").strip("[]")
            require(owner in nodes, f"Unbound source column {key}")
            require(i == int(c.get("ordinal")) == int(record.findtext("ordinal")), f"Invalid ordinal for {key}")
            require(c.get("datatype") == record.findtext("local-type") == fields[key].get("datatype"),
                    f"Type mismatch for {key}")
            require(record.findtext("parent-name") == f"[{name}]" and record.findtext("remote-name") == remote,
                    f"Incorrect column mapping for {key}")
            owners[key] = owner
            prop = nodes[owner].find("./properties/relation")
            require(prop.attrib == rel.attrib and [n.attrib for n in prop.findall("columns/column")] == [n.attrib for n in cols],
                    f"Physical/logical relation mismatch for {name}")
    require(len(owners) == len(records) == len(mappings), "Unmapped columns")
    edges = source.findall("object-graph/relationships/relationship")
    require(len(nodes) == len(rels) == len(edges)+1, "Data model must be a tree")
    connected = set()
    for link in edges:
        require(link.find("expression").get("op") == "=", "Only equality links are expected")
        a,b = [expr.get("op") for expr in link.findall("expression/expression")]
        left, right = [link.find(side+"-end-point").get("object-id") for side in ("first","second")]
        require((owners[a], owners[b]) == (left, right) and left != right, f"Bad relationship {a}, {b}")
        require(fields[a].get("datatype") == fields[b].get("datatype") == "integer", "Keys must be integers")
        if connected:
            require(left in connected and right not in connected, "Cyclic or disconnected relationship")
        connected.update((left,right))
    require(set(nodes) == connected, "Unreachable table")
    deps = {}
    formulas = {}
    for k, field in fields.items():
        calc = field.find("calculation")
        if calc is None:
            continue
        formula = calc.get("formula")
        require(formula and calc.get("class") == "tableau", f"Missing expression for {k}")
        formulas[field.get("caption")] = formula
        # Field captions can contain parentheses, so strip all field references first.
        tokens = re.sub(r'\[[^\]]+\]|"[^"]*"', "", formula)
        require(tokens.count("(") == tokens.count(")") and "[" not in tokens and "]" not in tokens,
                f"Unbalanced Tableau expression for {k}")
        require(len(re.findall(r"\b(IF|CASE)\b", tokens)) == len(re.findall(r"\bEND\b",tokens)),
                f"Unbalanced conditional for {k}")
        for match in re.findall(r"\[Parameters\]\.(\[[^\]]+\])", formula):
            require(match in params, f"Parameter not found for {k}")
        local = re.sub(r"\[Parameters\]\.\[[^\]]+\]", "", formula)
        deps[k] = set(re.findall(r"\[[^\]]+\]", local))
        require(deps[k] <= fields.keys(), f"Unknown fields in {k}: {deps[k]-fields.keys()}")
    def walk(key, seen):
        require(key not in seen, "Circular calculated field " + key)
        for dep in deps.get(key, ()):
            walk(dep, seen | {key})
    for k in deps:
        walk(k,set())
    return files, formulas, len(edges)


def verify_sheet(ws, sources, actions):
    view = ws.find("table/view")
    deps = indexed(view, "datasource-dependencies", "datasource")
    known, used, groups = set(), set(), set()
    for sid, local in deps.items():
        fields = indexed(sources[sid], "column")
        for field in local.findall("column"):
            name = field.get("name")
            require(name in fields and field.get("datatype") == fields[name].get("datatype"),
                    f"Invalid sheet declaration for {name}")
            calc = field.find("calculation")
            if calc is not None:
                require(fields[name].find("calculation").get("formula") == calc.get("formula"),
                        f"Stale worksheet formula for {name}")
        available = indexed(local, "column")
        for k, item in indexed(local, "column-instance").items():
            require(item.get("column") in available, f"Unresolved shelf field {k}")
            known.add(f"[{sid}].{k}")
        groups.update(f"[{sid}].{k}" for k in indexed(sources[sid], "group"))
    for node in ws.iter():
        if node.tag in {"rows","cols","column"} and node.text and node.text.strip():
            used.add(node.text)
        if node.tag in {"filter","color","size","text","tooltip","lod","computed-sort"} and node.get("column"):
            used.add(node.get("column"))
        for key in ("field","ordering-field","using"):
            if node.get(key):
                used.add(node.get(key))
        if node.get(NAMESPACE+"ui-action-filter"):
            require(node.get(NAMESPACE+"ui-action-filter") in actions, "Missing filter action")
    require(used <= (known | groups), f"Unknown shelf references in {ws.get('name')}: {used-known-groups}")
    require(ws.find("table/panes/pane/mark") is not None, "Worksheet has no marks")
    return known


def verify_layout(dashboards, worksheet_refs, windows, actions, params):
    sheets_seen, controls = set(), set()
    for title, dash in dashboards.items():
        zones = indexed(dash, "zones/zone", "id")
        boxes, charts = [], set()
        for zid, zone in zones.items():
            x,y,w,h = [int(zone.get(k)) for k in ("x","y","w","h")]
            kind, name, param = zone.get("type-v2"), zone.get("name"), zone.get("param")
            require(min(x,y)>=0 and min(w,h)>0 and max(x+w,y+h)<=100000, f"{title} zone {zid} out of bounds")
            if kind == "layout-basic":
                continue
            for left,top,right,bottom,other_id in boxes:
                require(x+w<=left or x>=right or y+h<=top or y>=bottom,
                        f"{title} zones {zid} and {other_id} overlap")
            boxes.append((x,y,x+w,y+h,zid))
            if name:
                require(name in worksheet_refs, "Dangling chart " + name)
            if kind == "paramctrl":
                require(param in {f"[Parameters].{k}" for k in params}, "Unknown parameter control")
                controls.add(param)
            elif kind in {"filter","color"}:
                require(param in worksheet_refs[name], "Control field missing from " + name)
            elif not kind:
                charts.add(name)
        require(set(indexed(windows[title],"viewpoints/viewpoint")) == charts, "Incorrect dashboard window")
        require(windows[title].find("active").get("id") in zones, "Invalid active zone")
        sheets_seen.update(charts)
        for action in actions.values():
            source = action.find("source")
            if source.get("dashboard") != title:
                continue
            require(source.get("worksheet") in charts, "Unknown action source")
            command = action.find("command")
            p = {i.get("name"):i.get("value") for i in command.findall("param")}
            require(p["target"] == title and set(p["exclude"].split(",")) < charts, "Invalid action target")
    require(sheets_seen == worksheet_refs.keys(), "A worksheet is absent from the dashboards")
    require(controls == {f"[Parameters].{p}" for p in params}, "Hidden parameter control")


def validate(path=OUTPUT, *, check_generator=True):
    root = ET.parse(path).getroot()
    require(root.tag == "workbook", "Wrong root")
    sources = indexed(root,"datasources/datasource")
    params = indexed(sources["Parameters"],"column")
    require(set(params) == {"[Top N]","[Metric selector]"}, "Missing workbook parameter")
    limits = params["[Top N]"].find("range")
    require((limits.get("min"),limits.get("max"),params["[Top N]"].get("value")) == ("1","50","10"),
            "Expected a Top N from 1 to 50 with default 10")
    files, formulas, nlinks = set(), {}, 0
    for sid, source in sources.items():
        if sid == "Parameters":
            continue
        datasets, expressions, n = verify_source(source, path.parent, params)
        files.update(datasets)
        formulas.update(expressions)
        nlinks += n
    require(files == EXPECTED_FILES and nlinks == 8, "Unexpected CSV sources or joins")
    require(METRICS <= formulas.keys(), f"Missing measures: {METRICS-formulas.keys()}")
    windows = indexed(root, "windows/window")
    sheets = indexed(root, "worksheets/worksheet")
    dashboards = indexed(root, "dashboards/dashboard")
    actions = indexed(root,"actions/action")
    require(windows.keys() == sheets.keys() | dashboards.keys(), "Window inventory differs")
    require(set(dashboards) == {"Executive Overview", "Stations and Time Patterns"}, "Expected two dashboards")
    require({x.find("command").get("command") for x in actions.values()} == {"tsc:tsl-filter","tsc:brush"},
            "Both filter and highlight actions are required")
    require(all(x.find("source").get("dashboard") in dashboards for x in actions.values()), "Orphan action")
    action_ids = {el.get(NAMESPACE+"ui-action-filter") for el in root.iter("groupfilter")}
    for k, action in actions.items():
        if action.find("command").get("command") == "tsc:tsl-filter":
            require(k in action_ids, "Filter action has no target binding")
    refs = {name:verify_sheet(ws,sources,actions) for name,ws in sheets.items()}
    verify_layout(dashboards, refs, windows, actions, params)
    require(sheets["Station map"].find("table/panes/pane/mark").get("class") == "Circle" and
            all(sheets["Station map"].find(".//encodings/"+k) is not None for k in ("size","color","lod")),
            "Station map channels missing")
    require(sheets["Start by weekday"].find("table/panes/pane/mark").get("class") == "Square",
            "Time heatmap missing")
    for name in ("Top stations","Top routes"):
        require(sheets[name].find(".//groupfilter[@count='[Parameters].[Top N]']") is not None, f"No Top N on {name}")
    if check_generator:
        require(path.read_bytes().replace(b"\r\n",b"\n") == render(), "TWB differs from generate.py")
    print(f"Tableau XML verified: {len(files)} CSVs, {nlinks} relationships, {len(formulas)} calculated fields, "
          f"{len(sheets)} worksheets, {len(dashboards)} dashboards, {len(params)} parameters, {len(actions)} actions")


if __name__ == "__main__":
    validate()
