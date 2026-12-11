"""Locate and load the three approved inputs for one field-year.

Only ``${DATA_PIPELINE_DATA_ROOT}/data-pipeline`` and its children are read:

* weather  ``growers/<g>/farms/<f>/fields/<field>/weather/daily_weather.csv``
* CDL      ``growers/<g>/farms/<f>/derived/tables/<prefix>_<year>_cdl.csv``
* Sentinel ``growers/<g>/farms/<f>/fields/<field>/satellite/sentinel/manifest.json``
           plus the per-scene ``*_ndvi.tif`` files that manifest lists

The NDVI value for a scene is the mean of valid (non-cloud, non-nodata)
pixels inside the field boundary. Scenes whose valid pixels cover less than
``MIN_VALID_FRACTION`` of the field are kept in the table but flagged and left
out of the plotted series, so one cloudy scene cannot fake an NDVI dip.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

MIN_VALID_FRACTION = 0.5
CDL_RE = re.compile(r"_(\d{4})_cdl\.csv$")
WEATHER_COLUMNS = ["T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR"]


@dataclass
class FieldRef:
    grower_slug: str
    farm_slug: str
    field_slug: str
    field_id: str
    field_dir: Path
    farm_dir: Path


@dataclass
class FieldYearInputs:
    ref: FieldRef
    year: int
    crop_name: str
    crop_pct: float
    cdl_table: Path
    weather_file: Path
    weather: pd.DataFrame
    ndvi: pd.DataFrame
    ndvi_manifest: Path | None
    notes: list[str] = field(default_factory=list)


def runtime_base(data_root: str | Path) -> Path:
    base = Path(data_root).expanduser().resolve() / "data-pipeline"
    if not (base / "growers").is_dir():
        raise SystemExit(f"no growers/ folder under {base}; check DATA_PIPELINE_DATA_ROOT")
    return base


def _field_id_lookup(farm_dir: Path) -> dict[str, str]:
    """field_slug -> field_id from the farm's field inventory (identity if absent)."""
    inv = farm_dir / "manifests" / "field-inventory.csv"
    if not inv.exists():
        return {}
    df = pd.read_csv(inv, dtype=str)
    if not {"field_id", "field_slug"}.issubset(df.columns):
        return {}
    return dict(zip(df["field_slug"], df["field_id"]))


def list_fields(base: Path, grower: str | None = None) -> list[FieldRef]:
    refs: list[FieldRef] = []
    for grower_dir in sorted((base / "growers").glob("*")):
        if not grower_dir.is_dir() or (grower and grower_dir.name != grower):
            continue
        for farm_dir in sorted((grower_dir / "farms").glob("*")):
            ids = _field_id_lookup(farm_dir)
            for field_dir in sorted((farm_dir / "fields").glob("*")):
                if not field_dir.is_dir():
                    continue
                refs.append(
                    FieldRef(
                        grower_slug=grower_dir.name,
                        farm_slug=farm_dir.name,
                        field_slug=field_dir.name,
                        field_id=str(ids.get(field_dir.name, field_dir.name)),
                        field_dir=field_dir,
                        farm_dir=farm_dir,
                    )
                )
    return refs


def find_field(base: Path, field: str, grower: str | None = None) -> FieldRef:
    matches = [r for r in list_fields(base, grower) if field in (r.field_slug, r.field_id)]
    if not matches:
        raise SystemExit(f"field {field!r} not found; run with --list to see fields")
    if len(matches) > 1:
        names = ", ".join(f"{m.grower_slug}/{m.farm_slug}/{m.field_slug}" for m in matches)
        raise SystemExit(f"field {field!r} is ambiguous ({names}); add --grower")
    return matches[0]


# --------------------------------------------------------------------- CDL
def cdl_tables(ref: FieldRef) -> dict[int, Path]:
    tables = ref.farm_dir / "derived" / "tables"
    out: dict[int, Path] = {}
    for path in sorted(tables.glob("*_cdl.csv")):
        match = CDL_RE.search(path.name)
        if match:
            out[int(match.group(1))] = path
    return out


def cdl_crop(ref: FieldRef, year: int) -> tuple[str, float, Path]:
    """Dominant CDL crop (by pixel share) for this field in this year."""
    path = cdl_tables(ref).get(year)
    if path is None:
        raise LookupError(f"no CDL table for {year}")
    df = pd.read_csv(path, dtype={"field_id": str})
    rows = df[(df["field_id"] == ref.field_id) & (df["crop_name"] != "No Data")]
    if rows.empty:
        raise LookupError(f"field {ref.field_id} not in {path.name}")
    top = rows.sort_values("pct", ascending=False).iloc[0]
    return str(top["crop_name"]), float(top["pct"]), path


# ----------------------------------------------------------------- weather
def weather_path(ref: FieldRef) -> Path:
    return ref.field_dir / "weather" / "daily_weather.csv"


def load_weather(ref: FieldRef) -> pd.DataFrame:
    path = weather_path(ref)
    if not path.exists():
        raise LookupError(f"missing {path}")
    df = pd.read_csv(path, parse_dates=["date"])
    missing = [c for c in WEATHER_COLUMNS if c not in df.columns]
    if missing:
        raise LookupError(f"{path.name} lacks columns {missing}")
    # NASA POWER writes -999 for missing values.
    df[WEATHER_COLUMNS] = df[WEATHER_COLUMNS].where(df[WEATHER_COLUMNS] > -900)
    return df.sort_values("date").drop_duplicates("date").reset_index(drop=True)


