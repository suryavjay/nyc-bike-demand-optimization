"""Build the Tableau workbook from a deterministic, relative-path schema.

Run from any directory with Python 3.11+. All generated identifiers are stable.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import uuid
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "BikeShare.twb"
VERSION = "18.1"
NAVY, TEAL, BLUE, ORANGE = "#112D4E", "#007F83", "#2166BE", "#D65831"
MUTED, PAPER, WHITE = "#445E77", "#EFF4F8", "#FFFFFF"
INTEGER = "n#,##0;-#,##0"
DECIMAL = "n#,##0.00;-#,##0.00"
PERCENT = "p0.0%"
TRIPS, FLOW = "federated.citibiketrips", "federated.citibikeflow"
OVERVIEW, STATIONS = "Executive Overview", "Stations and Time Patterns"
SOURCES = {TRIPS: "Trips", FLOW: "Station activity"}
TOP, METRIC = "Top N", "Metric selector"
METRICS = ["Trips", "Average minutes", "Average km"]
# Column order and text-file types are explicit. A station ID is always text.
SCHEMA = {
    "dashboard_trips": "start_date_key start_time_key start_station_key end_station_key rider_type_key bike_type_key duration_min:r distance_km:r is_round_trip",
    "dim_date": "date_key date:d year quarter month month_name:s week day_of_week day_name:s is_weekend is_holiday",
    "dim_time": "time_key hour day_part:s",
    "dim_station": "station_key station_id:s station_name:s latitude:r longitude:r",
    "dim_rider_type": "rider_type_key rider_type:s",
    "dim_bike_type": "bike_type_key bike_type:s",
    "agg_station_daily": "station_key date_key departures arrivals net_flow",
}
# Each edge relates a key in the first (fact) table to a dimension.
MODELS = {
    TRIPS: ("dashboard_trips", [
        ("start_date_key", "dim_date", "date_key"),
        ("start_time_key", "dim_time", "time_key"),
        ("start_station_key", "dim_station", "station_key"),
        ("end_station_key", "destination", "station_key"),
        ("rider_type_key", "dim_rider_type", "rider_type_key"),
        ("bike_type_key", "dim_bike_type", "bike_type_key"),
    ]),
    FLOW: ("agg_station_daily", [
        ("date_key", "dim_date", "date_key"),
        ("station_key", "dim_station", "station_key"),
    ]),
}
CAPTIONS = {
    "dashboard_trips": "Fact trips", "dim_station": "Stations", "destination": "Destinations",
    "dim_date": "Calendar", "dim_time": "Time", "dim_rider_type": "Rider type",
    "dim_bike_type": "Bike type", "agg_station_daily": "Daily station activity",
}
CAPTION = {"station_name": "Station", "destination_station_name": "Destination",
           "rider_type": "Rider", "bike_type": "Bike", "day_of_week": "Weekday",
           "start_time_key": "Start hour", "date": "Date", "hour": "Hour"}
REMOTE = {"string":129, "integer":20, "real":5, "date":7}
# The score uses the count as its integer part. Smaller surrogate keys win ties.
STATION_SCORE = "SUM([daily_departures]) - MIN([station_key]) / 100000.0"
ROUTE_SCORE = "COUNT([start_date_key]) - MIN([start_station_key]) / 100000.0 - MIN([end_station_key]) / 10000000000.0"
# Caption -> expression, result type, format. Simple local names make the
# expressions copyable in Tableau without generated Calculation_N references.
CALCS = {
    TRIPS: {
        "Total Trips": ("COUNT([start_date_key])", "integer", INTEGER),
        "Average Trip Duration (min)": ("AVG([duration_min])", "real", DECIMAL),
        "Median Trip Duration (min)": ("MEDIAN([duration_min])", "real", DECIMAL),
        "Average Distance (km)": ("AVG([distance_km])", "real", DECIMAL),
        "Member Share %": ('COUNT(IF [rider_type] = "member" THEN [start_date_key] END) / COUNT([start_date_key])', "real", PERCENT),
        "Casual Share %": ('COUNT(IF [rider_type] = "casual" THEN [start_date_key] END) / COUNT([start_date_key])', "real", PERCENT),
        "E-bike Share %": ('COUNT(IF [bike_type] = "electric" THEN [start_date_key] END) / COUNT([start_date_key])', "real", PERCENT),
        "Trips per Day": ("COUNT([start_date_key]) / COUNTD([start_date_key])", "real", INTEGER),
        "Round-Trip %": ("AVG([is_round_trip])", "real", PERCENT),
        "Peak Hour": ("WINDOW_MIN(IF COUNT([start_date_key]) = WINDOW_MAX(COUNT([start_date_key])) THEN MIN([start_time_key]) END)", "integer", "n00"),
        "Period-over-Period Trip Growth %": ("IF LOOKUP([Total Trips], -1) > 0 THEN [Total Trips] / LOOKUP([Total Trips], -1) - 1 END", "real", PERCENT),
        "Month": ('LEFT(STR([start_date_key]), 4) + "-" + MID(STR([start_date_key]), 5, 2)', "string", None),
        "Day of month": ("[start_date_key] % 100", "integer", "n0"),
        "Day class": ('IF [is_weekend] = 1 THEN "Weekend" ELSE "Weekday" END', "string", None),
        "Route": ('IF NOT ISNULL([start_date_key]) THEN [station_name] + " → " + [destination_station_name] END', "string", None),
        "Route score": (ROUTE_SCORE, "real", None),
        "Top N Routes": (f'INT(RANK_UNIQUE({ROUTE_SCORE}, "desc") <= [Parameters].[Top N])', "integer", "n0"),
        "Selected metric": ('CASE [Parameters].[Metric selector] WHEN "Trips" THEN [Total Trips] WHEN "Average minutes" THEN [Average Trip Duration (min)] WHEN "Average km" THEN [Average Distance (km)] END', "real", "n#,##0.##;-#,##0.##"),
    },
    FLOW: {
        "Departures": ("SUM([daily_departures])", "integer", INTEGER),
        "Arrivals": ("SUM([daily_arrivals])", "integer", INTEGER),
        "Station Net Flow": ("SUM([daily_departures]) - SUM([daily_arrivals])", "integer", INTEGER),
        "Station score": (STATION_SCORE, "real", None),
        "Top N Stations": (f'INT(RANK_UNIQUE({STATION_SCORE}, "desc") <= [Parameters].[Top N])', "integer", "n0"),
        "Service month": ('LEFT(STR([date_key]), 4) + "-" + MID(STR([date_key]), 5, 2)', "string", None),
    },
}
TABLE_CALCS = {"Period-over-Period Trip Growth %": "Month", "Peak Hour": "start_time_key",
               "Top N Stations": "station_name", "Top N Routes": "Route"}
# Filter actions use one dimension per selector sheet. Highlight actions
# connect station name in the two views without re-running a trip query.
SELECTORS = {"Observed months": "Month", "Rider mix": "rider_type", "Bike mix": "bike_type"}
FIELD = {TRIPS: {}, FLOW: {}}
PARAMS = {}
SHEETS = {}
DASHBOARD_SHEETS = {OVERVIEW: [], STATIONS: []}
ACTION_IDS = {}
NAMESPACE = "http://www.tableausoftware.com/xml/user"


def add(parent, tag, body=None, **attrs):
    attrs = {k.rstrip("_").replace("__", ":").replace("_", "-"): str(v) for k, v in attrs.items() if v is not None}
    item = ET.SubElement(parent, tag, attrs)
    if body is not None:
        item.text = str(body)
    return item


def uid(label):
    return uuid.uuid5(uuid.NAMESPACE_URL, "citibike/tableau/" + label).hex.upper()


def simple_id(parent, category):
    add(parent, "simple-id", uuid="{" + str(uuid.UUID(uid(category + "/" + parent.get("name")))).upper() + "}")


def formula_fields(formula):
    return re.findall(r"\[([^\]]+)\]", formula)


def parameters(group):
    ds = add(group, "datasource", hasconnection="false", inline="true", name="Parameters", version=VERSION)
    add(ds, "aliases", enabled="yes")
    for title in (TOP, METRIC):
        numeric = title == TOP
        value = "10" if numeric else f'"{METRICS[0]}"'
        p = add(ds, "column", caption=title, name=f"[{title}]", datatype="integer" if numeric else "string",
                param_domain_type="range" if numeric else "list", role="measure",
                type="quantitative" if numeric else "nominal", value=value)
        add(p, "calculation", class_="tableau", formula=value)
        if numeric:
            add(p, "range", min=1, max=50, granularity=1)
        else:
            members = add(p, "members")
            for opt in METRICS:
                add(members, "member", value=f'"{opt}"')
        PARAMS[title] = p


def param_deps(parent, names, full=False):
    if not names:
        return
    deps = add(parent, "datasource-dependencies", datasource="Parameters")
    for name in sorted(names):
        spec = deepcopy(PARAMS[name])
        if not full:
            for child in list(spec):
                if child.tag in {"range", "members"}:
                    spec.remove(child)
        deps.append(spec)


def relation(model, bind, logical, physical):
    rel = add(model, "relation", connection=bind, name=logical + ".csv",
              table="[" + physical + "#csv]", type="table")
    fields = add(rel, "columns", character_set="UTF-8", header="yes", locale="en_US", separator=",")
    for i, spec in enumerate(SCHEMA[physical].split()):
        field, _, code = spec.partition(":")
        dt = {"r":"real", "s":"string", "d":"date", "":"integer"}[code]
        add(fields, "column", datatype=dt, name=field, ordinal=i,
            date_parse_format="yyyy-MM-dd" if dt == "date" else None)
    return rel


def build_source(group, sid):
    ds = add(group, "datasource", caption=SOURCES[sid], inline="true", name=sid, version=VERSION)
    rels, keys, objects = {}, {}, {}
    fact, edges = MODELS[sid]
    tables = [fact] + [x[1] for x in edges]
    physicals = {t: ("dim_station" if t == "destination" else t) for t in tables}
    connection = add(ds, "connection", class_="federated")
    # The text connector discovers sibling files in its configured directory.
    bind = "textscan." + uid(sid)[:28].lower()
    named = add(add(connection, "named-connections"), "named-connection", caption=CAPTIONS[fact], name=bind)
    add(named, "connection", class_="textscan", directory="../data/processed", filename=fact+".csv", password="", server="")
    model = add(connection, "relation", type="collection")
    maps = add(connection, "cols")
    metadata = add(connection, "metadata-records")
    add(ds, "aliases", enabled="yes")
    for table in tables:
        objs = table + ".csv_" + uid(sid + "/" + table)
        objects[table] = objs
        rels[table] = relation(model, bind, table, physicals[table])
        add(ds, "column", datatype="table", caption=CAPTIONS[table], role="measure", type="quantitative",
            name=f"[__tableau_internal_object_id__].[{objs}]")
        cap = add(metadata, "metadata-record", class_="capability")
        for k, v in (("remote-name", ""), ("remote-type", 0), ("parent-name", f"[{table}.csv]"),
                     ("remote-alias", ""), ("aggregation", "Count"), ("contains-null", "true")):
            add(cap, k, v)
        attributes = add(cap, "attributes")
        for key, value in [("character-set", "UTF-8"), ("field-delimiter", ","), ("header-row", "true"), ("locale", "en_US")]:
            add(attributes, "attribute", f'"{value}"', datatype="string", name=key)
    for table in tables:
        for col in rels[table].findall("columns/column"):
            remote, dtype = col.get("name"), col.get("datatype")
            local = remote if remote not in FIELD[sid] and table != "destination" else table + "_" + remote
            local = {"month":"month_number", "departures":"daily_departures", "arrivals":"daily_arrivals"}.get(local, local)
            keys[(table, remote)] = local
            add(maps, "map", key=f"[{local}]", value=f"[{table}.csv].[{remote}]")
            rec = add(metadata, "metadata-record", class_="column")
            for key, val in [("remote-name", remote), ("remote-type", REMOTE[dtype]),
                             ("local-name", f"[{local}]"), ("parent-name", f"[{table}.csv]"),
                             ("remote-alias", remote), ("ordinal", col.get("ordinal")),
                             ("local-type", dtype), ("aggregation", "Count" if dtype in {"string","date"} else "Sum")]:
                add(rec, key, val)
            if dtype == "string":
                add(rec, "scale", 1)
                add(rec, "width", 1073741823)
            add(rec, "contains-null", "true")
            if dtype == "string":
                add(rec, "collation", flag=0, name="LEN_RGB")
            add(rec, "object-id", f"[{objects[table]}]")
            is_geo = remote in {"latitude", "longitude"}
            measure = dtype == "real" or remote in {"departures", "arrivals", "net_flow"}
            caption = CAPTION.get(local, local.replace("_", " ").capitalize())
            if local == "station_name" and sid == TRIPS:
                caption = "Origin"
            field = add(ds, "column", name=f"[{local}]", caption=caption, datatype=dtype,
                        role="measure" if measure else "dimension",
                        type="quantitative" if measure else "ordinal" if dtype in {"date","integer"} else "nominal",
                        aggregation="Avg" if is_geo else None,
                        semantic_role=f"[Geographical].[{remote.title()}]" if is_geo else None)
            if local == "day_of_week":
                aliases = add(field, "aliases")
                for idx, day in enumerate(("Mon","Tue","Wed","Thu","Fri","Sat","Sun"), 1):
                    add(aliases, "alias", key=idx, value=day)
            FIELD[sid][local] = field
    for name, (expr, dtype, fmt) in CALCS[sid].items():
        dim = dtype == "string" or name == "Day of month"
        c = add(ds, "column", caption=name, name=f"[{name}]", datatype=dtype, default_format=fmt,
                role="dimension" if dim else "measure", type="nominal" if dtype == "string" else "quantitative")
        calc = add(c, "calculation", class_="tableau", formula=expr)
        if name in TABLE_CALCS:
            add(calc, "table-calc", ordering_type="Rows")
        FIELD[sid][name] = c
    action_fields = SELECTORS.values() if sid == TRIPS else ("station_name",)
    for name in action_fields:
        g = add(ds, "group", caption=f"Action ({name})", name=f"[Action ({name})]",
                name_style="unqualified", hidden="true", user__auto_column="sheet_link")
        add(add(g, "groupfilter", function="crossjoin"), "groupfilter", function="level-members", level=f"[{name}]")
    add(ds, "layout", dim_ordering="alphabetic", measure_ordering="alphabetic", show_structure="true")
    param_deps(ds, {TOP, METRIC} if sid == TRIPS else {TOP})
    graph = add(ds, "object-graph")
    nodes = add(graph, "objects")
    for t, rel in rels.items():
        obj = add(nodes, "object", id=objects[t], caption=CAPTIONS[t])
        add(obj, "properties", context="").append(deepcopy(rel))
    links = add(graph, "relationships")
    for fk, table, pk in edges:
        link = add(links, "relationship")
        eq = add(link, "expression", op="=")
        add(eq, "expression", op=f"[{keys[fact, fk]}]")
        add(eq, "expression", op=f"[{keys[table, pk]}]")
        add(link, "first-end-point", object_id=objects[fact])
        add(link, "second-end-point", object_id=objects[table])


def instance(sid, name):
    """Return Tableau's internal shelf identifier, derivation and field type."""
    meta = FIELD[sid][name]
    typ = meta.get("type")
    if name == "date":
        deriv, code, typ = "None", "none", "ordinal"
    elif name in {"latitude", "longitude"}:
        deriv, code = "Avg", "avg"
    elif meta.get("role") == "dimension":
        deriv, code = "None", "none"
    elif name in CALCS[sid]:
        deriv, code = "User", "usr"
    else:
        deriv, code = "Sum", "sum"
    return f"[{code}:{name}:{typ[0]}k]", deriv, typ


