"""Assemble the single-file HTML dashboard and its Markdown companion."""
from __future__ import annotations

import datetime as dt
import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.offline

from . import dashboard_figures as figs
from .dashboard_data import Integrated
from .dashboard_metrics import DRAINAGE_SCORES, SOIL_WEIGHTS, at_risk_boundary_caveat, settings

CSS = """
:root{--text:#191919;--text2:#666;--line:#e6e6e6;--panel:#f7f7f5;--accent:#1b64be}
*{box-sizing:border-box}body{margin:0;font-family:Inter,-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
color:var(--text);background:#fff;line-height:1.5}
header{padding:28px 40px 16px;border-bottom:1px solid var(--line)}
header h1{margin:0;font-size:26px}header p{margin:4px 0 0;color:var(--text2)}
nav{position:sticky;top:0;background:#fff;border-bottom:1px solid var(--line);padding:8px 40px;z-index:5;
display:flex;gap:18px;flex-wrap:wrap;font-size:14px}nav a{color:var(--accent);text-decoration:none}
main{padding:0 40px 60px;max-width:1400px}
section{padding-top:28px}h2{font-size:20px;margin:0 0 4px}h3{font-size:15px;margin:18px 0 2px}
.lead{color:var(--text2);margin:0 0 10px;max-width:900px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:20px}
.kpi{background:var(--panel);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:28px;font-weight:600}.kpi .l{color:var(--text2);font-size:13px}
.kpi .s{color:var(--text2);font-size:12px}
.findings{background:var(--panel);border-radius:10px;padding:14px 22px;margin-top:6px}
.findings li{margin:6px 0}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:20px}@media(max-width:1000px){.grid2{grid-template-columns:1fr}}
.note{font-size:13px;color:var(--text2);margin:4px 0 0}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--text2);font-weight:600;position:sticky;top:40px;background:#fff}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;color:#191919;white-space:nowrap}
.tablewrap{max-height:560px;overflow:auto;border:1px solid var(--line);border-radius:8px}
code{background:var(--panel);padding:1px 4px;border-radius:4px;font-size:12px}
"""

AI_USAGE_BODY = """I used two AI tools for this project and checked their work at each step.

- **Claude (Anthropic), in a chat.** Helped me plan the dashboard and drafted the `eda-row-crop-dashboard` skill as a patch: the data loaders, the Soil Health Score and Field Intelligence Score, the Plotly charts and the HTML page, building on my Assignment 2 and 3 skills. It also reviewed each result and screenshot I sent and wrote the instructions I gave to OpenCode.
- **OpenCode (AI coding agent in my Coder workspace).** Applied the patch on a new branch, installed Plotly, downloaded the missing SSURGO soil and Sentinel-2 scenes for the 7 newer fields, built the dashboard, fixed errors, and tested the page in a headless browser.
- **Plan, then approve.** Every change started as a plan that I read and approved before OpenCode ran it. Nothing was committed or pushed until I approved it.

**What I checked and changed after review**
- Data coverage: the first check showed only 3 of 10 fields had soil and satellite data, so I had the missing layers downloaded before building.
- Correlations: the first version said hot days were the variable most linked to NDVI. All fields share the same NASA POWER weather and there were only 3 seasons, so that was really 3 data points. I changed it to compare soil properties with each field's NDVI vs peers (one point per field, n = 10) and labelled it as a hint, not a cause.
- Years: I made the weather cards and charts use the same 2021–2023 seasons as the NDVI.
- Map: when I opened the downloaded file in Chrome the map was blank, then showed blocked OpenStreetMap tiles. OpenCode found that Chrome blocks the map's background worker on file:// pages and that OpenStreetMap blocks tile requests from files; it fixed the worker, switched to Esri tiles, and tested with a pixel check. I then asked for outlines, a colour-blind-safe Viridis scale and centroid dots because the fields were hard to see.
- I opened the final dashboard myself, checked every section, and compared the results with what I know about the area (2023 was the driest season, and drainage is the most common soil limit in Story County).

I understand the methods and the outputs I am submitting."""

