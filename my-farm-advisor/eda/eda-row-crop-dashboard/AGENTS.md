# Local instructions — eda-row-crop-dashboard

Scope: this folder only. A runnable workflow inside `my-farm-advisor/` that
inherits the parent skill and root policy.

## Layout

```
src/build_dashboard.py          CLI: --list, or build the dashboard for one grower
src/lib/dashboard_data.py       find a grower's fields; load boundaries, CDL, weather, SSURGO, Sentinel NDVI
src/lib/dashboard_metrics.py    season weather, Soil Health Score, NDVI vs peers, Field Intelligence Score, findings
src/lib/dashboard_figures.py    Plotly figures (map, NDVI, weather, soil, rotation)
src/lib/dashboard_page.py       single-file HTML page and the dashboard_info.md write-up
src/tests/make_demo_runtime.py  SYNTHETIC multi-field runtime for a smoke test only
requirements.txt                plotly (the only extra beyond the data-pipeline venv)
```

Docs: `README.md` (run, inputs, outputs, metrics, limits) and `GUIDE.md`
(how to read the dashboard and where to change things).

## Runtime contract

- Read only from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` and its children.
- Write only to `data-pipeline/eda/row-crop-dashboard/<grower>/`, to `--out`,
  or to the folder passed with `--copy-to`.
- Run with the runtime venv plus `plotly`. No downloads at build time.
- Do not commit the inline (~5 MB) HTML or raw tables to the repo; `--copy-to`
  writes only the small review files.

## Rules (do not regress)

- Work at grower level: every field under `growers/<g>/farms/*/fields/`.
- The crop comes from the CDL year tables, never the boundary file.
- NDVI uses only Sentinel-2 scenes with ≥ 50 % clear field pixels, May–Sep.
- Fields are compared on NDVI only against peers with the same crop and year.
- Acres are computed in EPSG:5070 (equal-area), never in degrees.
- Every weight and threshold lives in `dashboard_metrics.py` and is written to
  `findings.json`; findings text is generated from the numbers, never typed.
- Never word a correlation as a cause.
- Dashboards built from `src/tests/make_demo_runtime.py` are synthetic and
  never go in a report or submission.
