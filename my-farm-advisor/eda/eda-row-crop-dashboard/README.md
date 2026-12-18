# eda-row-crop-dashboard — Row Crop Intelligence dashboard

A reusable my-farm-advisor skill that builds one interactive dashboard for a
whole **grower**: every field under `growers/<grower>/farms/*/fields/`. It
joins the layers the data pipeline already produced — field boundaries, USDA
CDL crops, NASA POWER weather, NRCS SSURGO soil and Sentinel-2 NDVI — scores
each field, and writes a single HTML file you can open in any browser.

Built for the ELVTR Agricultural Data Analytics final project. It reuses the
CDL and weather handling from
[`eda-boundary-crop-weather`](../eda-boundary-crop-weather/README.md)
(Assignment 2) and the Sentinel NDVI scene rules from
[`eda-field-season-storyline`](../eda-field-season-storyline/README.md)
(Assignment 3).

## What the dashboard shows

| Section | Content | Brief requirement |
|---|---|---|
| Summary | KPI cards: fields, acres, average peak NDVI, season rainfall, average Soil Health Score, fields at risk; generated key findings | KPI section, narrative |
| Field map | Field polygons on a basemap, colour layer chosen from a menu (Field Intelligence Score, Soil Health Score, NDVI vs peers, within-field NDVI spread, organic matter, water storage); sequential layers use Viridis, NDVI vs peers uses red–tan–blue; hover a field to see its rank | geospatial map |
| Crop health | Soil-vs-NDVI quadrant chart; season NDVI curves with a year selector; peak NDVI heatmap by field and season; Spearman table of soil variables linked to NDVI vs peers | exploratory charts, crop health |
| Weather | May–Sep rainfall, GDD, hot days, longest dry spell per season; monthly rainfall against the average | weather/climate |
| Soil | Soil Health Score per field split into the points each property adds | soil health metric |
| Crop history | CDL rotation heatmap | exploratory |
| Field table | rank, scores, status and a suggested action per field | decision support |
| Methods | every weight, threshold and data gap | reproducibility |

## Run it

Use the data-pipeline venv (it already has pandas, geopandas, rasterio,
scipy) and add Plotly once:

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"
$PY -m pip install -r my-farm-advisor/eda/eda-row-crop-dashboard/requirements.txt

