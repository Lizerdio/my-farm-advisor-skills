"""Field-season weather & NDVI storyline: one aligned dashboard per field-year.

Usage
-----
    export DATA_PIPELINE_DATA_ROOT=~/my-farm-advisor-runtime
    PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"

    # 1. see which fields have CDL + weather + Sentinel NDVI, and for which years
    $PY my-farm-advisor/eda/eda-field-season-storyline/src/run_storyline.py --list

    # 2. prototype one field-year
    $PY .../run_storyline.py --field <field_slug> --years 2023

    # 3. final run: every available year for that field
    $PY .../run_storyline.py --field <field_slug>

Inputs (read only, all under ``$DATA_PIPELINE_DATA_ROOT/data-pipeline``):
    growers/<g>/farms/<f>/fields/<field>/weather/daily_weather.csv
    growers/<g>/farms/<f>/derived/tables/<prefix>_<year>_cdl.csv
    growers/<g>/farms/<f>/fields/<field>/satellite/sentinel/manifest.json (+ *_ndvi.tif)

Outputs (``$DATA_PIPELINE_DATA_ROOT/data-pipeline/eda/field-season-storyline/<grower>/<field>/``):
    <field>_<year>_storyline.png        aligned 4-panel dashboard + generated captions
    <field>_<year>_events.json          detected events, thresholds, season summary
    <field>_<year>_ndvi_scenes.csv      per-scene NDVI stats (used / left out)
    <field>_overview.png                all years on one day-of-season axis
    storyline_manifest.json             inputs, years, run settings

Nothing is written inside the repository checkout unless ``--copy-to`` names a
folder for the images you want to commit.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True  # keep __pycache__ out of the checkout

import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from lib import storyline_inputs as si  # noqa: E402
from lib import storyline_metrics as sm  # noqa: E402
from lib import storyline_plot as sp  # noqa: E402

WORKFLOW = "eda-field-season-storyline"


def _rel(path: Path | None, base: Path) -> str | None:
    if path is None:
        return None
    try:
        return str(Path(path).resolve().relative_to(base.resolve()))
    except ValueError:
        return str(path)


def cmd_list(base: Path, grower: str | None) -> None:
    refs = si.list_fields(base, grower)
    if not refs:
        print("no fields found")
        return
    print(f"{'grower/farm/field':60s} years with CDL + weather + Sentinel")
    for r in refs:
        years = si.available_years(r)
        crops = []
        for y in years:
            try:
                crop, pct, _ = si.cdl_crop(r, y)
                crops.append(f"{y}:{crop}({pct:.0f}%)")
            except LookupError:
                crops.append(f"{y}:?")
        print(f"{r.grower_slug}/{r.farm_slug}/{r.field_slug:<30s} {' '.join(crops) or '-'}")


def run_field_year(base: Path, ref: si.FieldRef, year: int, args, out_dir: Path) -> dict:
    season = (pd.Timestamp(f"{year}-{args.season_start}"), pd.Timestamp(f"{year}-{args.season_end}"))
    inp = si.load_field_year(ref, base, year, season=season)
    gdd_start = pd.Timestamp(f"{year}-{args.gdd_start}")
    daily = sm.daily_metrics(inp.weather, season, gdd_start)
    if daily["missing"].mean() > 0.2:
        raise LookupError(f"{year}: weather covers only {(~daily['missing']).sum()} of "
                          f"{len(daily)} season days")
    weather_all = si.load_weather(ref)
    ref_tbl = sm.other_year_reference(weather_all, year, (args.season_start, args.season_end),
                                      args.gdd_start)
    ndvi = inp.ndvi
    if not ndvi.empty:
        ndvi = ndvi[(ndvi["date"] >= season[0]) & (ndvi["date"] <= season[1])].reset_index(drop=True)
    events = sm.weather_events(daily, gdd_start, ref_tbl) + sm.ndvi_events(ndvi, daily)
    captions = sm.pick_captions(events, n=args.captions)
    summary = sm.season_summary(daily, ndvi)

    stem = f"{ref.field_slug}_{year}"
    png = out_dir / f"{stem}_storyline.png"
    title = f"{ref.field_slug} · {year} · {inp.crop_name} (CDL {inp.crop_pct:.0f}% of field)"
    subtitle = (f"{ref.grower_slug} / {ref.farm_slug}   ·   season {season[0]:%b %d}–{season[1]:%b %d}   ·   "
                f"{summary['precip_total_mm']:.0f} mm rain, {summary['gdd_total_c']:,.0f} GDD °C·d, "
                f"{summary['hot_days']} days ≥{sm.THRESHOLDS['hot_day_c']:.0f} °C, "
                f"{summary['ndvi_scenes_used']} clear NDVI scenes")
    notes = "; ".join(inp.notes)
    footer = (f"Weather: data-pipeline/{_rel(inp.weather_file, base)}\n"
              f"CDL: data-pipeline/{_rel(inp.cdl_table, base)}\n"
              f"Sentinel: data-pipeline/{_rel(inp.ndvi_manifest, base) or '(no manifest)'}"
              + (f"\nLimits: {notes}" if notes else "")
              + f"\nShaded: yellow dry spell, red hot spell, blue cool spell · dotted line: GDD start · "
                f"{WORKFLOW} · {datetime.now(timezone.utc):%Y-%m-%d}")
    sp.draw_dashboard(title=title, subtitle=subtitle, daily=daily, ndvi=ndvi, ref=ref_tbl,
                      events=events, captions=captions, gdd_start=gdd_start, footer=footer,
                      out_path=png, dpi=args.dpi)

    ndvi_csv = out_dir / f"{stem}_ndvi_scenes.csv"
    ndvi.to_csv(ndvi_csv, index=False)
    events_json = out_dir / f"{stem}_events.json"
    events_json.write_text(json.dumps({
        "field_slug": ref.field_slug, "field_id": ref.field_id, "year": year,
        "crop": inp.crop_name, "crop_pct": round(inp.crop_pct, 1),
        "season": [season[0].date().isoformat(), season[1].date().isoformat()],
        "gdd_start": gdd_start.date().isoformat(),
        "summary": summary, "notes": inp.notes,
        "captions": [e.caption for e in captions],
        "events": [e.to_json() for e in sorted(events, key=lambda e: e.start)],
        "thresholds": sm.THRESHOLDS,
        "inputs": {"weather": _rel(inp.weather_file, base), "cdl": _rel(inp.cdl_table, base),
                   "sentinel_manifest": _rel(inp.ndvi_manifest, base)},
    }, indent=2) + "\n")
    print(f"  {year} {inp.crop_name:<10s} {len(events):2d} events  -> {_rel(png, base)}")
    return {"year": year, "crop": inp.crop_name, "daily": daily, "ndvi": ndvi,
            "png": png, "events_json": events_json, "ndvi_csv": ndvi_csv, "notes": inp.notes}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default=os.environ.get("DATA_PIPELINE_DATA_ROOT"),
                    help="runtime root (default: $DATA_PIPELINE_DATA_ROOT)")
    ap.add_argument("--list", action="store_true", help="list fields and usable years, then stop")
    ap.add_argument("--grower", default=None, help="grower slug, if the field slug is ambiguous")
    ap.add_argument("--field", default=None, help="field slug or field_id")
    ap.add_argument("--years", nargs="*", type=int, default=None,
                    help="years to draw (default: every year with CDL + weather + Sentinel)")
    ap.add_argument("--season-start", default="04-01", help="MM-DD, default 04-01")
    ap.add_argument("--season-end", default="10-31", help="MM-DD, default 10-31")
    ap.add_argument("--gdd-start", default="05-01", help="MM-DD GDD accumulation start, default 05-01")
    ap.add_argument("--captions", type=int, default=6, help="caption lines per image")
    ap.add_argument("--out-dir", default=None, help="override output folder")
    ap.add_argument("--copy-to", default=None,
                    help="also copy the PNG and events JSON here (e.g. reports/assignment-3-storylines)")
    ap.add_argument("--dpi", type=int, default=sp.DPI)
    args = ap.parse_args()

    if not args.data_root:
        raise SystemExit("set DATA_PIPELINE_DATA_ROOT or pass --data-root")
    base = si.runtime_base(args.data_root)

    if args.list or not args.field:
        cmd_list(base, args.grower)
        if not args.field:
            print("\nnext: --field <field_slug> [--years YYYY]")
        return

    ref = si.find_field(base, args.field, args.grower)
    years = args.years or si.available_years(ref)
    if not years:
        raise SystemExit(f"{ref.field_slug}: no year has CDL + weather + Sentinel NDVI; run --list")
    out_dir = Path(args.out_dir) if args.out_dir else (
        base / "eda" / "field-season-storyline" / ref.grower_slug / ref.field_slug)
    print(f"{ref.grower_slug}/{ref.farm_slug}/{ref.field_slug}: years {years}")

    done, skipped = [], {}
    for year in years:
        try:
            done.append(run_field_year(base, ref, year, args, out_dir))
        except LookupError as exc:
            skipped[year] = str(exc)
            print(f"  {year} skipped: {exc}")
    if not done:
        raise SystemExit("nothing drawn")

    overview = None
    if len(done) > 1:
        overview = sp.draw_overview(title=f"{ref.field_slug} · all years", seasons=done,
                                    out_path=out_dir / f"{ref.field_slug}_overview.png", dpi=args.dpi)
        print(f"  overview -> {_rel(overview, base)}")

    (out_dir / "storyline_manifest.json").write_text(json.dumps({
        "workflow": WORKFLOW,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "field": {"grower": ref.grower_slug, "farm": ref.farm_slug, "field_slug": ref.field_slug,
                  "field_id": ref.field_id},
        "settings": {"season_start": args.season_start, "season_end": args.season_end,
                     "gdd_start": args.gdd_start, "gdd_base_c": sm.GDD_BASE_C, "gdd_cap_c": sm.GDD_CAP_C,
                     "min_clear_fraction": si.MIN_VALID_FRACTION},
        "years": {str(d["year"]): {"crop": d["crop"], "image": _rel(d["png"], base),
                                   "events": _rel(d["events_json"], base), "notes": d["notes"]}
                  for d in done},
        "skipped": {str(k): v for k, v in skipped.items()},
        "overview": _rel(overview, base),
    }, indent=2) + "\n")

    if args.copy_to:
        dest = Path(args.copy_to)
        dest.mkdir(parents=True, exist_ok=True)
        for d in done:
            shutil.copy2(d["png"], dest / d["png"].name)
            shutil.copy2(d["events_json"], dest / d["events_json"].name)
        if overview:
            shutil.copy2(overview, dest / overview.name)
        print(f"  copied images + events to {dest}")


if __name__ == "__main__":
    main()