def ref(sid, name):
    return f"[{sid}].{instance(sid, name)[0]}"


def references(sid, fields):
    all_fields, params = set(), set()
    todo = list(fields)
    while todo:
        field = todo.pop()
        if field in all_fields:
            continue
        if field in PARAMS:
            params.add(field)
        elif field != "Parameters":
            all_fields.add(field)
            if field in CALCS[sid]:
                todo += formula_fields(CALCS[sid][field][0])
    return all_fields, params


def dependencies(parent, sid, names, extra=()):
    fields, params = references(sid, set(names) | set(extra))
    sources = add(parent, "datasources")
    add(sources, "datasource", caption=SOURCES[sid], name=sid)
    if params:
        add(sources, "datasource", name="Parameters")
    if "latitude" in names:
        add(add(parent, "mapsources"), "mapsource", name="Tableau")
    param_deps(parent, params, full=True)
    deps = add(parent, "datasource-dependencies", datasource=sid)
    for field in sorted(fields):
        deps.append(deepcopy(FIELD[sid][field]))
    for field in sorted(names):
        inst, kind, typ = instance(sid, field)
        label = add(deps, "column-instance", name=inst, column=f"[{field}]", derivation=kind, pivot="key", type=typ)
        if field in TABLE_CALCS:
            add(label, "table-calc", ordering_field=ref(sid, TABLE_CALCS[field]), ordering_type="Field")


