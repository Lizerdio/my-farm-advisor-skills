"""Build a SYNTHETIC multi-field runtime to smoke-test the dashboard skill.

All numbers are made up. Use it only to check that the code runs; never
submit or quote a dashboard built from it. The real dashboard comes from the
pipeline runtime in ``$DATA_PIPELINE_DATA_ROOT``.

    python src/tests/make_demo_runtime.py /tmp/dashboard-demo
    python src/build_dashboard.py --data-root /tmp/dashboard-demo --grower demo-grower
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

G, F = "demo-grower", "demo-farm"
LON0, LAT0 = -93.55, 42.05
YEARS = [2021, 2022, 2023]
DRAINAGE = ["Well drained", "Moderately well drained", "Somewhat poorly drained", "Poorly drained"]


def main(root: Path, n_fields: int = 8) -> None:
    import rasterio
    from rasterio.transform import from_origin

    rng = np.random.default_rng(11)
    base = root / "data-pipeline"
    farm = base / "growers" / G / "farms" / F
    (farm / "manifests").mkdir(parents=True, exist_ok=True)
    (farm / "boundary").mkdir(parents=True, exist_ok=True)
    tables = farm / "derived" / "tables"
    tables.mkdir(parents=True, exist_ok=True)

    days = pd.date_range("2020-01-01", "2025-08-31", freq="D")
    doy = days.day_of_year.to_numpy()
    tmean0 = 10 + 14 * np.sin((doy - 105) / 365 * 2 * np.pi) + rng.normal(0, 3, len(days))
    rain0 = np.where(rng.random(len(days)) < 0.3, rng.gamma(1.2, 7, len(days)), 0.0)
    rain0[(days >= "2023-06-15") & (days <= "2023-07-25")] *= 0.15  # dry 2023 summer

    feats, inv, cdl_rows = [], [], {y: [] for y in YEARS}
    quality = np.linspace(1.0, 0.0, n_fields)
    rng.shuffle(quality)
    for i in range(n_fields):
        fid = f"demo-field-{i + 1:02d}"
        inv.append({"field_id": fid, "field_slug": fid})
        lon = LON0 + (i % 4) * 0.012
        lat = LAT0 + (i // 4) * 0.010
        d = 0.003 + 0.0015 * rng.random()
        ring = [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]
        geom = {"type": "Polygon", "coordinates": [ring]}
        feats.append({"type": "Feature", "properties": {"field_id": fid, "source": "usda_csb"}, "geometry": geom})
        fdir = farm / "fields" / fid
        (fdir / "boundary").mkdir(parents=True, exist_ok=True)
        (fdir / "boundary" / "field_boundary.geojson").write_text(json.dumps(
            {"type": "FeatureCollection", "features": [feats[-1]]}))

        # weather: same grid cell, tiny noise
        (fdir / "weather").mkdir(parents=True, exist_ok=True)
        tm = tmean0 + rng.normal(0, 0.2, len(days))
        pd.DataFrame({"field_id": fid, "lat": lat, "lon": lon, "date": days.strftime("%Y-%m-%d"),
                      "T2M": tm.round(2), "T2M_MAX": (tm + 6).round(2), "T2M_MIN": (tm - 6).round(2),
                      "PRECTOTCORR": rain0.round(2)}).to_csv(fdir / "weather" / "daily_weather.csv", index=False)

        # soil: quality drives OM, AWS, drainage
        q = quality[i]
        rows = []
        for comp, pct in [("Clarion", 60), ("Nicollet", 40)]:
            for top, bot in [(0, 20), (20, 50), (50, 100), (100, 150)]:
                rows.append({"mukey": 400000 + i, "compname": comp, "comppct_r": pct,
                             "drainagecl": DRAINAGE[int(round((1 - q) * 3))] if comp == "Clarion" else "Poorly drained",
                             "hzdept_r": top, "hzdepb_r": bot,
                             "om_r": max(0.5, (1.5 + 3.5 * q) * (1 if top == 0 else 0.4)),
                             "ph1to1h2o_r": 5.6 + 1.4 * q + rng.normal(0, 0.1),
                             "awc_r": 0.10 + 0.10 * q, "claytotal_r": 22 + 8 * rng.random(),
                             "sandtotal_r": 35 - 10 * q, "silttotal_r": 40, "dbthirdbar_r": 1.35,
                             "cec7_r": 10 + 15 * q})
        (fdir / "soil").mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(fdir / "soil" / "ssurgo_full.csv", index=False)

        # NDVI scenes
        px = 0.0001
        n = int(2 * (d + 0.0005) / px)
        transform = from_origin(lon - d - 0.0005, lat + d + 0.0005, px, px)
        years = []
        for y in YEARS:
            crop = "Corn" if (y + i) % 2 == 0 else "Soybeans"
            cdl_rows[y] += [{"field_id": fid, "year": y, "crop_code": 1 if crop == "Corn" else 5,
                             "crop_name": crop, "pixel_count": 300, "pct": 90.0 + 5 * rng.random()},
                            {"field_id": fid, "year": y, "crop_code": 176, "crop_name": "Grass/Pasture",
                             "pixel_count": 20, "pct": 5.0}]
            scenes = []
            for month in range(4, 11):
                day = pd.Timestamp(f"{y}-{month:02d}-{int(rng.integers(5, 25)):02d}")
                peak = 205 if crop == "Corn" else 215
                v = 0.18 + (0.58 + 0.18 * q - (0.08 if y == 2023 else 0)) * np.exp(-((day.day_of_year - peak) / 35) ** 2)
                arr = (v + rng.normal(0, 0.03 + 0.05 * (1 - q), (n, n))).clip(-1, 1).astype("float32")
                stamp = day.strftime("%Y%m%d")
                sdir = fdir / "satellite" / "sentinel" / str(y) / f"sentinel_{stamp}"
                sdir.mkdir(parents=True, exist_ok=True)
                tif = sdir / f"sentinel_{stamp}_ndvi.tif"
                with rasterio.open(tif, "w", driver="GTiff", height=n, width=n, count=1, dtype="float32",
                                   crs="EPSG:4326", transform=transform, nodata=np.nan) as dst:
                    dst.write(arr, 1)
                scenes.append({"scene_id": f"S2_DEMO_{fid}_{stamp}", "scene_date": day.date().isoformat(),
                               "cloud_cover": 5.0, "ndvi_tif": str(tif.relative_to(base))})
            years.append({"year": y, "scenes": scenes})
        (fdir / "satellite" / "sentinel" / "manifest.json").write_text(json.dumps({"years": years}, indent=1))

    (farm / "boundary" / "field_boundaries.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": feats}))
    pd.DataFrame(inv).to_csv(farm / "manifests" / "field-inventory.csv", index=False)
    for y, rows in cdl_rows.items():
        pd.DataFrame(rows).to_csv(tables / f"demo_{y}_cdl.csv", index=False)
    print(f"synthetic demo runtime written to {root}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/dashboard-demo"))
