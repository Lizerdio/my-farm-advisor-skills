#!/usr/bin/env python3
"""Build the Row Crop Intelligence dashboard for one grower.

Reads only ``${DATA_PIPELINE_DATA_ROOT}/data-pipeline`` (boundaries, CDL,
NASA POWER weather, SSURGO soil, Sentinel-2 NDVI) and writes, under
``data-pipeline/eda/row-crop-dashboard/<grower>/``:

    <grower>_dashboard.html      single-file interactive dashboard (Plotly)
    dashboard_info.md            supplementary write-up, filled with this run's numbers
    findings.json                findings, correlations, every threshold and weight
    tables/fields.csv            one row per field: soil, NDVI, weather, scores, status
    tables/field_year.csv        one row per field-season
    tables/grower_year.csv       grower-wide season weather and NDVI
    tables/ndvi_scenes.csv       per-scene field-mean NDVI
    tables/fields_scored.geojson boundaries with scores, for GIS

Usage:
    export DATA_PIPELINE_DATA_ROOT=/abs/path/to/my-farm-advisor-runtime
    python build_dashboard.py --list
    python build_dashboard.py --grower ia-story-grower
    python build_dashboard.py --grower ia-story-grower --copy-to reports/final-dashboard
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from lib import dashboard_data as dd  # noqa: E402
from lib import dashboard_metrics as dm  # noqa: E402
from lib import dashboard_page as dp  # noqa: E402


def _args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-root", default=os.environ.get("DATA_PIPELINE_DATA_ROOT"),
                   help="runtime root that contains data-pipeline/ (default: $DATA_PIPELINE_DATA_ROOT)")
    p.add_argument("--grower", help="grower slug, e.g. ia-story-grower")
    p.add_argument("--list", action="store_true", help="list growers and what each has, then exit")
    p.add_argument("--years", help="limit NDVI and weather to these seasons, e.g. 2021-2023 or 2022,2023")
    p.add_argument("--no-ndvi", action="store_true", help="skip Sentinel NDVI (much faster)")
    p.add_argument("--out", help="output folder (default: data-pipeline/eda/row-crop-dashboard/<grower>)")
    p.add_argument("--plotlyjs", choices=["inline", "cdn"], default="inline",
                   help="inline = works offline (~5 MB file); cdn = small file that loads Plotly from the web")
    p.add_argument("--copy-to", help="also copy the small review files into this repo folder "
                                     "(CDN html, dashboard_info.md, findings.json, fields.csv)")
    return p.parse_args()


def _years(spec: str | None) -> set[int] | None:
    if not spec:
        return None
    out: set[int] = set()
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out |= set(range(int(a), int(b) + 1))
        elif part.strip():
            out.add(int(part))
    return out


def list_growers(base: Path) -> None:
    for g in dd.list_growers(base):
        refs = dd.list_fields(base, g)
        def has(rel):
            return sum((r.field_dir / rel).exists() for r in refs)
        print(f"{g}: {len(refs)} fields | weather {has('weather/daily_weather.csv')} | "
              f"soil {has('soil/ssurgo_full.csv')} | sentinel {has('satellite/sentinel/manifest.json')}")


def main() -> None:
    a = _args()
    if not a.data_root:
        raise SystemExit("set DATA_PIPELINE_DATA_ROOT or pass --data-root")
    base = dd.runtime_base(a.data_root)
    if a.list:
        list_growers(base)
        return
    if not a.grower:
        raise SystemExit("pass --grower (see --list)")

    print(f"loading grower {a.grower} ...")
    years = _years(a.years)
    data = dd.load_grower(a.data_root, a.grower, ndvi=not a.no_ndvi,
                          ndvi_years=years, weather_years=years)
    print(f"  {len(data.fields)} fields, {len(data.cdl)} CDL field-years, "
          f"{data.weather['field_id'].nunique()} fields with weather, {len(data.soil)} with soil, "
          f"{len(data.ndvi_scenes)} NDVI scenes")
    tables = dm.build_tables(data)
    corr = dm.correlations(tables)
    findings = dm.findings(data, tables, corr)

    out = Path(a.out) if a.out else base / "eda" / "row-crop-dashboard" / a.grower
    (out / "tables").mkdir(parents=True, exist_ok=True)
    out_rel = dd._rel(out, base)

    html_path = out / f"{a.grower}_dashboard.html"
    html_path.write_text(dp.build_html(data, tables, corr, findings, a.plotlyjs), encoding="utf-8")
    (out / "dashboard_info.md").write_text(dp.dashboard_info_md(data, tables, corr, findings, out_rel),
                                           encoding="utf-8")
    tables["fields"].to_csv(out / "tables" / "fields.csv", index=False)
    tables["field_year"].to_csv(out / "tables" / "field_year.csv", index=False)
    tables["grower_year"].to_csv(out / "tables" / "grower_year.csv", index=False)
    data.ndvi_scenes.to_csv(out / "tables" / "ndvi_scenes.csv", index=False)
    data.fields[["field_id", "geometry"]].merge(tables["fields"], on="field_id").to_file(
        out / "tables" / "fields_scored.geojson", driver="GeoJSON")
    (out / "findings.json").write_text(json.dumps({
        "grower": a.grower, "findings": findings,
        "correlations": corr.to_dict(orient="records"), "settings": dm.settings(),
        "sources": {k: sorted(set(v)) for k, v in data.sources.items()}, "gaps": data.notes,
    }, indent=2, default=str), encoding="utf-8")

    print(f"wrote {out_rel}/")
    for line in findings:
        print("  -", line)
    if data.notes:
        print(f"  ({len(data.notes)} data gaps; see findings.json)")

    if a.copy_to:
        dest = Path(a.copy_to)
        dest.mkdir(parents=True, exist_ok=True)
        small = dp.build_html(data, tables, corr, findings, "cdn")
        (dest / f"{a.grower}_dashboard.html").write_text(small, encoding="utf-8")
        for name in ("dashboard_info.md", "findings.json"):
            shutil.copy2(out / name, dest / name)
        shutil.copy2(out / "tables" / "fields.csv", dest / "fields.csv")
        print(f"copied review files to {dest}/ (dashboard html there loads Plotly from the web)")


if __name__ == "__main__":
    main()