def filter_action(actions, dashboard, source, field, exclude):
    action_name = f"[Action{len(actions)+1}_{uid(source)}]"
    ACTION_IDS[field] = action_name
    action = add(actions, "action", caption="Filter by " + field, name=action_name)
    add(action, "activation", auto_clear="true", type="on-select")
    add(action, "source", type="sheet", dashboard=dashboard, worksheet=source)
    cmd = add(action, "command", command="tsc:tsl-filter")
    add(cmd, "param", name="exclude", value=",".join(exclude))
    add(cmd, "param", name="special-fields", value="all")
    add(cmd, "param", name="target", value=dashboard)


def add_actions(book):
    actions = add(book, "actions")
    for source, field in SELECTORS.items():
        filter_action(actions, OVERVIEW, source, field, [source])
    filter_action(actions, STATIONS, "Station map", "station_name",
                  ["Station map", "Top stations", "Top routes", "Start by weekday", "Hourly activity"])
    for source in ["Station map", "Top stations"]:
        a = add(actions, "action", caption="Locate station from " + source, name=f"[Action{len(actions)+1}_{uid(source+'highlight')}]")
        add(a, "activation", auto_clear="true", type="on-hover")
        add(a, "source", type="sheet", dashboard=STATIONS, worksheet=source)
        cmd = add(a, "command", command="tsc:brush")
        add(cmd, "param", name="exclude", value=source)
        add(cmd, "param", name="field-captions", value="Station")
        add(cmd, "param", name="target", value=STATIONS)


