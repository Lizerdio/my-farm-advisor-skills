"""Build a tiny SYNTHETIC runtime tree to smoke-test the storyline workflow.

The numbers are made up. Use this only to check that the code runs; never
submit or quote images drawn from it. Real images come from the pipeline
runtime you already ran (``$DATA_PIPELINE_DATA_ROOT``).

    python src/tests/make_demo_runtime.py /tmp/storyline-demo
    python src/run_storyline.py --data-root /tmp/storyline-demo --list
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

G, F, FIELD = "demo-grower", "demo-farm", "demo-field-01"
LON, LAT = -93.55, 42.05
CROPS = {2021: "Corn", 2022: "Soybeans", 2023: "Corn"}


def _weather(rng: np.random.Generator) -> pd.DataFrame:
    days = pd.date_range("2021-01-01", "2025-12-31", freq="D")
    doy = days.dayofyear.to_numpy()
    seasonal = 10 + 14 * np.sin((doy - 105) / 365 * 2 * np.pi)
    tmean = seasonal + rng.normal(0, 3, len(days))
    # a hot week in mid-July 2023 and a dry stretch before it
    hot = (days >= "2023-07-18") & (days <= "2023-07-23")
    tmean[hot] += 8
    rng_rain = rng.random(len(days))
    precip = np.where(rng_rain < 0.3, rng.gamma(1.2, 7, len(days)), 0.0)
    precip[(days >= "2023-06-20") & (days <= "2023-07-15")] = 0.0
    precip[days == pd.Timestamp("2023-05-28")] = 41.0
    tmax = tmean + 6 + rng.normal(0, 1, len(days))
    tmin = tmean - 6 + rng.normal(0, 1, len(days))
    return pd.DataFrame({
        "field_id": FIELD, "lat": LAT, "lon": LON, "date": days.strftime("%Y-%m-%d"),
        "T2M": tmean.round(2), "T2M_MAX": tmax.round(2), "T2M_MIN": tmin.round(2),
        "PRECTOTCORR": precip.round(2),
    })


def _ndvi_curve(day: pd.Timestamp, crop: str) -> float:
    peak_doy = 205 if crop == "Corn" else 215
    x = (day.dayofyear - peak_doy) / (38 if crop == "Corn" else 32)
    return float(0.18 + 0.68 * np.exp(-x * x))


def main(root: Path) -> None:
    import rasterio
    from rasterio.transform import from_origin

    rng = np.random.default_rng(7)
    base = root / "data-pipeline"
    farm = base / "growers" / G / "farms" / F
    field = farm / "fields" / FIELD
    (farm / "manifests").mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"field_id": [FIELD], "field_slug": [FIELD]}).to_csv(
        farm / "manifests" / "field-inventory.csv", index=False)

    d = 0.004  # ~400 m square field
    ring = [[LON - d, LAT - d], [LON + d, LAT - d], [LON + d, LAT + d], [LON - d, LAT + d], [LON - d, LAT - d]]
    (field / "boundary").mkdir(parents=True, exist_ok=True)
    (field / "boundary" / "field_boundary.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": {"field_id": FIELD},
                      "geometry": {"type": "Polygon", "coordinates": [ring]}}]}))

    (field / "weather").mkdir(parents=True, exist_ok=True)
    _weather(rng).to_csv(field / "weather" / "daily_weather.csv", index=False)

    tables = farm / "derived" / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    for y, crop in CROPS.items():
        pd.DataFrame([
            {"field_id": FIELD, "year": y, "crop_code": 1 if crop == "Corn" else 5,
             "crop_name": crop, "pixel_count": 160, "pct": 92.0},
            {"field_id": FIELD, "year": y, "crop_code": 176, "crop_name": "Grass/Pasture",
             "pixel_count": 14, "pct": 8.0},
        ]).to_csv(tables / f"demo_{y}_cdl.csv", index=False)

    sroot = field / "satellite" / "sentinel"
    px = 0.0001
    n = int(2 * (d + 0.001) / px)
    transform = from_origin(LON - d - 0.001, LAT + d + 0.001, px, px)
    years = []
    for y, crop in CROPS.items():
        scenes = []
        for month in range(3, 12):
            day = pd.Timestamp(f"{y}-{month:02d}-{int(rng.integers(5, 25)):02d}")
            v = _ndvi_curve(day, crop)
            if y == 2023 and month == 7:
                v -= 0.12  # stress dip after the dry stretch
            arr = (v + rng.normal(0, 0.04, (n, n))).clip(-1, 1).astype("float32")
            if y == 2022 and month == 6:
                arr[: int(n * 0.7), :] = np.nan  # mostly cloud-masked scene
            stamp = day.strftime("%Y%m%d")
            sdir = sroot / str(y) / f"sentinel_{stamp}"
            sdir.mkdir(parents=True, exist_ok=True)
            tif = sdir / f"sentinel_{stamp}_ndvi.tif"
            with rasterio.open(tif, "w", driver="GTiff", height=n, width=n, count=1,
                               dtype="float32", crs="EPSG:4326", transform=transform,
                               nodata=np.nan) as dst:
                dst.write(arr, 1)
            scenes.append({"scene_id": f"S2_DEMO_{stamp}", "scene_date": day.date().isoformat(),
                           "cloud_cover": 5.0, "status": "complete",
                           "ndvi_tif": str(tif.relative_to(base))})
        years.append({"year": y, "status": "complete", "scene_count": len(scenes), "scenes": scenes})
    sroot.mkdir(parents=True, exist_ok=True)
    (sroot / "manifest.json").write_text(json.dumps(
        {"dataset_name": "sentinel", "field_id": FIELD, "field_slug": FIELD, "years": years}, indent=2))
    print(f"synthetic demo runtime written to {root}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/storyline-demo"))