STATUS_ICON = {"Strong": "●", "Outperforming its soil": "◆", "Underperforming for its soil": "■",
               "At risk": "✕", "Soil only (no NDVI)": "○", "NDVI only (no soil)": "○", "No data": "○"}

# Chrome blocks module Web Workers created from blob: URLs on file:// pages.
# Plotly's bundled MapLibre starts its worker that way, so fields never render in a
# downloaded HTML file unless we fall back to a classic worker from the same source.
MAP_WORKER_PATCH = r"""<script>
(() => {
  if (location.protocol !== "file:" || window.__fileBlobModuleWorkerPatch) return;
  window.__fileBlobModuleWorkerPatch = true;
  const OrigWorker = window.Worker;
  function readBlob(url) {
    const xhr = new XMLHttpRequest();
    xhr.open("GET", url, false);
    xhr.send();
    return (xhr.status === 200 || xhr.status === 0) ? xhr.responseText : null;
  }
  function PatchedWorker(url, opts) {
    if (opts && opts.type === "module" && typeof url === "string" && url.startsWith("blob:")) {
      try {
        let src = readBlob(url);
        if (src !== null) {
          // MapLibre wraps its worker as import "blob:..." when the URL is
          // cross-origin (every blob: URL on a file:// page); unwrap it.
          for (let depth = 0; depth < 5; depth++) {
            const m = src.match(/^\s*import\s+["']([^"']+)["']\s*;?\s*$/);
            if (!m) break;
            const inner = readBlob(m[1]);
            if (inner === null) break;
            src = inner;
          }
          // Remove the ESM export and start a classic worker.
          src = src.replace(/export\s*\{[^{}]*\}\s*;?/g, "");
          const classicUrl = URL.createObjectURL(new Blob([src], { type: "text/javascript" }));
          const worker = new OrigWorker(classicUrl);
          setTimeout(() => URL.revokeObjectURL(classicUrl), 30000);
          return worker;
        }
      } catch (err) {
        console.warn("Map worker classic fallback failed; trying module worker", err);
      }
    }
    return opts === undefined ? new OrigWorker(url) : new OrigWorker(url, opts);
  }
  PatchedWorker.prototype = OrigWorker.prototype;
  window.Worker = PatchedWorker;
})();
</script>"""


def _fig_html(fig: go.Figure) -> str:
    return fig.to_html(full_html=False, include_plotlyjs=False,
                       config={"displaylogo": False, "responsive": True})


def _fmt(v, f="{:.0f}", dash="–"):
    return dash if v is None or (isinstance(v, float) and np.isnan(v)) or pd.isna(v) else f.format(v)


def analysis_years(t: dict) -> list[int]:
    """Seasons that have a CDL crop or NDVI (weather-only years are context)."""
    fy = t["field_year"]
    keep = fy[(fy["crop_group"] != "No CDL") | fy["peak_ndvi"].notna()]
    return sorted(keep["year"].dropna().unique().astype(int))


def _span(years) -> str:
    ys = sorted({int(y) for y in years if pd.notna(y)})
    if not ys:
        return "–"
    return f"{ys[0]}–{ys[-1]}" if ys[-1] != ys[0] else f"{ys[0]}"


def _periods(data: Integrated, t: dict) -> dict:
    """Crop-history, NDVI and weather year spans shown in the page header."""
    years = analysis_years(t)
    crop_years = (sorted(data.cdl["year"].dropna().astype(int).unique())
                  if len(data.cdl) and "year" in data.cdl else years)
    weather_years = (sorted(t["grower_year"]["year"].dropna().astype(int).unique())
                     if len(t["grower_year"]) else [])
    ndvi_years = sorted(t["field_year"].dropna(subset=["peak_ndvi"])["year"]
                        .dropna().astype(int).unique())
    nw_years = sorted(set(weather_years) | set(ndvi_years))
    return {"crop_span": _span(crop_years), "weather_years": weather_years,
            "weather_span": _span(weather_years), "ndvi_weather_span": _span(nw_years)}