def style(parent, name, options):
    rule = add(parent, "style-rule", element=name)
    for key, value in options.items():
        add(rule, "format", attr=key, value=value)
    return rule


def chart(group, name, title, mark, rows=None, cols=None, *, sid=TRIPS, color=None,
          size=None, lod=None, tooltips=(), label=None, kpi=False, ranking=None,
          palette=None, ink=BLUE, axis_title=None, width=None):
    """Assemble each visible Tableau worksheet and its local dependencies."""
    ws = add(group, "worksheet", name=name)
    SHEETS[name] = ws
    title_text = add(add(add(ws, "layout-options"), "title"), "formatted-text")
    add(title_text, "run", title, fontcolor=MUTED if kpi else NAVY, bold="true",
        fontsize=10 if kpi else 12, fontname="Tableau Medium", fontalignment=1 if kpi else 0)
    table = add(ws, "table")
    view = add(table, "view")
    fields = {v for v in (rows, cols, color, size, lod, label, *tooltips) if v}
    if ranking:
        top, score = ranking
        fields.update([top, score])
    if sid == FLOW:
        fields.add("Service month")
    action_fields = []
    if name in OVERVIEW_SHEETS:
        action_fields = [x for k,x in SELECTORS.items() if name != k]
    elif name == "Station detail":
        action_fields = ["station_name"]
    dependencies(view, sid, fields, action_fields)
    sliced = []
    if sid == FLOW:
        # A shared context filter precedes both Top N and table calculations.
        svc = ref(sid, "Service month")
        f = add(view, "filter", class_="categorical", column=svc, context="true", filter_group=1)
        add(f, "groupfilter", function="level-members", level=instance(sid, "Service month")[0],
            user__ui_domain="database", user__ui_enumeration="all", user__ui_marker="enumerate")
        sliced.append(svc)
    for action_field in action_fields:
        expr = f"[{sid}].[Action ({action_field})]"
        f = add(view, "filter", class_="categorical", column=expr)
        add(f, "groupfilter", function="level-members", level=f"[{action_field}]",
            user__ui_action_filter=ACTION_IDS[action_field], user__ui_enumeration="all", user__ui_marker="enumerate")
        sliced.append(expr)
    if ranking:
        # Push the cut down to the connector. Ranking all O(S^2) routes in
        # the visualization layer would inflate mark count and memory use.
        f = add(view, "filter", class_="categorical", column=ref(sid, rows))
        cut = add(f, "groupfilter", function="end", end="top", count="[Parameters].[Top N]", units="records",
                  user__ui_marker="end", user__ui_top_by_field="false")
        order = add(cut, "groupfilter", direction="DESC", expression=CALCS[sid][score][0],
                    function="order", user__ui_marker="order")
        add(order, "groupfilter", function="level-members", level=instance(sid,rows)[0],
            user__ui_enumeration="all", user__ui_marker="enumerate")
        sliced.append(ref(sid, rows))
        # Mirror the selection in a visible, reusable calculation.
        keep = add(view, "filter", class_="quantitative", column=ref(sid, top), included_values="in-range")
        add(keep, "min", 1)
        add(keep, "max", 1)
        sliced.append(ref(sid,top))
        add(view, "computed-sort", direction="DESC", column=ref(sid, rows), using=ref(sid, score))
    if sliced:
        slices = add(view, "slices")
        for expr in sliced:
            add(slices, "column", expr)
    add(view, "aggregation", value="true")
    looks = add(table, "style")
    style(looks, "table", {"background-color":WHITE})
    header = style(looks, "header", {"color":MUTED, "font-size":9})
    if width:
        add(header, "format", attr="width-header", value=width)
    sheet = style(looks, "worksheet", {"font-family":"Tableau Book"})
    for direction in ("rows", "cols"):
        add(sheet, "format", attr="display-field-labels", scope=direction, value="false")
    if axis_title is not None:
        axis = style(looks, "axis", {})
        for key, value in axis_title.items():
            add(axis, "format", attr="title", class_=0, scope=key, field=ref(sid,rows if key == "rows" else cols), value=value)
    if "latitude" in fields:
        style(looks, "map", {"washout":0.65})
    if palette:
        rule = style(looks, "mark", {})
        field = ref(sid, color)
        if isinstance(palette, dict):
            encoding = add(rule, "encoding", attr="color", field=field, type="palette")
            for item, rgb in palette.items():
                add(add(encoding,"map",to=rgb),"bucket",f'"{item}"')
        else:
            diverges = palette[0] == "diverging"
            encoding = add(rule, "encoding", attr="color", field=field, type="custom-interpolated",
                           symmetric="true" if diverges else None, center=0 if diverges else None)
            ramp = add(encoding,"color-palette",custom="true",name="",type="ordered-"+palette[0])
            for rgb in palette[1:]:
                add(ramp, "color", rgb)
    pane = add(add(table, "panes"), "pane", selection_relaxation_option="selection-relaxation-allow")
    add(add(pane,"view"),"breakdown",value="auto")
    add(pane, "mark", class_=mark)
    enc = add(pane, "encodings")
    for channel, value in (("lod", lod), ("size", size), ("color", color), ("text", label)):
        if value:
            add(enc, channel, column=ref(sid,value))
    for field in tooltips:
        add(enc, "tooltip", column=ref(sid,field))
    if kpi:
        txt = add(add(pane, "customized-label"), "formatted-text")
        add(txt, "run", "<" + ref(sid,label) + ">", fontsize=21, bold="true", fontcolor=ink, fontname="Tableau Medium")
    appearance = add(pane, "style")
    if kpi:
        style(appearance,"cell",{"text-align":"center", "vertical-align":"center"})
        style(appearance,"datalabel",{"font-size":21,"color-mode":"user","color":ink,"font-weight":"bold"})
    opts = {}
    if label:
        opts.update({"mark-labels-show":"true", "mark-labels-cull":"true"})
    if not color:
        opts["mark-color"] = ink
    if mark == "Square":
        opts["size"] = 1
    if mark == "Circle":
        opts.update({"mark-transparency":190,"size":0.55})
    if opts:
        style(appearance, "mark", opts)
    add(table, "rows", ref(sid,rows) if rows else "")
    add(table, "cols", ref(sid,cols) if cols else "")
    simple_id(ws, "sheet")


