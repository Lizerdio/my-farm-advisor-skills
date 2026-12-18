"""Load and integrate one grower's field data from the data-pipeline runtime.

Everything is read from ``${DATA_PIPELINE_DATA_ROOT}/data-pipeline`` and its
children; nothing is downloaded. For grower ``<g>`` the loader walks every farm
under ``growers/<g>/farms/`` and reads, per farm and per field:

* boundaries  ``farms/<f>/boundary/field_boundaries.geojson`` (falls back to
              ``fields/<field>/boundary/field_boundary.geojson``)
* inventory   ``farms/<f>/manifests/field-inventory.csv`` (field_id <-> field_slug)
* CDL         ``farms/<f>/derived/tables/*_<year>_cdl.csv``
* weather     ``fields/<field>/weather/daily_weather.csv`` (NASA POWER daily)
* soil        ``fields/<field>/soil/ssurgo_full.csv`` (falls back to the farm's
              ``*_full_ssurgo.csv`` table, then to ``ssurgo_summary.csv``)
* NDVI        ``fields/<field>/satellite/sentinel/manifest.json`` plus the
              per-scene ``*_ndvi.tif`` files it lists (same rules as the
              Assignment 3 storyline skill: field-mean of clear pixels, scenes
              under 50 % clear pixels are kept but not used)

Missing layers are recorded in ``Integrated.notes`` and the dashboard shows
the gap instead of failing, so a grower without Sentinel scenes still gets
the soil, weather and crop sections.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

EQUAL_AREA_CRS = "EPSG:5070"  # CONUS Albers equal-area, used for acres
ACRES_PER_M2 = 1.0 / 4046.8564224
MIN_VALID_FRACTION = 0.5
CDL_RE = re.compile(r"_(\d{4})_cdl\.csv$")
WEATHER_COLUMNS = ["T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"]

#: CDL names collapse into a short, colour-stable list for charts.
CROP_GROUPS = {
    "Corn": "Corn",
    "Sweet Corn": "Corn",
    "Soybeans": "Soybeans",
    "Winter Wheat": "Wheat",
    "Spring Wheat": "Wheat",
    "Alfalfa": "Alfalfa",
    "Other Hay/Non Alfalfa": "Hay/Pasture",
    "Grass/Pasture": "Hay/Pasture",
    "Fallow/Idle Cropland": "Other",
}


def crop_group(name: object) -> str:
    if name is None or (isinstance(name, float) and np.isnan(name)):
        return "Unknown"
    return CROP_GROUPS.get(str(name).strip(), "Other")


@dataclass
class FieldRef:
    grower_slug: str
    farm_slug: str
    field_slug: str
    field_id: str
    field_dir: Path
    farm_dir: Path


@dataclass
class Integrated:
    """All tables the dashboard draws from, already joined on field_id."""

    grower: str
    base: Path
    fields: gpd.GeoDataFrame          # one row per field, EPSG:4326
    cdl: pd.DataFrame                 # field_id, year, crop_name, crop_group, crop_pct
    weather: pd.DataFrame             # daily, field_id + date
    soil: pd.DataFrame                # one row per field, depth/component weighted
    ndvi_scenes: pd.DataFrame         # one row per field-scene
    sources: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ discovery
def runtime_base(data_root: str | Path) -> Path:
    base = Path(data_root).expanduser().resolve() / "data-pipeline"
    if not (base / "growers").is_dir():
        raise SystemExit(f"no growers/ folder under {base}; check DATA_PIPELINE_DATA_ROOT")
    return base


def list_growers(base: Path) -> list[str]:
    return sorted(p.name for p in (base / "growers").iterdir() if (p / "farms").is_dir())


def _inventory(farm_dir: Path) -> dict[str, str]:
    """field_slug -> field_id from the farm inventory (empty if absent)."""
    inv = farm_dir / "manifests" / "field-inventory.csv"
    if not inv.exists():
        return {}
    df = pd.read_csv(inv, dtype=str)
    if not {"field_id", "field_slug"}.issubset(df.columns):
        return {}
    return dict(zip(df["field_slug"], df["field_id"]))


def list_fields(base: Path, grower: str) -> list[FieldRef]:
    grower_dir = base / "growers" / grower
    if not grower_dir.is_dir():
        raise SystemExit(f"grower {grower!r} not found; run with --list")
    refs: list[FieldRef] = []
    for farm_dir in sorted((grower_dir / "farms").glob("*")):
        if not farm_dir.is_dir():
            continue
        ids = _inventory(farm_dir)
        for field_dir in sorted((farm_dir / "fields").glob("*")):
            if field_dir.is_dir():
                refs.append(FieldRef(grower, farm_dir.name, field_dir.name,
                                     str(ids.get(field_dir.name, field_dir.name)),
                                     field_dir, farm_dir))
    return refs


def _rel(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.parent.resolve()).as_posix()
    except ValueError:
        return str(path)


# ----------------------------------------------------------------- boundaries
def load_boundaries(refs: list[FieldRef], base: Path, sources: dict) -> gpd.GeoDataFrame:
    frames = []
    by_farm: dict[Path, list[FieldRef]] = {}
    for r in refs:
        by_farm.setdefault(r.farm_dir, []).append(r)
    for farm_dir, frefs in by_farm.items():
        farm_file = farm_dir / "boundary" / "field_boundaries.geojson"
        got: set[str] = set()
        if farm_file.exists():
            gdf = gpd.read_file(farm_file)
            if "field_id" in gdf.columns:
                gdf["field_id"] = gdf["field_id"].astype(str)
                ids = {r.field_id for r in frefs}
                gdf = gdf[gdf["field_id"].isin(ids)].copy()
                got = set(gdf["field_id"])
                frames.append(gdf.to_crs(4326))
                sources.setdefault("boundaries", []).append(_rel(farm_file, base))
        for r in frefs:  # fields the farm file did not cover
            if r.field_id in got:
                continue
            ffile = r.field_dir / "boundary" / "field_boundary.geojson"
            if ffile.exists():
                g = gpd.read_file(ffile).to_crs(4326)
                g["field_id"] = r.field_id
                frames.append(g.iloc[:1])
                sources.setdefault("boundaries", []).append(_rel(ffile, base))
    if not frames:
        raise SystemExit("no field boundaries found for this grower")
    gdf = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=4326)
    gdf = gdf.dissolve(by="field_id", as_index=False, aggfunc="first")
    meta = pd.DataFrame([{"field_id": r.field_id, "field_slug": r.field_slug,
                          "farm_slug": r.farm_slug} for r in refs])
    gdf = gdf.drop(columns=[c for c in ("field_slug", "farm_slug") if c in gdf.columns])
    gdf = gdf.merge(meta, on="field_id", how="inner")
    area = gdf.to_crs(EQUAL_AREA_CRS).geometry.area
    gdf["acres"] = (area * ACRES_PER_M2).round(1)
    cent = gdf.to_crs(EQUAL_AREA_CRS).geometry.centroid.to_crs(4326)
    gdf["centroid_lon"], gdf["centroid_lat"] = cent.x, cent.y
    src = gdf["source"].astype(str) if "source" in gdf.columns else pd.Series("", index=gdf.index)
    gdf["boundary_source"] = np.where(src.str.contains("openstreetmap", case=False),
                                      "OpenStreetMap (legacy)", "USDA CSB / other")
    keep = ["field_id", "field_slug", "farm_slug", "acres", "centroid_lon",
            "centroid_lat", "boundary_source", "geometry"]
    return gdf[keep].sort_values("field_slug").reset_index(drop=True)


# ------------------------------------------------------------------------ CDL
def load_cdl(refs: list[FieldRef], base: Path, sources: dict) -> pd.DataFrame:
    ids_by_farm: dict[Path, set[str]] = {}
    for r in refs:
        ids_by_farm.setdefault(r.farm_dir, set()).add(r.field_id)
    rows = []
    for farm_dir, ids in ids_by_farm.items():
        for path in sorted((farm_dir / "derived" / "tables").glob("*_cdl.csv")):
            m = CDL_RE.search(path.name)
            if not m:
                continue
            df = pd.read_csv(path, dtype={"field_id": str})
            if not {"field_id", "crop_name", "pct"}.issubset(df.columns):
                continue
            df = df[df["field_id"].isin(ids) & (df["crop_name"] != "No Data")]
            if df.empty:
                continue
            top = df.sort_values("pct", ascending=False).groupby("field_id").head(1)
            top = top.assign(year=int(m.group(1)))
            rows.append(top[["field_id", "year", "crop_name", "pct"]])
            sources.setdefault("cdl", []).append(_rel(path, base))
    if not rows:
        return pd.DataFrame(columns=["field_id", "year", "crop_name", "crop_group", "crop_pct"])
    out = pd.concat(rows, ignore_index=True).rename(columns={"pct": "crop_pct"})
    out["crop_group"] = out["crop_name"].map(crop_group)
    return out.sort_values(["field_id", "year"]).reset_index(drop=True)


# -------------------------------------------------------------------- weather
def _read_weather_file(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"])
    missing = [c for c in WEATHER_COLUMNS if c not in df.columns]
    if missing:
        raise LookupError(f"{path.name} lacks {missing}")
    df[WEATHER_COLUMNS] = df[WEATHER_COLUMNS].where(df[WEATHER_COLUMNS] > -900)  # POWER -999
    return df


def load_weather(refs: list[FieldRef], base: Path, sources: dict, notes: list) -> pd.DataFrame:
    frames = []
    farm_cache: dict[Path, pd.DataFrame | None] = {}
    for r in refs:
        path = r.field_dir / "weather" / "daily_weather.csv"
        df = None
        if path.exists():
            try:
                df = _read_weather_file(path)
                sources.setdefault("weather", []).append(_rel(path, base))
            except LookupError as exc:
                notes.append(f"weather skipped for {r.field_slug}: {exc}")
        if df is None:  # fall back to the farm-wide weather table
            if r.farm_dir not in farm_cache:
                files = [p for p in sorted((r.farm_dir / "derived" / "tables").glob("*_weather_*.csv"))
                         if "full_composition" not in p.name]
                farm_cache[r.farm_dir] = None
                if files:
                    try:
                        fw = _read_weather_file(files[0])
                        fw["field_id"] = fw["field_id"].astype(str)
                        farm_cache[r.farm_dir] = fw
                        sources.setdefault("weather", []).append(_rel(files[0], base))
                    except (LookupError, KeyError):
                        pass
            fw = farm_cache[r.farm_dir]
            if fw is not None:
                df = fw[fw["field_id"] == r.field_id].copy()
        if df is None or df.empty:
            notes.append(f"no weather for field {r.field_slug}")
            continue
        df = df.assign(field_id=r.field_id)
        frames.append(df[["field_id", "date", *WEATHER_COLUMNS]])
    if not frames:
        return pd.DataFrame(columns=["field_id", "date", *WEATHER_COLUMNS])
    out = pd.concat(frames, ignore_index=True)
    return out.drop_duplicates(["field_id", "date"]).sort_values(["field_id", "date"]).reset_index(drop=True)


# ----------------------------------------------------------------------- soil
SOIL_NUMERIC = ["comppct_r", "hzdept_r", "hzdepb_r", "om_r", "ph1to1h2o_r", "awc_r",
                "claytotal_r", "sandtotal_r", "silttotal_r", "cec7_r"]


def _overlap(top: pd.Series, bot: pd.Series, lo: float, hi: float) -> pd.Series:
    return (np.minimum(bot, hi) - np.maximum(top, lo)).clip(lower=0)


def summarise_soil_horizons(rows: pd.DataFrame) -> dict:
    """Depth- and component-weighted soil properties for one field.

    * OM, pH, CEC, clay, sand: thickness-weighted over 0-30 cm (topsoil),
      then weighted by component share (comppct_r).
    * AWS: available water storage, sum(awc_r * thickness) over 0-100 cm, in
      cm of water, component-weighted.
    * Drainage: the drainage class of the largest component.
    Map units are weighted equally because the SSURGO rows carry no area share
    of the field (a known limitation, noted in the README).
    """
    df = rows.copy()
    for c in SOIL_NUMERIC:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        else:
            df[c] = np.nan
    df = df.dropna(subset=["hzdept_r", "hzdepb_r"])
    if df.empty:
        return {}
    df["comppct_r"] = df["comppct_r"].fillna(0)
    comp_key = ["mukey", "compname"] if "mukey" in df.columns else ["compname"]
    comps = []
    for _, comp in df.groupby(comp_key, dropna=False):
        rec = {"weight": float(comp["comppct_r"].iloc[0]),
               "drainagecl": comp["drainagecl"].dropna().iloc[0] if "drainagecl" in comp and comp["drainagecl"].notna().any() else None,
               "compname": comp["compname"].iloc[0] if "compname" in comp else None}
        w30 = _overlap(comp["hzdept_r"], comp["hzdepb_r"], 0, 30)
        for col, key in [("om_r", "om_pct"), ("ph1to1h2o_r", "ph"), ("cec7_r", "cec"),
                         ("claytotal_r", "clay_pct"), ("sandtotal_r", "sand_pct")]:
            ok = comp[col].notna() & (w30 > 0)
            rec[key] = float(np.average(comp.loc[ok, col], weights=w30[ok])) if ok.any() else np.nan
        w100 = _overlap(comp["hzdept_r"], comp["hzdepb_r"], 0, 100)
        ok = comp["awc_r"].notna()
        rec["aws_cm"] = float((comp.loc[ok, "awc_r"] * w100[ok]).sum()) if ok.any() else np.nan
        comps.append(rec)
    cdf = pd.DataFrame(comps)
    cdf = cdf[cdf["weight"] > 0] if (cdf["weight"] > 0).any() else cdf.assign(weight=1.0)
    out: dict = {}
    for key in ["om_pct", "ph", "cec", "clay_pct", "sand_pct", "aws_cm"]:
        ok = cdf[key].notna()
        out[key] = float(np.average(cdf.loc[ok, key], weights=cdf.loc[ok, "weight"])) if ok.any() else np.nan
    top = cdf.sort_values("weight", ascending=False).iloc[0]
    out["drainage_class"] = top["drainagecl"]
    out["dominant_soil"] = top["compname"]
    out["n_components"] = int(len(cdf))
    return out


def load_soil(refs: list[FieldRef], base: Path, sources: dict, notes: list) -> pd.DataFrame:
    recs = []
    farm_full: dict[Path, pd.DataFrame | None] = {}
    for r in refs:
        rows = None
        fpath = r.field_dir / "soil" / "ssurgo_full.csv"
        if fpath.exists():
            rows = pd.read_csv(fpath)
            sources.setdefault("soil", []).append(_rel(fpath, base))
        else:
            if r.farm_dir not in farm_full:
                files = sorted((r.farm_dir / "derived" / "tables").glob("*_full_ssurgo.csv"))
                farm_full[r.farm_dir] = pd.read_csv(files[0], dtype={"field_id": str}) if files else None
                if files:
                    sources.setdefault("soil", []).append(_rel(files[0], base))
            fdf = farm_full[r.farm_dir]
            if fdf is not None and "field_id" in fdf.columns:
                rows = fdf[fdf["field_id"].astype(str) == r.field_id]
        summary = summarise_soil_horizons(rows) if rows is not None and len(rows) else {}
        if not summary:
            spath = r.field_dir / "soil" / "ssurgo_summary.csv"
            if spath.exists():  # coarse fallback: pipeline's unweighted summary
                s = pd.read_csv(spath).iloc[0]
                summary = {"om_pct": s.get("avg_om_pct"), "ph": s.get("avg_ph"),
                           "cec": s.get("avg_cec"), "clay_pct": s.get("avg_clay_pct"),
                           "sand_pct": s.get("avg_sand_pct"), "aws_cm": np.nan,
                           "drainage_class": s.get("drainage_class"),
                           "dominant_soil": s.get("dominant_soil"), "n_components": np.nan}
                notes.append(f"soil for {r.field_slug} uses the coarse ssurgo_summary.csv")
                sources.setdefault("soil", []).append(_rel(spath, base))
        if not summary:
            notes.append(f"no SSURGO soil rows for field {r.field_slug}")
            continue
        recs.append({"field_id": r.field_id, **summary})
    cols = ["field_id", "om_pct", "ph", "cec", "clay_pct", "sand_pct", "aws_cm",
            "drainage_class", "dominant_soil", "n_components"]
    return pd.DataFrame(recs, columns=cols)


# ----------------------------------------------------------------------- NDVI
def _field_geometry(ref: FieldRef, fields: gpd.GeoDataFrame) -> dict | None:
    row = fields[fields["field_id"] == ref.field_id]
    return row.geometry.iloc[0].__geo_interface__ if len(row) else None


def _scene_stats(tif: Path, geometry: dict | None) -> dict:
    import rasterio
    from rasterio.features import geometry_mask
    from rasterio.warp import transform_geom

    with rasterio.open(tif) as src:
        arr = src.read(1, masked=True).astype("float64").filled(np.nan)
        inside = np.ones(arr.shape, dtype=bool)
        if geometry is not None and src.crs is not None:
            geom = geometry if src.crs.to_epsg() == 4326 else transform_geom("EPSG:4326", src.crs, geometry)
            inside = geometry_mask([geom], out_shape=arr.shape, transform=src.transform, invert=True)
    field_px = int(inside.sum())
    vals = arr[inside]
    vals = vals[np.isfinite(vals)]
    return {
        "ndvi_mean": float(vals.mean()) if vals.size else np.nan,
        "ndvi_p10": float(np.percentile(vals, 10)) if vals.size else np.nan,
        "ndvi_p90": float(np.percentile(vals, 90)) if vals.size else np.nan,
        "valid_fraction": (vals.size / field_px) if field_px else 0.0,
    }


def load_ndvi(refs: list[FieldRef], fields: gpd.GeoDataFrame, base: Path, sources: dict,
              notes: list, years: set[int] | None = None) -> pd.DataFrame:
    cols = ["field_id", "year", "date", "ndvi_mean", "ndvi_p10", "ndvi_p90",
            "valid_fraction", "used"]
    rows = []
    for r in refs:
        manifest = r.field_dir / "satellite" / "sentinel" / "manifest.json"
        if not manifest.exists():
            notes.append(f"no Sentinel manifest for field {r.field_slug}")
            continue
        sources.setdefault("ndvi", []).append(_rel(manifest, base))
        geom = _field_geometry(r, fields)
        payload = json.loads(manifest.read_text())
        for entry in payload.get("years", []):
            year = int(entry.get("year", -1))
            if years and year not in years:
                continue
            for scene in entry.get("scenes", []):
                rel = scene.get("ndvi_tif")
                if not rel:
                    continue
                tif = Path(rel) if Path(rel).is_absolute() else base / rel
                if not tif.exists():
                    continue
                stats = _scene_stats(tif, geom)
                rows.append({"field_id": r.field_id, "year": year,
                             "date": pd.Timestamp(scene["scene_date"]), **stats})
    df = pd.DataFrame(rows, columns=[c for c in cols if c != "used"])
    if df.empty:
        return pd.DataFrame(columns=cols)
    df["used"] = (df["valid_fraction"] >= MIN_VALID_FRACTION) & df["ndvi_mean"].notna()
    return df.sort_values(["field_id", "date"]).reset_index(drop=True)[cols]


# ------------------------------------------------------------------ assemble
def load_grower(data_root: str | Path, grower: str, *, ndvi: bool = True,
                ndvi_years: set[int] | None = None,
                weather_years: set[int] | None = None) -> Integrated:
    base = runtime_base(data_root)
    refs = list_fields(base, grower)
    if not refs:
        raise SystemExit(f"grower {grower!r} has no fields under farms/*/fields/")
    sources: dict[str, list[str]] = {}
    notes: list[str] = []
    fields = load_boundaries(refs, base, sources)
    refs = [r for r in refs if r.field_id in set(fields["field_id"])]
    cdl = load_cdl(refs, base, sources)
    weather = load_weather(refs, base, sources, notes)
    if weather_years and len(weather):
        weather = weather[weather["date"].dt.year.isin(weather_years)].reset_index(drop=True)
    soil = load_soil(refs, base, sources, notes)
    scenes = load_ndvi(refs, fields, base, sources, notes, ndvi_years) if ndvi else \
        pd.DataFrame(columns=["field_id", "year", "date", "ndvi_mean", "ndvi_p10",
                              "ndvi_p90", "valid_fraction", "used"])
    return Integrated(grower, base, fields, cdl, weather, soil, scenes, sources, notes)
