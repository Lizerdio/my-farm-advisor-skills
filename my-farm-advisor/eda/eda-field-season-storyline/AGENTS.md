# Local instructions — eda-field-season-storyline

Scope: this folder only. A runnable workflow inside `my-farm-advisor/` that
inherits the parent skill and root policy.

## Layout

```
src/run_storyline.py           CLI: --list, one field-year, or all years for a field
src/lib/storyline_inputs.py    find fields; load CDL crop, daily_weather.csv, Sentinel NDVI
src/lib/storyline_metrics.py   daily GDD/precip metrics, other-year reference, event rules, caption pick
src/lib/storyline_plot.py      the 4-panel aligned dashboard and the all-years overview
src/tests/make_demo_runtime.py SYNTHETIC runtime for a smoke test only
```

Docs: `README.md` (what it does, inputs, rerun, limits) and `GUIDE.md` (how to
read the image and where to change things).

## Runtime contract

- Read only from `${DATA_PIPELINE_DATA_ROOT}/data-pipeline` and its children.
- Write only to `data-pipeline/eda/field-season-storyline/<grower>/<field>/`,
  or to the folder passed with `--copy-to`.
- Run with the runtime venv. No downloads, no install step.

## Rules (do not regress)

- The crop comes from the CDL year table, never from the boundary file.
- NDVI is Sentinel-2 only and only scenes with ≥ 50 % clear field pixels are
  plotted as the line; left-out scenes stay visible as ✕ and in the CSV.
- All four panels share one date axis and one season window.
- Captions are generated from `Event` objects that carry the numbers; do not
  hand-write captions, and do not word a weather event as the cause of an NDVI
  change.
- Keep thresholds in `THRESHOLDS`; the events JSON records them with each run.
- Review each PNG by eye before quoting it: no clipped labels, no annotation on
  top of a legend, footer fully visible.
- Images from `src/tests/make_demo_runtime.py` are synthetic and never go in a
  report or submission.