VOLUME = "Total Trips"
AVG_MIN, MEDIAN_MIN, KM = "Average Trip Duration (min)", "Median Trip Duration (min)", "Average Distance (km)"
GROWTH = "Period-over-Period Trip Growth %"
CARD_DEFS = [
    ("Trip count","Trips",VOLUME, NAVY),
    ("Daily mean","Trips per active day","Trips per Day", NAVY),
    ("Ride duration","Mean minutes",AVG_MIN, BLUE),
    ("Middle duration","Median minutes",MEDIAN_MIN, BLUE),
    ("Ride distance","Mean km",KM, TEAL),
    ("Round trips","Round trips","Round-Trip %", TEAL),
    ("Membership","Member share","Member Share %", BLUE),
    ("Electric bikes","E-bike share","E-bike Share %", TEAL),
]
OVERVIEW_SHEETS = set(SELECTORS) | {k[0] for k in CARD_DEFS} | {"Daily trend", "Day comparison"}
FLOW_COLORS = ("diverging", BLUE, "#8CB7DD", "#E6ECF0", "#ECA283", ORANGE)
DENSITY = ("sequential", "#EAF4F6","#B4E3DE","#72C1BE",TEAL,"#005467",NAVY)


def sheets(book):
    group = add(book, "worksheets")
    for name,title,field,ink in CARD_DEFS:
        chart(group, name, title, "Automatic", kpi=True, label=field, ink=ink)
    chart(group, "Daily trend", "Daily trend by month", "Line", "Selected metric", "Day of month",
          color="Month", tooltips=(VOLUME, AVG_MIN, KM), axis_title={"rows":"", "cols":"Day of month"})
    chart(group, "Observed months", "Trips by month", "Bar", "Month", VOLUME, color="Month",
          label=VOLUME, tooltips=(GROWTH,"Trips per Day"), axis_title={"cols":""})
    chart(group, "Rider mix", "Trips by rider", "Bar", "rider_type", VOLUME,
          color="rider_type", label=VOLUME, tooltips=(AVG_MIN, KM),
          palette={"casual":TEAL,"member":BLUE}, axis_title={"cols":""})
    chart(group, "Bike mix", "Trips by bike", "Bar", "bike_type", VOLUME,
          color="bike_type", label=VOLUME, tooltips=(AVG_MIN, KM),
          palette={"classic":BLUE, "electric":TEAL}, axis_title={"cols":""})
    chart(group, "Day comparison", "Average duration in minutes", "Bar", "Day class", AVG_MIN,
          color="Day class", label=AVG_MIN, tooltips=(MEDIAN_MIN,VOLUME),
          palette={"Weekday":BLUE, "Weekend":TEAL}, axis_title={"cols":""})
    chart(group, "Station map", "Station balance", "Circle", "latitude", "longitude", sid=FLOW,
          lod="station_name", size="Departures", color="Station Net Flow", tooltips=("Arrivals",),
          palette=FLOW_COLORS)
    chart(group, "Top stations", "Stations by departures", "Bar", "station_name", "Departures", sid=FLOW,
          ranking=("Top N Stations","Station score"), color="Station Net Flow", label="Departures",
          tooltips=("Arrivals",), palette=FLOW_COLORS, axis_title={"cols":""}, width=230)
    chart(group, "Station detail", "Selected station · daily net flow", "Bar", "Station Net Flow", "date",
          sid=FLOW, tooltips=("Departures","Arrivals"), color="Station Net Flow",
          palette=FLOW_COLORS, axis_title={"rows":""})
    chart(group, "Start by weekday", "Trip starts by weekday and hour", "Square", "day_of_week", "hour",
          color=VOLUME, tooltips=(AVG_MIN, "Member Share %"), palette=DENSITY)
    chart(group, "Hourly activity", "Trips by local hour", "Bar", VOLUME, "start_time_key",
          tooltips=("Peak Hour", "Member Share %", "Casual Share %"), ink=TEAL, axis_title={"rows":""})
    chart(group, "Top routes", "Routes by departures", "Bar", "Route", VOLUME,
          ranking=("Top N Routes", "Route score"), label=VOLUME, tooltips=(AVG_MIN, KM),
          axis_title={"cols":""}, ink=BLUE, width=325)