def kpis(data: Integrated, t: dict) -> list[tuple[str, str, str]]:
    f, fy, gy = t["fields"], t["field_year"], t["grower_year"]
    out = [(f"{len(f)}", "Fields", f"{f['farm_slug'].nunique()} farm(s)"),
           (f"{f['acres'].sum():,.0f}", "Total acres", f"median field {f['acres'].median():.0f} ac")]
    nd = fy.dropna(subset=["peak_ndvi"])
    if len(nd):
        y = int(nd["year"].max())
        out.append((f"{nd[nd['year'] == y]['peak_ndvi'].mean():.2f}", f"Average peak NDVI, {y}",
                    f"{nd[nd['year'] == y]['field_id'].nunique()} fields with clear scenes"))
    else:
        out.append(("–", "Average peak NDVI", "no Sentinel scenes found"))
    if len(gy) and gy["season_rain_mm"].notna().any():
        full = gy[gy["complete"]] if "complete" in gy else gy
        if len(full):
            last = full.iloc[-1]
            out.append((f"{last['season_rain_mm']:.0f} mm", f"May–Sep rain, {int(last['year'])}",
                        f"{full['season_rain_mm'].mean():.0f} mm average {int(full['year'].min())}–{int(full['year'].max())}"))
    s = f["soil_health_score"].dropna()
    out.append((_fmt(s.mean()), "Average Soil Health Score", f"range {_fmt(s.min())}–{_fmt(s.max())} of 100"))
    risk = int((f["field_status"] == "At risk").sum())
    under = int((f["field_status"] == "Underperforming for its soil").sum())
    out.append((f"{risk}", "Fields at risk", f"{under} more underperforming for their soil"))
    return out


def field_table(f: pd.DataFrame) -> str:
    cols = ["Rank", "Field", "Acres", "Latest crop", "Rotation", "Soil score", "Main soil limit",
            "Drainage", "Peak NDVI (mean)", "NDVI vs peers", "Score", "Status", "Suggested action"]
    rows = []
    for r in f.itertuples():
        color = figs.STATUS_COLORS.get(r.field_status, "#cfcfcf")
        status = (f'<span class="badge" style="background:{color}33;border:1px solid {color}">'
                  f'{STATUS_ICON.get(r.field_status, "")} {html.escape(str(r.field_status))}</span>')
        rows.append("<tr>" + "".join([
            f'<td class="num">{r.rank}</td>', f"<td>{html.escape(r.field_slug)}</td>",
            f'<td class="num">{_fmt(r.acres, "{:.1f}")}</td>',
            f"<td>{html.escape(str(getattr(r, 'latest_crop', '–') or '–'))}</td>",
            f"<td>{html.escape(str(getattr(r, 'rotation', '–') or '–'))}</td>",
            f'<td class="num">{_fmt(r.soil_health_score)}</td>',
            f"<td>{html.escape(str(r.soil_main_limit) if isinstance(r.soil_main_limit, str) else '–')}</td>",
            f"<td>{html.escape(str(r.drainage_class) if isinstance(r.drainage_class, str) else '–')}</td>",
            f'<td class="num">{_fmt(r.mean_peak_ndvi, "{:.2f}")}</td>',
            f'<td class="num">{_fmt(r.ndvi_vs_peers, "{:+.3f}")}</td>',
            f'<td class="num"><b>{_fmt(r.field_intelligence_score)}</b></td>',
            f"<td>{status}</td>", f"<td>{html.escape(r.recommendation)}</td>"]) + "</tr>")
    head = "".join(f"<th>{c}</th>" for c in cols)
    return f'<div class="tablewrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _section_notes(t: dict, corr: pd.DataFrame) -> dict[str, str]:
    """Short generated interpretation lines placed under each section."""
    f, fy, gy = t["fields"], t["field_year"], t["grower_year"]
    notes = {}
    nd = fy.dropna(subset=["peak_ndvi"])
    if len(nd):
        by_crop = nd.groupby("crop_group")["peak_ndvi"].mean().sort_values(ascending=False)
        txt = ", ".join(f"{c} {v:.2f}" for c, v in by_crop.items())
        notes["ndvi"] = (f"Average peak NDVI by crop across all seasons: {txt}. Fields are compared with "
                         "peers growing the same crop in the same year, so a soybean field is not penalised "
                         "for not looking like corn.")
    if len(gy) >= 2 and "mean_peak_ndvi" in gy and gy["mean_peak_ndvi"].notna().sum() >= 2:
        g = gy.dropna(subset=["mean_peak_ndvi"])
        r = np.corrcoef(g["season_rain_mm"], g["mean_peak_ndvi"])[0, 1] if len(g) >= 3 else np.nan
        span = _span(g["year"])
        tail = (f" Year-to-year comparison across {len(g)} seasons ({span}): wetter seasons had "
                f"{'higher' if r > 0 else 'lower'} average peak NDVI (r = {r:+.2f}, only {len(g)} points, "
                "so treat as a hint).") if not np.isnan(r) else ""
        notes["weather"] = ("NASA POWER is a ~50 km grid, so nearby fields share almost the same weather; "
                            "differences here are mainly between years." + tail)
    s = f.dropna(subset=["soil_health_score"])
    if len(s):
        dr = s["drainage_class"].value_counts()
        notes["soil"] = (f"Dominant drainage classes: " + ", ".join(f"{k} ({v})" for k, v in dr.items())
                         + f". Organic matter (0–30 cm) ranges {s['om_pct'].min():.1f}–{s['om_pct'].max():.1f} %, "
                           f"available water storage {s['aws_cm'].min():.0f}–{s['aws_cm'].max():.0f} cm.")
    return notes