S=my-farm-advisor/eda/eda-row-crop-dashboard/src/build_dashboard.py
$PY $S --list                                  # growers and which layers each field has
$PY $S --grower ia-story-grower                # build the dashboard
$PY $S --grower ia-story-grower --copy-to reports/final-dashboard   # plus small review copies for the repo
```

Options: `--years 2021-2023` limits the NDVI and weather seasons, `--no-ndvi` skips the
satellite step (fast check), `--out DIR` writes somewhere else, and
`--plotlyjs cdn` makes a small HTML that loads Plotly from the web instead of
embedding it.

If `--list` shows `sentinel 0` (or `soil 0`) for most fields, run the
pipeline's satellite (or soil) step for that grower first; the dashboard still
builds, but those sections show the gap.

## Inputs (read-only, all under `data-pipeline/growers/<grower>/farms/<farm>/`)

| Layer | File |
|---|---|
| Boundaries | `boundary/field_boundaries.geojson` (or `fields/<field>/boundary/field_boundary.geojson`) |
| field_id ↔ slug | `manifests/field-inventory.csv` |
| Crop (CDL) | `derived/tables/*_<year>_cdl.csv` — dominant crop by pixel share |
| Weather | `fields/<field>/weather/daily_weather.csv` (NASA POWER: T2M, T2M_MAX, T2M_MIN, PRECTOTCORR); falls back to `derived/tables/*_weather_*.csv` |
| Soil | `fields/<field>/soil/ssurgo_full.csv` (falls back to the farm `*_full_ssurgo.csv`, then `ssurgo_summary.csv`) |
| NDVI | `fields/<field>/satellite/sentinel/manifest.json` and the `*_ndvi.tif` scenes it lists |

Nothing is downloaded at build time. The Esri World Light Gray Base basemap tiles
on the map load in the browser when the page is opened (needs internet; the field
polygons still draw without them). Tiles © Esri — Esri, HERE, Garmin, © OpenStreetMap contributors.

## Outputs — where to look in the runtime

`data-pipeline/eda/row-crop-dashboard/<grower>/`

| File | What it is |
|---|---|
| `<grower>_dashboard.html` | the dashboard; open in a browser (works offline, ~5 MB) |
| `dashboard_info.md` | supplementary write-up (overview, datasets, dashboard, interpretation) filled with this run's numbers; add your AI-usage section |
| `findings.json` | generated findings, correlations, every threshold and weight, input files, data gaps |
| `tables/fields.csv` | one row per field: acres, soil properties, Soil Health Score and parts, NDVI, weather means, scores, status, action |
| `tables/field_year.csv` | one row per field-season: CDL crop, season weather, peak NDVI, NDVI vs peers |
| `tables/grower_year.csv` | grower-wide season weather and mean peak NDVI |
| `tables/ndvi_scenes.csv` | per-scene field-mean NDVI with clear-pixel share |
| `tables/fields_scored.geojson` | boundaries with all scores, for QGIS |

## Metrics

**Season weather** (May 1 – Sep 30, per field, then averaged over the grower):
total rain; GDD base 10 °C with Tmax capped at 30 °C and Tmin floored at
10 °C; hot days (Tmax ≥ 32 °C); longest dry spell (consecutive days < 1 mm);
heavy-rain days (≥ 25 mm).

**Soil Health Score (0–100)** from SSURGO horizons. Organic matter, pH and
CEC are thickness-weighted over 0–30 cm; available water storage (AWS) is
`awc_r × horizon thickness` summed over 0–100 cm; components are weighted by
`comppct_r`; drainage is the largest component's class. Each property is
scaled 0–1, then weighted:

| Part | Weight | Scale |
|---|---|---|
| Organic matter | 30 % | 1 % → 0, 5 % → 1 |
| Available water storage | 25 % | 8 cm → 0, 22 cm → 1 |
| pH | 15 % | 1 inside 6.0–7.0, 0 at one unit outside |
| Drainage class | 15 % | well 1.0, moderately well 0.9, somewhat poorly 0.7, somewhat excessively 0.6, poorly 0.5, very poorly / excessively 0.4 |
| CEC | 15 % | 5 → 0, 25 cmol(+)/kg → 1 |

Missing parts are dropped and the weights rescaled. The weakest part under
0.6 is reported as the field's main soil limit.

**NDVI.** Field-mean NDVI per Sentinel-2 scene, using scenes with at least
50 % clear field pixels. Peak NDVI is the highest clear May–Sep scene; the
P90–P10 spread at that scene measures how uneven the canopy is. **NDVI vs
peers** is a field's peak minus the grower median for the same crop in the
same year (all-crop median when only one field grew that crop), averaged over
seasons.

**Field Intelligence Score (0–100)** = 50 % Soil Health Score + 50 % the
field's NDVI-vs-peers percentile within the grower. **Status**: Strong (NDVI
≥ peers, soil ≥ grower median), Outperforming its soil, Underperforming for
its soil, At risk (both below).

## Test without real data

```bash
$PY my-farm-advisor/eda/eda-row-crop-dashboard/src/tests/make_demo_runtime.py /tmp/dashboard-demo
$PY $S --data-root /tmp/dashboard-demo --grower demo-grower
```

The demo runtime is made up. Never submit or quote a dashboard built from it.

## Limits

- NASA POWER is a ~50 km model grid, not a station; nearby fields share the
  same weather, so weather explains differences between years more than
  between fields.
- Cloud gaps can hide the true NDVI peak; scenes under 50 % clear are left out.
- CDL is a classification with errors at field edges.
- SSURGO rows carry no area share of each map unit within the field, so map
  units are weighted equally.
- Scores rank fields within one grower; they are not agronomic thresholds.
  Confirm with soil tests and scouting.
- When all at-risk fields share one boundary source, the dashboard compares
  their average acres with the other fields and warns that those boundaries may
  include non-crop area (farmstead, trees, grass waterways) that lowers
  field-mean NDVI, so check those boundaries before acting.
- Among fields that are not at risk, the dashboard reports the NDVI-vs-peers
  range; when it is narrow their ranks are close, so small rank differences
  should not drive decisions.