class Dashboard:
    """Use pixel coordinates at design time, normalized units in the TWB."""
    def __init__(self, parent, name, height, parameter):
        self.name, self.width, self.height = name, 1360, height
        self.dash = add(parent, "dashboard", name=name, enable_sort_zone_taborder="true")
        add(self.dash, "style")
        add(self.dash, "size", minwidth=self.width, maxwidth=self.width,
            minheight=height, maxheight=height, sizing_mode="fixed")
        sources = add(self.dash, "datasources")
        add(sources, "datasource", name="Parameters")
        if name == STATIONS:
            add(sources, "datasource", caption=SOURCES[FLOW], name=FLOW)
        param_deps(self.dash, [parameter], full=True)
        if name == STATIONS:
            dep = add(self.dash, "datasource-dependencies", datasource=FLOW)
            dep.append(deepcopy(FIELD[FLOW]["date_key"]))
            dep.append(deepcopy(FIELD[FLOW]["Service month"]))
            add(dep, "column-instance", column="[Service month]", name=instance(FLOW,"Service month")[0],
                type="nominal", derivation="None", pivot="key")
        self.zones = add(self.dash, "zones")
        self.zone(0,0,self.width,self.height,kind="layout-basic",bg=PAPER,pad=0)

    def zone(self, x, y, w, h, *, kind=None, bg=WHITE, pad=8, runs=(), **attrs):
        xs, ys = 100000/self.width, 100000/self.height
        z = add(self.zones, "zone", id=len(self.zones)+1, type_v2=kind,
                x=round(x*xs), y=round(y*ys), w=round((x+w)*xs)-round(x*xs),
                h=round((y+h)*ys)-round(y*ys), **attrs)
        if runs:
            fmt = add(z, "formatted-text")
            for content,fontsize,fg,bold in runs:
                add(fmt, "run", content, fontname="Tableau Medium" if bold else "Tableau Book",
                    fontsize=fontsize, fontcolor=fg, bold="true" if bold else None)
        style_zone = add(z, "zone-style")
        for attr, value in [("background-color",bg),("border-style","none"),("margin",0),("padding",pad)]:
            add(style_zone, "format", attr=attr, value=value)
        return z

    def sheet(self, name, x, y, width, height):
        z = self.zone(x,y,width,height,name=name,show_title="true")
        DASHBOARD_SHEETS[self.name].append((name, z.get("id")))

    def header(self, code, headline, subtitle, width):
        self.zone(16,16,width,84,kind="text",bg=NAVY,pad=12,
                  runs=[(f"BIKE SHARE   /   NYC      {code}     ",11,"#96E5E0",True),
                        (headline,19,WHITE,True), ("\n"+subtitle,10,"#DEECF9",False)])

    def note(self,text,x,y,w,h):
        self.zone(x,y,w,h,kind="text",bg=PAPER,pad=4,runs=[(text,10,MUTED,False)])

    def finish(self):
        simple_id(self.dash, "dashboard")