def build_html(data: Integrated, t: dict, corr: pd.DataFrame, findings: list[str],
               plotlyjs: str = "inline") -> str:
    f = t["fields"]
    notes = _section_notes(t, corr)
    js = (f"<script>{plotly.offline.get_plotlyjs()}</script>" if plotlyjs == "inline"
          else f'<script src="https://cdn.plot.ly/plotly-{plotly.offline.get_plotlyjs_version()}.min.js"></script>')
    kpi_html = "".join(f'<div class="kpi"><div class="v">{v}</div><div class="l">{l}</div>'
                       f'<div class="s">{s}</div></div>' for v, l, s in kpis(data, t))
    fnd = "".join(f"<li>{html.escape(x)}</li>" for x in findings)
    corr_html = ""
    if len(corr):
        n_fields = int(corr["n"].max())
        corr_html = (f"<h3>Soil variables linked to NDVI vs peers</h3><table><tr><th>Soil variable</th>"
                     f"<th>Spearman ρ</th><th>n fields</th></tr>" + \
            "".join(f"<tr><td>{html.escape(r.label)}</td><td class='num'>{r.rho:+.2f}</td><td class='num'>{r.n}</td></tr>"
                    for r in corr.itertuples()) + "</table>"
            f"<p class='note'>Rank correlation of each soil variable with NDVI vs peers (which already removes crop and year), "
            f"one point per field (n = {n_fields}). With only {n_fields} fields, treat this as a hint, not a cause; "
            "weather is excluded because nearby fields share it.</p>")
    sw = ", ".join(f"{k} {int(v * 100)} %" for k, v in SOIL_WEIGHTS.items())
    boundary_caveat = at_risk_boundary_caveat(f)
    boundary_limit = (f"<li><b>Boundary check</b>: {html.escape(boundary_caveat)}</li>"
                      if boundary_caveat else "")
    periods = _periods(data, t)
    weather_years = periods["weather_years"]
    season_count = len(weather_years)
    seasons_word = "season" if season_count == 1 else "seasons"
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    def note(k):
        return f'<p class="note">{html.escape(notes[k])}</p>' if k in notes else ""

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Row Crop Intelligence Dashboard · {html.escape(data.grower)}</title><style>{CSS}</style>{MAP_WORKER_PATCH}{js}</head><body>
<header><h1>Row Crop Intelligence Dashboard</h1>
<p>Grower <b>{html.escape(data.grower)}</b> · {len(f)} fields · NDVI and weather {periods['ndvi_weather_span']} · crop history {periods['crop_span']} · built {stamp} by the
<code>eda-row-crop-dashboard</code> skill from the my-farm-advisor data-pipeline runtime</p></header>
<nav><a href="#summary">Summary</a><a href="#map">Field map</a><a href="#health">Crop health</a>
<a href="#weather">Weather</a><a href="#soil">Soil</a><a href="#rotation">Crop history</a><a href="#table">Field table</a><a href="#methods">Methods</a></nav>
<main>
<section id="summary"><h2>Summary</h2><div class="kpis">{kpi_html}</div>
<h3>Key findings</h3><ul class="findings">{fnd}</ul></section>