# ------------------------------------------------------------------- NDVI
def sentinel_manifest_path(ref: FieldRef) -> Path:
    return ref.field_dir / "satellite" / "sentinel" / "manifest.json"


def _field_geometry(ref: FieldRef) -> dict | None:
    path = ref.field_dir / "boundary" / "field_boundary.geojson"
    if not path.exists():
        return None
    gj = json.loads(path.read_text())
    feats = gj.get("features") or []
    return feats[0]["geometry"] if feats else None


def _scene_stats(tif: Path, geometry: dict | None) -> dict:
    import rasterio
    from rasterio.features import geometry_mask

    with rasterio.open(tif) as src:
        arr = src.read(1, masked=True).astype("float64").filled(np.nan)
        inside = np.ones(arr.shape, dtype=bool)
        if geometry is not None and src.crs is not None and src.crs.to_epsg() == 4326:
            inside = geometry_mask(
                [geometry], out_shape=arr.shape, transform=src.transform, invert=True
            )
    field_px = int(inside.sum())
    vals = arr[inside]
    vals = vals[np.isfinite(vals)]
    return {
        "ndvi_mean": float(vals.mean()) if vals.size else np.nan,
        "ndvi_p10": float(np.percentile(vals, 10)) if vals.size else np.nan,
        "ndvi_p90": float(np.percentile(vals, 90)) if vals.size else np.nan,
        "valid_px": int(vals.size),
        "field_px": field_px,
        "valid_fraction": (vals.size / field_px) if field_px else 0.0,
    }


def load_ndvi(ref: FieldRef, base: Path, year: int) -> tuple[pd.DataFrame, Path | None]:
    """Per-scene Sentinel NDVI statistics for one field-year."""
    manifest = sentinel_manifest_path(ref)
    cols = ["date", "scene_id", "cloud_cover", "ndvi_mean", "ndvi_p10", "ndvi_p90",
            "valid_px", "field_px", "valid_fraction", "used", "ndvi_tif"]
    if not manifest.exists():
        return pd.DataFrame(columns=cols), None
    payload = json.loads(manifest.read_text())
    entry = next((y for y in payload.get("years", []) if int(y.get("year", -1)) == year), None)
    if not entry:
        return pd.DataFrame(columns=cols), manifest
    geometry = _field_geometry(ref)
    rows = []
    for scene in entry.get("scenes", []):
        rel = scene.get("ndvi_tif")
        if not rel:
            continue
        tif = Path(rel) if Path(rel).is_absolute() else base / rel
        if not tif.exists():
            continue
        stats = _scene_stats(tif, geometry)
        rows.append(
            {
                "date": pd.Timestamp(scene["scene_date"]),
                "scene_id": scene.get("scene_id", ""),
                "cloud_cover": scene.get("cloud_cover", np.nan),
                **stats,
                "ndvi_tif": str(tif.relative_to(base)) if tif.is_relative_to(base) else str(tif),
            }
        )
    df = pd.DataFrame(rows, columns=[c for c in cols if c != "used"])
    if df.empty:
        return pd.DataFrame(columns=cols), manifest
    df["used"] = (df["valid_fraction"] >= MIN_VALID_FRACTION) & df["ndvi_mean"].notna()
    return df.sort_values("date").reset_index(drop=True)[cols], manifest


# --------------------------------------------------------------- assembly
def available_years(ref: FieldRef) -> list[int]:
    """Years that have a CDL table, weather days and a Sentinel manifest entry."""
    years = set(cdl_tables(ref))
    try:
        wx = load_weather(ref)
        years &= set(wx["date"].dt.year.unique().tolist())
    except LookupError:
        return []
    manifest = sentinel_manifest_path(ref)
    if manifest.exists():
        payload = json.loads(manifest.read_text())
        years &= {int(y["year"]) for y in payload.get("years", []) if y.get("scenes")}
    else:
        return []
    return sorted(years)


def load_field_year(ref: FieldRef, base: Path, year: int,
                    season: tuple[pd.Timestamp, pd.Timestamp] | None = None) -> FieldYearInputs:
    crop, pct, cdl_path = cdl_crop(ref, year)
    weather = load_weather(ref)
    weather = weather[weather["date"].dt.year == year].reset_index(drop=True)
    ndvi, manifest = load_ndvi(ref, base, year)
    notes: list[str] = []
    if pct < 60:
        notes.append(f"CDL crop is mixed: {crop} covers only {pct:.0f}% of the field")
    if ndvi.empty:
        notes.append("no Sentinel NDVI scenes found for this year")
    else:
        # Only scenes inside the plotted season count as "left out"; a cloudy
        # March or November scene should not add a note about the season.
        season_ndvi = ndvi
        if season is not None:
            season_ndvi = ndvi[(ndvi["date"] >= season[0]) & (ndvi["date"] <= season[1])]
        dropped = int((~season_ndvi["used"]).sum())
        if dropped:
            notes.append(
                f"{dropped} Sentinel scene(s) left out: under {MIN_VALID_FRACTION:.0%} clear pixels"
            )
    return FieldYearInputs(
        ref=ref, year=year, crop_name=crop, crop_pct=pct, cdl_table=cdl_path,
        weather_file=weather_path(ref), weather=weather, ndvi=ndvi,
        ndvi_manifest=manifest, notes=notes,
    )