def dashboards(book):
    group = add(book, "dashboards")
    a = Dashboard(group, OVERVIEW, 858, METRIC)
    a.header("01", "Ridership overview",
             "Select a month, rider or bike bar to filter the other views. Select again to clear.", 1036)
    a.zone(1064,16,280,84,kind="paramctrl",mode="compact",param="[Parameters].[Metric selector]",pad=12)
    for idx, (name,*_) in enumerate(CARD_DEFS[:6]):
        a.sheet(name, 16+223*idx, 112, 213, 100)
    a.sheet("Daily trend",16,224,874,334)
    a.sheet("Observed months",902,224,442,222)
    a.sheet("Membership",902,458,215,100)
    a.sheet("Electric bikes",1129,458,215,100)
    a.sheet("Rider mix",16,570,424,224)
    a.sheet("Bike mix",452,570,424,224)
    a.sheet("Day comparison",888,570,456,224)
    a.note("The metric selector changes the daily line. Hover over a month for growth versus the previous observed month. Distance measures the straight line between endpoints.",
           16,807,1328,40)
    a.finish()
    b = Dashboard(group, STATIONS, 1040, TOP)
    b.header("02", "Stations and time patterns",
             "Hover to locate a station. Select a map circle to see its daily balance. Circle size shows departures.",842)
    b.zone(870,16,232,84,kind="filter",name="Station map",mode="dropdown",
           param=ref(FLOW,"Service month"),show_all="true",pad=12)
    b.zone(1114,16,230,84,kind="paramctrl",mode="slider",param="[Parameters].[Top N]",pad=10)
    b.sheet("Station map",16,112,640,346)
    b.sheet("Top stations",668,112,676,346)
    b.zone(16,463,408,62,kind="color",name="Station map",pane_specification_id=0,
           param=ref(FLOW,"Station Net Flow"),pad=5)
    b.note("Blue stations gain bikes. Orange stations lose bikes. Service month filters the map, station ranking and daily balance.",
           438,470,906,46)
    b.sheet("Start by weekday",16,536,640,254)
    b.sheet("Hourly activity",16,802,640,182)
    b.sheet("Top routes",668,536,676,254)
    b.sheet("Station detail",668,802,676,182)
    b.note("Darker cells indicate more starts. The hour and route charts cover all observed dates. With no station selected, daily net flow across the network is zero.",
           16,996,1328,36)
    b.finish()