<section id="map"><h2>Field map</h2><p class="lead">Each polygon is a field boundary from the pipeline.
Use the menu to colour fields by the Field Intelligence Score, Soil Health Score, NDVI against peers, canopy
evenness, organic matter or water storage. Hover a field to see its rank and scores (1 = strongest).</p>
{_fig_html(figs.field_map(data, f))}
<p class="note">Map shown in WGS84 (EPSG:4326) over Esri World Light Gray Base tiles (tiles need internet; the
field polygons do not). Tiles © Esri — Esri, HERE, Garmin, © OpenStreetMap contributors.
Acres are computed in CONUS Albers equal-area (EPSG:5070).</p></section>

<section id="health"><h2>Crop health (Sentinel-2 NDVI)</h2><p class="lead">Peak NDVI is the highest field-mean NDVI
among clear May–September scenes. Each field is compared with fields growing the same crop that year.</p>
<div class="grid2"><div><h3>Soil vs crop response: where to act</h3>{_fig_html(figs.quadrant(f))}
<p class="note">Top right: strong. Bottom left: at risk. Bottom right: good soil but weak crop, so look at
drainage tile, compaction, pests or stand. Marker size shows acres.</p></div>
<div><h3>Season NDVI curves</h3>{_fig_html(figs.ndvi_curves(data.ndvi_scenes, t['field_year'], f))}</div></div>
<h3>Peak NDVI by field and season</h3>{_fig_html(figs.ndvi_heatmap(t['field_year'], f))}{note('ndvi')}
{corr_html}</section>

<section id="weather"><h2>Weather and climate (NASA POWER) — {season_count} {seasons_word} ({periods['weather_span']})</h2><p class="lead">May 1 – September 30 season totals for {season_count} {seasons_word} ({periods['weather_span']}),
averaged over this grower's fields. Dotted lines are the average of complete seasons.</p>
{_fig_html(figs.weather_seasons(t['grower_year']))}
<h3>Monthly rainfall, April–October</h3>{_fig_html(figs.monthly_rain(t['monthly']))}{note('weather')}</section>

<section id="soil"><h2>Soil health (NRCS SSURGO)</h2><p class="lead">The Soil Health Score (0–100) combines
organic matter, available water storage, pH, drainage class and CEC. Bars show how many points each property adds.</p>
{_fig_html(figs.soil_scores(f))}{note('soil')}</section>

<section id="rotation"><h2>Crop history (USDA CDL)</h2><p class="lead">Dominant CDL crop in each field and year.</p>
{_fig_html(figs.rotation(data.cdl, f))}</section>

<section id="table"><h2>Field table and suggested actions</h2>{field_table(f)}</section>

