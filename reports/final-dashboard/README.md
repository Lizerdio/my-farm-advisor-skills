# Final project — Row Crop Intelligence dashboard

Review copies for the ELVTR final project. The reusable skill is
[`my-farm-advisor/eda/eda-row-crop-dashboard/`](../../my-farm-advisor/eda/eda-row-crop-dashboard/README.md);
this folder only holds the small files copied from one run.

| File | What it is |
|---|---|
| `<grower>_dashboard.html` | the dashboard (loads Plotly from the web; the full offline file stays in the runtime) |
| `dashboard_info.md` | supplementary dashboard info: overview, datasets, dashboard explanation, interpretation |
| `findings.json` | generated findings, correlations, thresholds and weights |
| `fields.csv` | one row per field with every score |
| `AI_USAGE.md` | how AI tools were used |

Filled by:

```bash
"$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python" \
  my-farm-advisor/eda/eda-row-crop-dashboard/src/build_dashboard.py \
  --grower <grower> --copy-to reports/final-dashboard
```