def windows(book):
    root = add(book, "windows", source_height=30)
    for dashboard, sheetlist in DASHBOARD_SHEETS.items():
        window = add(root, "window", class_="dashboard", name=dashboard, maximized="true" if dashboard == OVERVIEW else None)
        vps = add(window, "viewpoints")
        for sheet,_ in sheetlist:
            vp = add(vps, "viewpoint", name=sheet)
            add(vp,"zoom",type="fit-width" if sheet in {"Top stations","Top routes"} else "entire-view")
        add(window, "active", id=sheetlist[0][1])
        simple_id(window, "window")
    for name, sheet in SHEETS.items():
        window = add(root,"window",class_="worksheet",name=name)
        cards = add(window,"cards")
        strip = add(add(cards,"edge",name="left"),"strip",size=160)
        for kind in ("pages","filters","marks"):
            add(strip,"card",type=kind)
        edge = add(cards,"edge",name="top")
        for kind in ("columns","rows","title"):
            add(add(edge,"strip",size="31" if kind == "title" else "2147483647"),"card",type=kind)
        color = sheet.find("table/panes/pane/encodings/color")
        if color is not None:
            strip = add(add(cards, "edge", name="right"),"strip",size=160)
            add(strip, "card",type="color",pane_specification_id=0,param=color.get("column"))
        vp = add(window,"viewpoint")
        add(vp,"zoom",type="fit-width" if name in {"Top routes","Top stations"} else "entire-view")
        simple_id(window, "window")


def render():
    for fields in FIELD.values():
        fields.clear()
    for tabs in DASHBOARD_SHEETS.values():
        tabs.clear()
    SHEETS.clear()
    root = ET.Element("workbook", {"original-version": VERSION, "source-build": "2025.1.10 (20251.25.1121.1650)",
                                  "source-platform": "win", "version":VERSION, "xmlns:user": NAMESPACE})
    manifest = add(root,"document-format-change-manifest")
    for tag in ("AccessibleZoneTabOrder","AnimationOnByDefault","MarkAnimation","ObjectModelEncapsulateLegacy",
                "ObjectModelExtractV2","ObjectModelTableType","SchemaViewerObjectModel","SetMembershipControl",
                "SheetIdentifierTracking","WindowsPersistSimpleIdentifiers"):
        add(manifest,tag)
    prefs = add(root,"preferences")
    add(prefs,"preference",name="ui.encoding.shelf.height",value=24)
    add(prefs,"preference",name="ui.shelf.height",value=26)
    sources = add(root,"datasources")
    parameters(sources)
    for sid in SOURCES:
        build_source(sources,sid)
    add(add(root,"mapsources"),"mapsource",name="Tableau")
    add_actions(root)
    sheets(root)
    dashboards(root)
    windows(root)
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


if __name__ == "__main__":
    OUTPUT.write_bytes(render())
    print(f"Wrote {OUTPUT.name} with {len(SHEETS)} worksheets and {len(DASHBOARD_SHEETS)} dashboards")