<section id="methods"><h2>Methods and limits</h2><ul>
<li><b>Soil Health Score</b>: organic matter (0–30 cm, 1 %→0, 5 %→1), available water storage (0–100 cm, 8→22 cm),
pH (full marks 6.0–7.0, zero 1 unit outside), drainage class ({', '.join(f'{k} {v}' for k, v in DRAINAGE_SCORES.items())}),
CEC (5→25 cmol/kg). Weights: {sw}. Horizons are thickness-weighted and components weighted by their share;
map units are weighted equally because the SSURGO rows carry no area share. Missing parts are dropped and weights rescaled.</li>
<li><b>NDVI vs peers</b>: field peak NDVI minus the grower median for the same crop in the same year (all-crop median
when only one field grew that crop). Averaged over seasons.</li>
<li><b>Field Intelligence Score</b>: 50 % Soil Health Score + 50 % NDVI-vs-peers percentile within this grower.
Soil-only when a field has no clear scenes.</li>
<li><b>Status</b>: Strong (NDVI ≥ peers and soil ≥ median), Outperforming its soil, Underperforming for its soil,
At risk (both below).</li>
<li><b>Soil links</b>: Spearman rank correlation between each soil variable and NDVI vs peers, one point per field
(n = {len(f)}). With only {len(f)} fields it is a hint, not a cause; weather is excluded because nearby fields share it.</li>
<li><b>Limits</b>: NASA POWER is gridded model weather, not a station. Cloud gaps can hide the true NDVI peak.
CDL is a classification with errors at field edges. Scores rank fields within this grower and are not agronomic
thresholds; confirm with soil tests and scouting.</li>
{boundary_limit}
<li><b>Inputs read</b>: {', '.join(f'{k} ({len(set(v))} files)' for k, v in data.sources.items())}.
{('Gaps: ' + html.escape('; '.join(data.notes[:8])) + ('…' if len(data.notes) > 8 else '')) if data.notes else ''}</li>
</ul></section></main></body></html>"""


def _md_table(df: pd.DataFrame) -> str:
    """Plain Markdown table (no tabulate dependency)."""
    def cell(v):
        if isinstance(v, float):
            return "–" if np.isnan(v) else f"{v:.2f}"
        return str(v)
    head = "| " + " | ".join(df.columns) + " |"
    sep = "|" + "---|" * len(df.columns)
    body = ["| " + " | ".join(cell(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join([head, sep, *body])


def dashboard_info_md(data: Integrated, t: dict, corr: pd.DataFrame, findings: list[str],
                      out_rel: str) -> str:
    """Supplementary Dashboard Info draft, filled with this run's numbers."""
    f = t["fields"]
    periods = _periods(data, t)
    top = f.head(5)[["rank", "field_slug", "acres", "soil_health_score", "ndvi_vs_peers",
                     "field_intelligence_score", "field_status"]]
    lines = [
        f"# Row Crop Intelligence Dashboard — {data.grower}", "",
        "_Generated by the `eda-row-crop-dashboard` skill. Edit the wording, but keep the numbers "
        "as they came from the run._", "",
        "## Project overview", "",
        f"A decision-support dashboard for grower `{data.grower}`: {len(f)} fields, "
        f"{f['acres'].sum():,.0f} acres, NDVI and weather {periods['ndvi_weather_span']}, "
        f"crop history {periods['crop_span']}. "
        "It ranks fields by combining soil quality (NRCS SSURGO) with crop response (Sentinel-2 NDVI), "
        "puts both in the context of each season's weather (NASA POWER) and crop history (USDA CDL), "
        "and suggests where to look first.", "",
        "## Datasets", "",
        "| Layer | Source | Runtime input |", "|---|---|---|",
        "| Field boundaries | USDA Crop Sequence Boundaries / OpenStreetMap | `farms/<farm>/boundary/field_boundaries.geojson` |",
        "| Crop type | USDA NASS Cropland Data Layer | `farms/<farm>/derived/tables/*_<year>_cdl.csv` |",
        "| Weather | NASA POWER daily | `fields/<field>/weather/daily_weather.csv` |",
        "| Soil | NRCS SSURGO (Soil Data Access) | `fields/<field>/soil/ssurgo_full.csv` |",
        "| Vegetation | Sentinel-2 L2A NDVI scenes | `fields/<field>/satellite/sentinel/manifest.json` + `*_ndvi.tif` |",
        "", "All paths are under `data-pipeline/growers/" + data.grower + "/`.", "",
        "## Dashboard explanation", "",
        f"Open `{out_rel}/{data.grower}_dashboard.html` in a browser. Sections:", "",
        "1. **Summary** – KPI cards (fields, acres, average peak NDVI, season rainfall, average Soil Health Score, fields at risk) and generated key findings.",
        "2. **Field map** – field boundaries coloured by a chosen layer (menu): Field Intelligence Score, Soil Health Score, NDVI vs peers, within-field NDVI spread, organic matter, water storage; hover a field to see its rank.",
        "3. **Crop health** – soil-vs-NDVI quadrant chart (exploratory), season NDVI curves with a year selector, peak NDVI heatmap by field and season (exploratory), and soil variables correlated with NDVI vs peers.",
        f"4. **Weather** – {len(periods['weather_years'])} seasons ({periods['weather_span']}) of May–Sep rainfall, GDD, hot days and longest dry spell; monthly rainfall against the average.",
        "5. **Soil** – Soil Health Score per field with each property's contribution.",
        "6. **Crop history** – CDL rotation heatmap.",
        "7. **Field table** – rank, scores, status and a suggested action per field.", "",
        "### Metrics", "",
        "- **Soil Health Score (0–100)**: " + ", ".join(f"{k} {int(v*100)} %" for k, v in SOIL_WEIGHTS.items())
        + ". Organic matter, pH and CEC are thickness-weighted over 0–30 cm; available water storage is summed over 0–100 cm; drainage uses the largest component's class.",
        "- **NDVI vs peers**: field peak NDVI minus the grower median for the same crop and year, averaged over seasons.",
        "- **Field Intelligence Score**: 50 % Soil Health Score + 50 % NDVI-vs-peers percentile.",
        "- **Status**: Strong / Outperforming its soil / Underperforming for its soil / At risk, from the two parts above.", "",
        "## Analytical interpretation", "",
        *[f"- {x}" for x in findings], "",
        "### Top fields", "", _md_table(top) if len(top) else "_none_", "",
    ]
    if len(corr):
        n_fields = int(corr["n"].max())
        lines += ["### Soil variables linked to NDVI vs peers", "",
                  _md_table(corr[["label", "rho", "n"]].rename(columns={"label": "soil variable", "rho": "Spearman ρ", "n": "n fields"})),
                  "", f"Spearman rank correlation of each soil variable with NDVI vs peers (which already removes crop and year), "
                  f"one point per field (n = {n_fields}). With only {n_fields} fields, treat this as a hint, not a cause; "
                  "weather is excluded because nearby fields share it.", ""]
    lines += [
        "### Decisions this supports", "",
        "- Scout the **at-risk** and **underperforming** fields first; the table gives each one's main soil limit.",
        "- Use fields with high within-field NDVI spread as candidates for zone soil sampling and variable-rate seeding or fertility.",
        "- Plan drainage or water-management work where drainage or water storage is the main soil limit.", "",
        "### Limits", "",
        "- NASA POWER is gridded model weather; nearby fields share it, so weather explains differences between years more than between fields.",
        "- Cloud gaps can hide the true NDVI peak; CDL has errors at field edges; SSURGO map units are weighted equally within a field.",
        "- Scores rank fields within this grower only; confirm with soil tests and scouting.",
        *(["- " + at_risk_boundary_caveat(f)] if at_risk_boundary_caveat(f) else []), "",
        "## AI usage", "", AI_USAGE_BODY, "",
    ]
    if data.notes:
        lines += ["## Data gaps in this run", "", *[f"- {n}" for n in data.notes], ""]
    return "\n".join(lines)
