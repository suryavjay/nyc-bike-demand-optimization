"""Build an offline summary from the same valid rows as the two BI reports."""

import calendar
import json
from pathlib import Path


def write_preview(con, root: Path, real: bool):
    # Materialize only a few hundred aggregates in Python. No trip details enter the page.
    metrics = con.execute("""
        SELECT strftime(d."date", '%Y-%m') AS period, count(*) AS n,
               count(*) FILTER (WHERE r.rider_type='member'),
               count(*) FILTER (WHERE b.bike_type='electric'),
               round(avg(t.duration_min),2), round(median(t.duration_min),2),
               count(DISTINCT t.start_date_key)
        FROM trips t JOIN dim_date d ON t.start_date_key=d.date_key
        JOIN dim_rider_type r USING (rider_type_key)
        JOIN dim_bike_type b USING (bike_type_key)
        WHERE t.is_valid GROUP BY ROLLUP(period) ORDER BY period NULLS FIRST
    """).fetchall()
    views = {}
    for period, count, members, electric, mean, median, days in metrics:
        views[period or "all"] = {
            "count": count, "members": members, "electric": electric,
            "mean": float(mean), "median": float(median), "days": days,
            "hours": [0] * 168, "stations": {}
        }
    months = sorted(key for key in views if key != "all")
    series = {month: {} for month in months}
    for period, date, weekday, hour, count in con.execute("""
        SELECT strftime(d."date", '%Y-%m'), day(d."date"), d.day_of_week, h."hour", count(*)
        FROM trips t JOIN dim_date d ON t.start_date_key=d.date_key
        JOIN dim_time h ON t.start_time_key=h.time_key
        WHERE t.is_valid GROUP BY 1,2,3,4 ORDER BY 1,2,3,4
    """).fetchall():
        series[period][date] = series[period].get(date, 0) + count
        for key in ("all", period):
            views[key]["hours"][(weekday - 1) * 24 + hour] += count

    # Sort before selecting each top five so the two-month ranking uses the entire network.
    by_period = {key: [] for key in views}
    for period, name, starts, ends in con.execute("""
        SELECT strftime(d."date", '%Y-%m') AS period, s.station_name,
               sum(a.departures), sum(a.arrivals)
        FROM agg_station_daily a JOIN dim_date d USING(date_key)
        JOIN dim_station s USING(station_key)
        GROUP BY s.station_id, s.station_name, ROLLUP(period)
        ORDER BY s.station_id
    """).fetchall():
        by_period[period or "all"].append([name, starts, ends, starts - ends])
    for key, rows in by_period.items():
        view = views[key]
        if (sum(view["hours"]) != view["count"] or sum(row[1] for row in rows) != view["count"]
                or sum(row[2] for row in rows) != view["count"]):
            raise ValueError(f"Preview and trip totals disagree for {key}")
        view["stations"] = {
            "out": sorted(rows, key=lambda row: -row[3])[:5],
            "in": sorted(rows, key=lambda row: row[3])[:5],
            "busy": sorted(rows, key=lambda row: -row[1])[:5],
        }

    payload = json.dumps({"views": views, "months": months, "series": series},
                         separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    label = "Real trip data" if real else "Synthetic data · simulated trips only"
    title = " and ".join(calendar.month_name[int(m[-2:])] for m in months)
    page = (_HTML.replace("@@SOURCE@@", label)
            .replace("@@TITLE@@", title)
            .replace("@@SUMMARY@@", f"{views['all']['count']:,} valid trips over {views['all']['days']} days.")
            .replace("@@ATTRIBUTION@@", "NYC Bike Share, LLC" if real else "Seeded simulation")
            .replace("@@MODE@@", "real" if real else "synthetic")
            .replace("@@DATA@@", payload.replace("<", r"\u003c")))
    destination = root / "docs" / "PREVIEW.html"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(page, encoding="utf-8")


_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NYC bike share · @@TITLE@@ ridership | @@SOURCE@@</title>
<link rel="stylesheet" href="assets/font.css">
<style>
:root{
  --navy:#0d2944; --ink:#112f47; --muted:#465d72; --edge:#d2dfe8;
  --paper:#fff; --bg:#f3f7fa; --blue:#47628b; --teal:#006d65;
  --loss:#a64018; --mint:#76e1d4; --rule:#e4ebf0; --focus:#245edc;
  --control:#788da0; --selected:#def3ef; --detail:#eff7f7;
  --pad:24px; --gap:16px;
  font:100%/1.4 "Public Sans",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,sans-serif;
  color:var(--ink);background:var(--bg);font-variant-numeric:tabular-nums;
  scrollbar-color:#91a8b8 var(--bg);caret-color:var(--blue)
}
*{box-sizing:border-box}
body,h1,h2,p,dl,dd,figure{margin:0}
::selection{background:#bbeee5;color:var(--navy)}
:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
.wrap{width:min(1256px,calc(100% - 80px));margin-inline:auto}
.mast{background:var(--navy);color:white}
.mast .wrap,.heading,.brand,.source,.section-title,.readouts,.key,.day-actions,footer,.flow-key{
  display:flex;align-items:center
}
.mast .wrap,.heading,.section-title,.readouts,footer{justify-content:space-between;gap:12px}
.mast .wrap{min-height:54px}
.brand{gap:10px;white-space:nowrap;font-weight:680;letter-spacing:-.02em;font-size:1.0625rem}
.brand svg{width:36px;color:var(--mint)}
.brand span{border-left:1px solid #537085;padding-left:14px;margin-left:4px;font-size:.875rem;letter-spacing:0;color:#d4e4ed;font-weight:480}
.source{gap:14px;color:#dbe8f0;font-size:.8125rem;flex-wrap:wrap}
.source span{display:inline-flex;gap:8px;align-items:center}

.synthetic .source span{font-weight:650;color:#ffdfb1}
#coverage{border-left:1px solid #537085;padding-left:14px}
.heading{padding:18px 0 15px}
h1,h2{font-weight:680;text-wrap:balance;color:var(--navy)}
h1{font-size:clamp(1.25rem,1rem + .84vw,1.8rem);line-height:1.18}
h2{letter-spacing:-.018em;font-size:1.2rem;line-height:1.3}
button,select{cursor:pointer;font:inherit;color:var(--ink);font-size:.875rem;font-weight:550}
button{background:transparent;border:0;padding:0;display:grid;place-items:center}
button:disabled{color:#7b8994;cursor:default}
button:not(:disabled):hover,select:hover{background:#e7eff5}
button:not(:disabled):active{background:#d2e1ec}
.periods{background:var(--paper);display:flex;gap:3px;flex-shrink:0;border:1px solid #c5d4de;padding:3px;border-radius:10px}
.periods button{min-height:36px;padding:0 16px;border-radius:7px;flex:1 0 auto}
.periods button[aria-pressed="true"]{background:var(--navy);color:#fff;font-weight:600}
@media(prefers-reduced-motion:no-preference){
  .periods button{transition:color .16s ease-out,background-color .16s ease-out}
}
.panel{border:1px solid var(--edge);border-radius:12px;background:var(--paper);padding:20px var(--pad);min-width:0}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));padding:16px 0;margin-bottom:var(--gap);background:var(--paper);border:1px solid var(--edge);border-radius:12px}
.metrics>div{padding:0 var(--pad)}
.metrics>div+div{border-left:1px solid var(--edge)}
dt,.subtitle,.source,footer,.key,.readouts,.flow-key{font-size:.8125rem}
dt{font-weight:560;color:var(--muted);font-size:.875rem}
dd{line-height:1.25;margin-top:2px}
dd strong{letter-spacing:-.035em;font-size:1.95rem;font-weight:670}
dd small{margin-left:5px;font-size:1.0625rem;font-weight:550}
dd:last-child,.subtitle,footer,.readouts,.flow-key{color:var(--muted)}
dd:last-child{font-size:.8125rem;margin-top:4px;text-wrap:pretty}
.subtitle{margin-top:4px;line-height:1.45;text-wrap:balance}
.subtitle b,.readouts b{color:var(--ink);font-weight:620}
.section-title,.readouts,footer{flex-wrap:wrap}
.daily{padding:0;display:grid;grid-template-columns:minmax(242px,24%) 1fr;align-items:stretch;overflow:hidden}
.comparison{display:flex;flex-direction:column;justify-content:center;gap:18px;padding:20px var(--pad);background:var(--detail);border-right:1px solid var(--edge)}
#growth{font-size:.875rem;line-height:1.45;color:var(--muted);text-wrap:pretty}
#growth b{color:var(--teal);display:block;font-weight:660;font-size:clamp(1.25rem,1.95vw,1.7rem);letter-spacing:-.025em;margin-bottom:2px;line-height:1.18}
.totals{display:grid;gap:13px}
.amount{display:flex;justify-content:space-between;gap:8px;align-items:baseline;color:var(--muted);font-size:.8125rem;font-weight:500}
.amount b{font-weight:650;color:var(--ink);font-size:.875rem}
.rail{margin-top:5px;height:7px;border-radius:3px;background:#dbe8eb;overflow:hidden}
.rail i{display:block;height:100%;background:var(--blue);border-radius:inherit}
.rail .accent{background:var(--teal)}
.trend{min-width:0;padding:14px var(--pad) 16px;display:grid;grid-template-rows:1fr auto}
#chart .end-value{font-weight:660}
#chart .end-month{font-weight:520}
#chart .annotation{font-size:12px;fill:var(--ink);font-weight:580}
#chart .older{fill:var(--blue)}
#chart .newer{fill:var(--teal)}
#chart .peak-label{paint-order:stroke;stroke:var(--paper);stroke-width:4px;stroke-linejoin:round}
#chart:focus-visible{outline-offset:1px}
#chart .point{pointer-events:none}
@media(prefers-reduced-motion:no-preference){
  .rail i{transition:transform .2s ease-out}
  .trend .signal{animation:show-signal .18s ease-out}
  @keyframes show-signal{from{opacity:.55}to{opacity:1}}
}
.key,.day-actions,.flow-key{gap:16px;flex-wrap:wrap}
.key{gap:7px;font-weight:520;white-space:nowrap}
.key::before{content:"";display:inline-block;background:var(--blue);width:9px;height:9px;border-radius:2px}
.key.late::before{background:var(--teal);border-radius:50%}
.key b{font-weight:660}
#chart{width:100%;height:216px;display:block;margin:0 0 10px;cursor:crosshair;touch-action:pan-y pinch-zoom}
#chart text{font-family:inherit;font-size:12px;fill:var(--muted)}
.day-actions{gap:12px;flex-wrap:nowrap}
.day-controls{display:flex;align-items:center;border:1px solid var(--edge);border-radius:8px;flex-shrink:0}
.day-controls button{height:34px;width:34px;border-radius:7px}
.day-controls svg{width:16px;height:16px}
#dateIndex{min-width:58px;text-align:center;font-weight:600;color:var(--ink);white-space:nowrap}
#dailyFocus{display:flex;align-items:center;gap:18px;color:var(--muted)}
#dailyFocus .key b{color:var(--ink);min-width:6ch;text-align:right}
.readouts{gap:8px}
.split{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:var(--gap);margin-top:var(--gap)}
table{width:100%;border-collapse:collapse;font-size:.84375rem}
th{font-weight:560;color:var(--muted)}
#grid{table-layout:fixed;border-collapse:separate;border-spacing:3px;margin:13px -3px 11px;width:calc(100% + 6px)}
#grid th{font-size:.75rem;padding:0}
#grid th:first-child{text-align:left;width:35px}
#grid td{height:24px;padding:0;border-radius:3px;cursor:crosshair}
#grid td.chosen{outline:2px solid var(--navy);box-shadow:inset 0 0 0 2px white}
#grid td span,.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.scale{display:flex;align-items:center;gap:7px;font-size:.75rem}
.scale i{display:inline-block;height:8px;width:72px;background:linear-gradient(90deg,#edf5f5,#83d0bd,#1a9487,#004e4c);border-radius:2px}
#cell{color:var(--ink)}
.chart-note,.flow-key{font-size:.78125rem;margin-top:12px;color:var(--muted);line-height:1.45}
select{border-radius:8px;border:1px solid #b5c6d3;min-height:36px;padding:0 30px 0 11px;appearance:none;max-width:100%;font-size:.8125rem;background-color:var(--paper)}
select:hover{border-color:#748c9e}
.select{position:relative;max-width:100%;min-width:0}
.select svg{position:absolute;right:10px;top:50%;transform:translateY(-50%);width:13px;height:13px;pointer-events:none}
.stations{margin-top:12px}
.stations th,.stations td{border-bottom:1px solid var(--rule);text-align:right;padding:9px 0 9px 12px;line-height:1.35}
.stations th{font-size:.78125rem;white-space:nowrap}
.stations tbody tr:last-child :is(td,th){border-bottom:0}
.stations th:first-child,.stations td:first-child{text-align:left;padding-left:0;width:49%}
.stations tbody th{font-size:inherit;white-space:normal;font-weight:550;overflow-wrap:anywhere;text-wrap:pretty;color:var(--ink)}
.stations td:last-child{font-weight:660}
.stations tbody tr:hover{background:#f5f9fb}
.net{display:flex;align-items:center;justify-content:flex-end;gap:7px;color:var(--shade)}
.net b{font-weight:650;min-width:4.65ch;white-space:nowrap}
.flow{display:block;width:54px;height:6px;position:relative;flex-shrink:0}
.flow::before{content:"";position:absolute;top:-3px;bottom:-3px;left:50%;width:1px;background:#95a9b8}
.flow::after{content:"";position:absolute;top:0;bottom:0;left:calc(50% + 1px);width:var(--length);background:var(--shade);border-radius:0 2px 2px 0}
.inflow .flow::after{left:auto;right:50%;border-radius:2px 0 0 2px}
.flow-key{gap:5px 16px;padding-top:10px;border-top:1px solid var(--rule);margin-top:0}
.flow-key span{display:inline-flex;align-items:center;gap:6px}
.flow-key span::before{content:"";width:8px;height:8px;border-radius:2px;background:var(--loss)}
.flow-key .gain::before{background:var(--teal)}
footer{padding:16px 0 22px}
footer nav{display:flex;gap:20px}
a{color:#1c588b;text-underline-offset:3px;text-decoration-color:#94b4c8}
a:hover{text-decoration-color:currentColor}
.skip{position:absolute;top:8px;left:10px;z-index:3;background:var(--paper);padding:10px 15px}
.skip:not(:focus){width:1px;height:1px;padding:0;overflow:hidden;clip-path:inset(50%)}
button,select,.action{touch-action:manipulation}
.action,.hour-controls button,#closeTable{display:inline-flex;align-items:center;justify-content:center;border-radius:8px;min-height:36px}
.action svg,.hour-controls svg,#closeTable svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.7;flex-shrink:0}
.action{gap:8px;padding:0 12px;border:1px solid var(--control);font-size:.8125rem;font-weight:590;white-space:nowrap;text-decoration:none;color:var(--navy)}
.hour-controls{display:flex;align-items:center;justify-content:space-between;gap:6px;background:var(--bg);border-radius:8px}
.hour-controls button,#closeTable{min-width:36px}
#cell{min-width:165px;text-align:center}
dialog{border:none;border-radius:16px;width:min(510px,calc(100% - 24px));padding:16px var(--pad) 20px;background:var(--paper);color:var(--ink)}
dialog[open]{display:flex;flex-direction:column;max-height:90vh;max-height:90dvh}
html:has(dialog[open]){overflow:hidden}
dialog::backdrop{background:rgb(8 22 43 / .5)}
dialog h2{font-size:1.375rem}
dialog .subtitle{margin-top:0}
.scroll{overflow:auto;overscroll-behavior:contain;margin:16px 0;border-block:1px solid var(--edge)}
.scroll table{font-variant-numeric:tabular-nums;border-collapse:separate;border-spacing:0}
.scroll th,.scroll td{text-align:right;padding:9px 12px}
.scroll th:first-child{text-align:left}
.scroll thead,.scroll tfoot{position:sticky}
.scroll thead{top:0}
.scroll tfoot{bottom:0}
.scroll thead th,.scroll tfoot :is(td,th){background:var(--bg);font-weight:650;color:var(--ink)}
.scroll tfoot :is(td,th){border-top:1px solid var(--edge)}
.scroll tbody :is(td,th){border-top:1px solid var(--rule)}
.scroll tbody tr:hover{background:var(--bg)}
.scroll tbody .selected{background:var(--selected);font-weight:650}
.table-actions{display:flex;justify-content:space-between;gap:8px;align-items:center;font-size:.8125rem;color:var(--muted)}
#exportDaily{background:var(--navy);color:white;border-color:transparent}
#exportDaily:hover{background:var(--blue)}
@media(prefers-reduced-motion:no-preference){
  button,.action,select,tr{transition:background-color .16s ease-out,color .16s ease-out}
}
@media(max-width:670px){
  .action{min-height:44px;padding:0 10px}
  .hour-controls{width:100%}
  .hour-controls button,#closeTable{min-height:44px;min-width:44px}
  .scroll :is(td,th){padding:9px 6px;font-size:.8125rem}
  .scale{margin-inline:auto}
  .table-actions{font-size:.75rem}
  #cell{min-width:0}
}
@media(max-width:370px){
  .action{padding-inline:8px;gap:5px;font-size:.75rem}
}
@media(max-height:500px){
  dialog{padding-block:6px;max-height:96dvh}
  .scroll{margin-block:6px}
  dialog .subtitle{display:none}
  .scroll th,.scroll td{padding-block:6px}
}
@media(max-height:850px) and (min-width:1051px){
  :root{--gap:12px;--pad:20px}
  .mast .wrap{min-height:46px}
  .heading{padding:13px 0}
  h1{font-size:1.6875rem}
  .metrics{padding:12px 0}
  dd strong{font-size:1.8125rem}
  .trend,.split .panel{padding-block:12px}
  .comparison{gap:13px;padding-block:14px}
  #chart{height:180px;margin-block:0 8px}
  #grid td{height:20px}
  #grid{margin-block:8px}
  .stations{margin-top:4px}
  .stations td,.stations th{padding-block:7px}
  footer{padding:12px 0}
}
@media(max-width:1180px){
  :root{--pad:18px}
  .wrap{width:calc(100% - 48px)}
  .split{grid-template-columns:1fr 1fr}
  .flow{width:34px}
}
@media(max-width:1050px){
  .split{grid-template-columns:1fr}
  .flow{width:90px}
  .heading{padding:18px 0}
  h1{font-size:1.625rem}
  dd strong{font-size:1.6875rem}
  .periods button{padding-inline:13px}
  .stations th:first-child,.stations td:first-child{width:46%}
}
@media(max-width:960px){
  .daily{grid-template-columns:minmax(0,1fr)}
  .comparison{display:grid;grid-template-columns:1fr 1fr;gap:8px 24px;border-right:none;border-bottom:1px solid var(--edge);padding-block:16px}
  .totals{grid-column:2;grid-row:1/3;align-self:center}
  .trend{padding-block:14px}
}
@media(max-width:780px){
  :root{--pad:15px;--gap:12px}
  .wrap{width:calc(100% - 32px)}
  .heading{gap:14px;flex-wrap:wrap}
  h1{font-size:1.5rem}
  .metrics{padding:15px 0}
  dd strong{font-size:1.5rem}
  .periods button{padding-inline:11px}
  .split .panel{padding-block:16px}
  .mast .wrap{min-height:48px}
  .flow{width:58px}
  .day-controls button{width:38px;height:36px}
}
@media(max-width:670px){
  .heading{padding:17px 0 12px}
  .periods{width:100%;gap:1px}
  .periods button{min-height:44px;padding-inline:4px;font-size:.8125rem;flex:1 1 0}
  .periods button:first-child{flex-grow:1.3}
  .source{gap:0}
  #coverage{display:none}
  .metrics{padding:0;grid-template-columns:repeat(2,minmax(0,1fr))}
  .metrics>div{padding:12px var(--pad)}
  .metrics>div:nth-child(3){border-left:0}
  .metrics>div:nth-child(n+3){border-top:1px solid var(--edge)}
  .brand{font-size:.9375rem;gap:6px}
  .brand svg{width:30px}
  .brand span{font-size:.75rem;padding-left:8px;margin-left:2px}
  .source{font-size:.75rem}
  .synthetic .source{max-width:38%;line-height:1.2}
  .comparison{gap:14px}
  .day-actions{display:contents}
  .day-actions .day-controls{width:auto;flex:1;min-width:0}
  #dailyFocus{order:3}
  .daily .readouts{gap:10px}
  .day-controls{justify-content:space-between;background:var(--bg)}
  .day-controls button{width:44px;height:44px;flex:0 0 44px}
  #dailyFocus{width:100%;justify-content:space-between;gap:6px}
  #dailyFocus .key{gap:5px}
  .key{font-size:.78125rem}
  #dailyFocus{flex-wrap:wrap}
  .flow{display:none}
  .stations td,.stations th{padding-left:8px}
  .stations th:first-child,.stations td:first-child{width:44%}
  .scale i{width:48px}
  .chart-note{margin-top:8px}
  #grid{border-spacing:2px}
  #grid th:first-child{width:29px}
  #grid td{height:26px;border-radius:2px}
  #grid th:nth-child(4n+4){color:transparent}
  h2{font-size:1.0625rem}
  select{min-height:40px}
  .comparison{display:flex;gap:10px;padding-block:15px}
  #growth{font-size:.8125rem}
  #growth b{display:inline;font-size:inherit;margin:0}
  .totals{width:100%;gap:9px}
  .totals>div{display:grid;grid-template-columns:5.3rem minmax(24px,1fr) 5.3rem;align-items:center;gap:8px}
  .amount{display:contents}
  .amount b{grid-column:3;grid-row:1;text-align:right;font-size:.8125rem}
  .amount span{font-size:.75rem}
  .rail{grid-column:2;grid-row:1;margin:0}
  #chart{height:202px}
  .trend{padding:12px var(--pad)}
  .daily .readouts{align-items:center}
  footer{gap:6px 14px;font-size:.75rem}
}
@media(max-width:450px){
  :root{--pad:13px}
  .wrap{width:calc(100% - 24px)}
  .stations{font-size:.78125rem}
  .stations td,.stations th{padding-left:5px}
  .stations th{font-size:.75rem}
  .subtitle{font-size:.8125rem}
  .flow-key{gap:4px 10px}
  .net b{min-width:0}
  .chart-note,.flow-key,dd:last-child{font-size:.75rem}
  #grid{border-spacing:1px;margin-block:12px}
  #grid th{font-size:.75rem}
  dt{font-size:.8125rem}
  #dailyFocus .key b{min-width:0}
}
@media(max-width:370px){
  .brand span{display:none}
  .periods button,.key{font-size:.75rem}
  .metrics>div{padding:10px}
  dd strong{font-size:1.3125rem}
  .stations{font-size:.75rem}
  .stations th:first-child,.stations td:first-child{width:37%}
  .stations th,.stations td{font-size:.75rem}
  .stations .net{gap:0}
  .stations td,.stations th{padding-left:4px}
  #grid th:first-child{width:25px}
}
@media(min-width:671px) and (max-width:780px){
  .metrics>div{padding-inline:12px}
}
@media(pointer:coarse){
  .periods button,.day-controls button,select,.action,.hour-controls button,#closeTable{min-height:44px}
  .day-controls button,.hour-controls button,#closeTable{min-width:44px}
  footer nav a{display:inline-flex;align-items:center;min-height:44px}
}
/* Switch layout when enlarged browser text makes a two-column reading order impractical. */
main{container-type:inline-size}
.mast .wrap,footer nav,.table-actions{flex-wrap:wrap}
.mast .wrap{padding-block:8px}
#dailyFocus,.day-actions{flex-wrap:wrap}
.stations td{white-space:nowrap}
@container (max-width:17rem){
  .metrics{grid-template-columns:1fr}
  .metrics>div+div{border-left:0;border-top:1px solid var(--edge)}
  .totals>div{display:block}
  .amount{display:flex;flex-wrap:wrap}
  .rail{margin-top:3px}
  .day-actions .day-controls{min-width:100%}
  .daily #dailyFocus,.hour-controls{flex-wrap:wrap}
  .hour-controls #cell{flex-basis:100%;order:-1;padding-top:6px}
  .daily #openTable{order:4;width:100%}
  .stations,.stations tbody,.stations tbody th{display:block}
  .stations thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
  .stations tbody tr{display:grid;grid-template-columns:1fr;padding-block:8px;border-top:1px solid var(--rule)}
  .stations tbody th:first-child{width:100%;border:0}
  .stations tbody td{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:2px 0;border:none;flex-wrap:wrap}
  .stations tbody td::before{content:attr(data-label);color:var(--muted);font-weight:450}
  #grid th{font-size:12px}
  #grid th:first-child{width:32px}
}
@media print{
  :root{--bg:white;--gap:8px;--pad:12px}
  *{print-color-adjust:exact}
  .wrap{width:100%}
  .split{grid-template-columns:1fr 1fr}
  .panel{break-inside:avoid}
  footer nav,.flow,.day-controls button,.hour-controls button,#openTable{display:none}
}
</style>
</head>
<body class="@@MODE@@">
<a class="skip" href="#title">Skip to ridership</a>
<header class="mast">
  <div class="wrap">
    <div class="brand">
      <svg viewBox="0 0 48 28" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="10" cy="18" r="8"/><circle cx="38" cy="18" r="8"/>
        <path d="M10 18 18 6 24 18H10M24 18 33 6 18 6M38 18 31 2H36M17 6 16 2M12 2H20"/>
      </svg>Bike Share<span>New York City</span>
    </div>
    <div class="source"><span>@@SOURCE@@</span><p id="coverage"></p></div>
  </div>
</header>
<main class="wrap">
  <div class="heading">
    <h1 class="ts-title" id="title" tabindex="-1">@@TITLE@@ ridership</h1>
    <div class="periods" role="group" aria-label="Reporting period" id="periods"></div>
  </div>
  <noscript>Enable JavaScript to explore the report or read <a href="INSIGHTS.md">the findings</a>.</noscript>
  <dl class="metrics" aria-label="Key metrics" aria-live="polite">
    <div><dt>Valid trips</dt><dd><strong id="trips"></strong></dd><dd id="average"></dd></div>
    <div><dt>Average duration</dt><dd><strong id="duration"></strong><small>min</small></dd><dd id="median"></dd></div>
    <div><dt>Member share</dt><dd><strong id="members"></strong></dd><dd id="casual"></dd></div>
    <div><dt>E-bike share</dt><dd><strong id="electric"></strong></dd><dd id="classic"></dd></div>
  </dl>
  <figure data-picture class="panel daily" aria-labelledby="dailyTitle">
    <figcaption class="comparison">
      <h2 id="dailyTitle">Daily starts</h2>
      <p id="growth">@@SUMMARY@@</p>
      <div id="legend" class="totals" aria-label="Trip comparison"></div>
    </figcaption>
    <div class="trend">
    <svg id="chart" viewBox="0 0 850 216" role="slider" aria-label="Trip starts by day of month" aria-valuemin="1" tabindex="0"></svg>
    <div class="readouts">
      <div class="day-actions">
        <div class="day-controls">
          <button type="button" id="prevDay" aria-label="Previous day" aria-controls="chart dailyFocus">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m12 5-5 5 5 5"/></svg>
          </button>
          <span id="dateIndex"></span>
          <button type="button" id="nextDay" aria-label="Next day" aria-controls="chart dailyFocus">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m8 5 5 5-5 5"/></svg>
          </button>
        </div>
        <div id="dailyFocus"></div>
      </div>
      <button type="button" id="openTable" class="action" aria-haspopup="dialog" aria-controls="dailyTable">
        <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="2" y="3" width="16" height="14" rx="2"/><path d="M2 8h16M2 12.5h16M8 8v9"/></svg>
        View table
      </button>
    </div>
    </div>
  </figure>
  <div class="split">
    <section class="panel" aria-labelledby="heatTitle">
      <h2 id="heatTitle">Starts by day and hour</h2>
      <p class="subtitle" id="peak"></p>
      <table id="grid" aria-label="Trip starts by weekday and hour in New York. Use the arrow keys to explore." tabindex="0"></table>
      <div class="readouts">
        <div class="hour-controls">
          <button id="prevHour" type="button" aria-label="Previous hour" aria-controls="grid cell">
            <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m12 5-5 5 5 5"/></svg>
          </button>
          <p id="cell" aria-live="polite" aria-atomic="true"></p>
          <button id="nextHour" type="button" aria-label="Next hour" aria-controls="grid cell">
            <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m8 5 5 5-5 5"/></svg>
          </button>
        </div>
        <div class="scale">0 <i></i><span id="maxHour"></span></div>
      </div>
      <p class="chart-note">Each cell counts starts for one weekday and hour in New York time.</p>
    </section>
    <section class="panel" aria-labelledby="balanceTitle">
      <div class="section-title">
        <h2 id="balanceTitle">Station balance</h2>
        <div class="select">
          <select id="order" aria-label="Rank stations by">
            <option value="out">Largest net outflow</option>
            <option value="in">Largest net inflow</option>
            <option value="busy">Most starts</option>
          </select>
          <svg viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"><path d="m3 6 5 5 5-5"/></svg>
        </div>
      </div>
      <table class="stations">
        <caption class="sr">Top five stations for the selected ranking</caption>
        <thead><tr><th scope="col">Station</th><th scope="col">Starts</th><th scope="col">Ends</th><th scope="col">Net flow</th></tr></thead>
        <tbody id="rows"></tbody>
      </table>
      <p class="flow-key"><span>More bikes left (+)</span><span class="gain">More bikes arrived (−)</span></p>
      <p class="chart-note">Net flow is starts minus ends. Both count toward the trip’s start date.</p>
    </section>
  </div>
  <footer>
    <p>@@ATTRIBUTION@@ · All valid trips</p>
    <nav aria-label="Supporting documents"><a href="INSIGHTS.md">Eight findings</a><a href="METRICS.md">Metric definitions</a></nav>
  </footer>
</main>
<dialog id="dailyTable" aria-labelledby="tableTitle" aria-describedby="tableIntro">
  <div class="section-title">
    <h2 id="tableTitle">Daily starts</h2>
    <button type="button" id="closeTable" aria-label="Close daily table" autofocus>
      <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15"/></svg>
    </button>
  </div>
  <p class="subtitle" id="tableIntro"></p>
  <div class="scroll" tabindex="0" role="region" aria-label="Daily starts by month">
    <table>
      <caption class="sr">Valid trip starts by day of the month, in New York time</caption>
      <thead id="dayHead"></thead><tbody id="dayRows"></tbody><tfoot id="dayFoot"></tfoot>
    </table>
  </div>
  <div class="table-actions">
    <span>@@SOURCE@@</span>
    <a class="action" id="exportDaily" download>
      <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2v10m-4-4 4 4 4-4M3 12v4a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-4"/></svg>
      Download CSV
    </a>
  </div>
</dialog>
<script type="application/json" id="data">@@DATA@@</script>
<script>
"use strict";
const $ = id => document.getElementById(id);
const {views, months, series} = JSON.parse($("data").textContent);
const int = n => n.toLocaleString("en-US",{maximumFractionDigits:0});
const pct = n => (100*n).toFixed(2) + "%";
const clock = h => String(h).padStart(2,"0")+":00";
const monthName = (key,full=false) => new Date(key+"-01T00:00:00Z").toLocaleDateString("en-US",{
  month:full?"long":"short",year:"numeric",timeZone:"UTC"});
const dateName = (key,day) => new Date(key+"-"+String(day).padStart(2,"0")+"T00:00:00Z")
  .toLocaleDateString("en-US",{month:"short",day:"numeric",timeZone:"UTC"});
const days = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
function add(tag,parent,text){
  const el=document.createElement(tag);
  if(text!==undefined) el.textContent=text;
  parent.append(el);
  return el;
}
function keyLabel(root,key,label,value){
  const item=add("span",root,label+" ");
  item.className="key"+(key===months[1]?" late":"");
  add("b",item,value);
}
let active="all",selectedDay=1,focusHour=0,axis;
let userDay=null,userHour=null;
const selected=()=>active==="all"?months:[active];
const peakAt=a=>a.indexOf(Math.max(...a));

// Each pair of bars shares a zero baseline. Single periods compare days, never a day with a whole month.
function compareBars(pairs){
  const bound=Math.max(1,...pairs.map(([,n])=>n));
  const root=$("legend");
  root.replaceChildren();
  for(const [label,n,accent] of pairs){
    const container=add("div",root),amount=add("div",container);
    amount.className="amount";
    add("span",amount,label);
    add("b",amount,int(n));
    const rail=add("div",container);
    rail.className="rail";
    rail.setAttribute("aria-hidden","true");
    const fill=add("i",rail);
    fill.className=accent?"accent":"";
    fill.style.width=(100*n/bound)+"%";
  }
}
function updateMetrics(){
  const v=views[active];
  $("title").textContent=(active==="all"?"@@TITLE@@":monthName(active,true))+" ridership";
  $("trips").textContent=int(v.count);
  $("average").textContent=int(v.count/v.days)+" per active day";
  $("duration").textContent=v.mean.toFixed(2);
  $("median").textContent=v.median.toFixed(2)+" min median";
  $("members").textContent=pct(v.members/v.count);
  $("casual").textContent=pct(1-v.members/v.count)+" casual";
  $("electric").textContent=pct(v.electric/v.count);
  $("classic").textContent=pct(1-v.electric/v.count)+" classic";
  $("coverage").textContent=v.days+" active days";
  const hours=Array.from({length:24},(_,h)=>days.reduce((sum,_,i)=>sum+v.hours[24*i+h],0));
  const peak=peakAt(hours);
  $("peak").replaceChildren("Peak hour ");
  add("b",$("peak"),clock(peak)+"–"+clock((peak+1)%24));
  $("peak").append(" · "+int(hours[peak])+" starts");
  const growth=$("growth");
  growth.replaceChildren();
  if(active==="all"){
    const [a,b]=months;
    const change=views[b].count/views[a].count-1;
    const unit=change<0?" fewer":change>0?" more":"";
    add("b",growth,pct(Math.abs(change))+unit);
    const name=k=>monthName(k,true).split(" ")[0];
    if(change===0) growth.replaceChildren("The two months had the same number of trips.");
    else growth.append(" trips in "+name(b)+" than in "+name(a)+".");
    compareBars(months.map(k=>[monthName(k),views[k].count,k===b]));
  }else{
    const [day,n]=Object.entries(series[active]).sort((a,b)=>b[1]-a[1])[0];
    add("b",growth,int(n)+" trips");
    growth.append(" on "+dateName(active,day)+", the busiest day.");
    compareBars([["Daily avg.",v.count/v.days,false],[dateName(active,day)+" peak",n,true]]);
  }
}

// Use actual plot width so the text and stroke widths stay legible on resize.
function drawChart(){
  const chart=$("chart");
  const w=Math.max(chart.clientWidth,230),h=chart.clientHeight||210;
  const left=40,right=w-(w>420?82:61),top=w>=535?32:16,bottom=h-27;
  const keys=selected();
  const last=Math.max(...keys.flatMap(k=>Object.keys(series[k]).map(Number)));
  // Keep a fixed scale between periods so a filter change preserves the comparison.
  const rawMax=Math.max(...months.flatMap(k=>Object.values(series[k])));
  const unit=Math.pow(10,Math.floor(Math.log10(rawMax/4)));
  const step=Math.max(1,Math.ceil(rawMax/4/unit)*unit);
  const x=d=>left+(right-left)*(d-1)/(last-1||1);
  const y=n=>bottom-(bottom-top)*n/(4*step);
  axis={w,left,right,last,x,y,top,bottom};
  chart.setAttribute("viewBox","0 0 "+w+" "+h);
  chart.setAttribute("aria-valuemax",last);
  const svg=[];
  for(let i=0;i<=4;i++){
    const n=i*step, yy=y(n);
    svg.push('<line x1="'+left+'" x2="'+right+'" y1="'+yy+'" y2="'+yy+'" stroke="var(--edge)"'+(i?' stroke-dasharray="3 4"':'')+'/>');
    svg.push('<text x="'+(left-9)+'" y="'+(yy+4)+'" text-anchor="end">'+(n>=1000?n/1000+"k":int(n))+'</text>');
  }
  const stride=w>=860?1:w>=590?2:w>=420?3:w>=300?5:10;
  for(let day=1;day<=last;day++){
    if(day===1||day===last||(day%stride===0 && (last-day>=stride*.65) && (day-1>=stride*.65)))
      svg.push('<text x="'+x(day)+'" y="'+(h-6)+'" text-anchor="middle">'+day+'</text>');
  }
  // Annotate each trace at its last actual day. Space adjacent end labels vertically.
  const ends=keys.map(key=>{
    const day=Math.max(...Object.keys(series[key]).map(Number)),n=series[key][day];
    return {key,day,n,py:y(n),label:y(n)};
  }).sort((a,b)=>a.py-b.py);
  if(ends.length===2 && ends[1].label-ends[0].label<34){
    const mid=Math.min(bottom-17,Math.max(top+17,(ends[0].label+ends[1].label)/2));
    ends[0].label=mid-17;
    ends[1].label=mid+17;
  }
  for(const key of keys){
    const late=key===months[1],accent=late||keys.length===1,shade=late?"newer":"older";
    const color=late?"var(--teal)":"var(--blue)",rows=series[key];
    const end=ends.find(point=>point.key===key);
    let trace="",marks="";
    for(let day=1;day<=last;day++){
      if(rows[day]===undefined) continue;
      const px=x(day),py=y(rows[day]);
      trace+=(rows[day-1]===undefined?"M":"L")+px+" "+py;
      if(w>=760 || day===end.day){
        const r=day===end.day?3.6:1.85;
        marks+=late?'<circle cx="'+px+'" cy="'+py+'" r="'+r+'" fill="'+color+'"/>':
          '<rect x="'+(px-r)+'" y="'+(py-r)+'" width="'+(2*r)+'" height="'+(2*r)+'" rx=".8" fill="'+color+'"/>';
      }
    }
    const lineStyle=accent?'stroke-width="2.75"':'stroke-width="1.9" stroke-dasharray="6 5"';
    svg.push('<path class="signal" d="'+trace+'" fill="none" stroke="'+color+'" '+lineStyle+' stroke-linecap="round" stroke-linejoin="round"/>'+marks);
    const tx=right+(w>420?15:8);
    if(end.day!==last||end.label!==end.py){
      svg.push('<line x1="'+x(end.day)+'" x2="'+(tx-3)+'" y1="'+end.py+'" y2="'+end.label+'" stroke="'+color+'"/>');
    }
    svg.push('<text class="end-month '+shade+'" x="'+tx+'" y="'+(end.label-2)+'">'+dateName(key,end.day)+'</text>');
    svg.push('<text class="end-value '+shade+'" x="'+tx+'" y="'+(end.label+13)+'">'+int(end.n)+'</text>');
    if(accent && w>=535){
      const [day,n]=Object.entries(rows).sort((a,b)=>b[1]-a[1])[0],px=x(day),py=y(n);
      const dir=px>right-200?-1:1,ax=px+dir*13;
      svg.push('<polyline points="'+px+','+py+' '+px+','+(py-7)+' '+ax+','+(py-19)+'" stroke="'+color+'" fill="none"/>');
      svg.push('<text class="annotation peak-label" text-anchor="'+(dir===1?'start':'end')+'" x="'+(ax+4*dir)+'" y="'+(py-15)+'">Peak · '+dateName(key,day)+' · '+int(n)+'</text>');
    }
  }
  chart.innerHTML=svg.join("")+'<g id="marker"></g>';
  markDay(selectedDay,false);
}

function markDay(day,manual=true){
  const {last,x,y,top,bottom}=axis;
  selectedDay=Math.max(1,Math.min(last,day));
  if(manual) userDay=selectedDay;
  const px=x(selectedDay),detail=[];
  let hit='<line x1="'+px+'" x2="'+px+'" y1="'+top+'" y2="'+bottom+'" stroke="#527287" stroke-dasharray="4 3"/>';
  $("dateIndex").textContent="Day "+selectedDay;
  $("prevDay").disabled=selectedDay===1;
  $("nextDay").disabled=selectedDay===last;
  $("dailyFocus").replaceChildren();
  for(const k of selected()){
    const n=series[k][selectedDay],label=n===undefined?"No data":int(n);
    const month=monthName(k).split(" ")[0];
    const date=month+" "+selectedDay;
    keyLabel($("dailyFocus"),k,date,label);
    detail.push(date+", "+k.slice(0,4)+", "+label+(n===undefined?"":" starts"));
    if(n!==undefined) hit+='<circle cx="'+px+'" cy="'+y(n)+'" r="5.5" fill="'+(k===months[1]?"var(--teal)":"var(--blue)")+'" stroke="white" stroke-width="2"/>';
  }
  $("marker").innerHTML=hit;
  $("chart").setAttribute("aria-valuenow",selectedDay);
  $("chart").setAttribute("aria-valuetext",detail.join(". "));
  for(const name of ["prevDay","nextDay"]){
    const label=name==="prevDay"?"Previous day":"Next day";
    $(name).setAttribute("aria-label",label+". Showing "+detail.join(". "));
  }
}

function point(event){
  const box=$("chart").getBoundingClientRect();
  if(!box.width) return;
  const px=(event.clientX-box.left)*axis.w/box.width;
  const d=1+Math.round((px-axis.left)*(axis.last-1)/(axis.right-axis.left));
  if(d!==selectedDay||event.type==="pointerdown"||event.buttons===1)
    markDay(d,event.type==="pointerdown"||event.buttons===1);
}
$("prevDay").addEventListener("click",()=>markDay(selectedDay-1));
$("nextDay").addEventListener("click",()=>markDay(selectedDay+1));
$("chart").addEventListener("pointermove",point);
$("chart").addEventListener("pointerdown",point);
$("chart").addEventListener("pointerleave",()=>{
  if(userDay!==null && selectedDay!==userDay) markDay(userDay,false);
});
$("chart").addEventListener("keydown",event=>{
  const jump={ArrowLeft:selectedDay-1,ArrowRight:selectedDay+1,ArrowUp:selectedDay+1,ArrowDown:selectedDay-1,Home:1,End:axis.last};
  if(event.key in jump){event.preventDefault();markDay(jump[event.key]);}
});

// Interpolate the same four stops used by the visible heat scale.
function intensity(t){
  const stops=[[237,245,245],[131,208,189],[26,148,135],[0,78,76]];
  const index=Math.min(2,Math.floor(3*t)),amount=3*t-index;
  return "rgb("+stops[index].map((v,i)=>Math.round(v+(stops[index+1][i]-v)*amount)).join(",")+")";
}
function renderGrid(){
  const grid=$("grid"),values=views[active].hours,maximum=Math.max(...values);
  grid.replaceChildren();
  const top=add("tr",add("thead",grid));
  add("th",top,"");
  for(let h=0;h<24;h++) add("th",top,h%2===0?String(h).padStart(2,"0"):"").scope="col";
  const body=add("tbody",grid);
  days.forEach((day,d)=>{
    const tr=add("tr",body);
    add("th",tr,day).scope="row";
    for(let h=0;h<24;h++){
      const i=24*d+h,n=values[i],cell=add("td",tr);
      cell.style.backgroundColor=intensity(n/Math.max(1,maximum));
      cell.dataset.i=i;
      add("span",cell,clock(h)+" · "+int(n)+" starts");
    }
  });
  $("maxHour").textContent=int(maximum);
  markCell(userHour??peakAt(values),false);
}
function markCell(i,manual=true){
  if(manual) userHour=i;
  focusHour=i;
  const cells=$("grid").querySelectorAll("td");
  $("grid").querySelector(".chosen")?.classList.remove("chosen");
  cells[i].classList.add("chosen");
  $("cell").replaceChildren();
  add("b",$("cell"),days[Math.floor(i/24)]+" "+clock(i%24)+" · "+int(views[active].hours[i])+" starts");
}
function hoverCell(event){
  const cell=event.target.closest("td");
  if(cell && (Number(cell.dataset.i)!==focusHour||event.type==="click")) markCell(Number(cell.dataset.i),event.type==="click");
}
$("grid").addEventListener("pointerover",hoverCell);
$("grid").addEventListener("pointerleave",()=>{
  if(userHour!==null && userHour!==focusHour) markCell(userHour,false);
});
$("grid").addEventListener("click",hoverCell);
$("grid").addEventListener("keydown",event=>{
  const h=focusHour%24;
  const move={ArrowLeft:h?-1:0,ArrowRight:h<23?1:0,ArrowUp:-24,ArrowDown:24,Home:-h,End:23-h};
  if(event.key in move){
    event.preventDefault();
    const next=focusHour+move[event.key];
    if(next>=0 && next<168) markCell(next);
  }
});
$("prevHour").addEventListener("click",()=>markCell((focusHour+167)%168));
$("nextHour").addEventListener("click",()=>markCell((focusHour+1)%168));

function showDailyTable(){
  const keys=selected(),header=["Day",...keys.map(k=>monthName(k,true))];
  const csv=[header.join(",")];
  const head=$("dayHead"),body=$("dayRows"),foot=$("dayFoot");
  head.replaceChildren();body.replaceChildren();foot.replaceChildren();
  const row=add("tr",head);
  for(const name of header) add("th",row,name).scope="col";
  for(let day=1;day<=axis.last;day++){
    const tr=add("tr",body);
    add("th",tr,day).scope="row";
    const values=keys.map(key=>series[key][day]);
    for(const count of values) add("td",tr,count===undefined?"—":int(count));
    csv.push([day,...values].join(","));
    if(day===selectedDay) tr.className="selected";
  }
  const totals=add("tr",foot);
  add("th",totals,"Total").scope="row";
  for(const key of keys) add("td",totals,int(views[key].count));
  const link=$("exportDaily");
  link.download="bike-share-"+document.body.className+"-starts-"+keys.join("_")+".csv";
  link.href="data:text/csv;charset=utf-8,"+encodeURIComponent(csv.join("\r\n")+"\r\n");
  $("tableIntro").textContent="Valid trips by start date in New York time.";
  $("dailyTable").showModal();
  const scroll=$("dailyTable").querySelector(".scroll");
  const selectedRow=body.querySelector(".selected");
  if(selectedRow) scroll.scrollTop=selectedRow.getBoundingClientRect().top-scroll.getBoundingClientRect().top
    +scroll.scrollTop-(scroll.clientHeight-selectedRow.offsetHeight)/2;
}
$("openTable").addEventListener("click",showDailyTable);
$("closeTable").addEventListener("click",()=>$("dailyTable").close());
$("dailyTable").addEventListener("close",()=>$("openTable").focus({preventScroll:true}));
$("dailyTable").addEventListener("click",event=>{
  if(event.target!==$("dailyTable")) return;
  const box=event.target.getBoundingClientRect();
  if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)
    event.target.close();
});

function renderStations(){
  const rows=views[active].stations[$("order").value];
  const high=Math.max(1,...rows.map(row=>Math.abs(row[3])));
  $("rows").replaceChildren();
  for(const [name,starts,ends,net] of rows){
    const tr=add("tr",$("rows"));
    add("th",tr,name).scope="row";
    add("td",tr,int(starts)).dataset.label="Starts";
    add("td",tr,int(ends)).dataset.label="Ends";
    const flow=add("td",tr);
    flow.dataset.label="Net flow";
    const balance=add("span",flow);
    balance.className=net<0?"net inflow":"net";
    balance.style.setProperty("--length",48*Math.abs(net)/high+"%");
    balance.style.setProperty("--shade",net>0?"var(--loss)":net<0?"var(--teal)":"var(--muted)");
    const bar=add("span",balance);
    bar.className="flow";
    bar.setAttribute("aria-hidden","true");
    add("b",balance,(net>0?"+":"")+int(net));
  }
}
$("order").addEventListener("change",renderStations);
function refresh(key){
  active=key;
  for(const button of $("periods").children) button.setAttribute("aria-pressed",button.dataset.key===active);
  const ref=series[selected().at(-1)];
  selectedDay=userDay??Number(Object.keys(ref).sort((a,b)=>ref[b]-ref[a])[0]);
  updateMetrics();drawChart();renderGrid();renderStations();
}
for(const key of ["all",...months]){
  const button=add("button",$("periods"),key==="all"?"Both months":monthName(key));
  button.type="button";
  button.dataset.key=key;
  button.addEventListener("click",()=>refresh(key));
}
refresh("all");
new ResizeObserver(drawChart).observe($("chart"));
</script>
</body>
</html>
"""
