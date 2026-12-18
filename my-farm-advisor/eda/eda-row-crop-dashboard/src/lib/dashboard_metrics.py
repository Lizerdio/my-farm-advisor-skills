"""Field-level metrics, scores and generated findings for the dashboard.

Every threshold and weight lives in this file and is written into
``findings.json`` with each run, so the dashboard text can be traced back to
the numbers that produced it.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .dashboard_data import Integrated

# ---------------------------------------------------------------- settings
SEASON_MONTHS = (5, 9)        # May 1 - Sep 30 growing season
GDD_BASE_C, GDD_CAP_C = 10.0, 30.0
HOT_DAY_C = 32.0              # Tmax at/above this counts as a hot day
DRY_DAY_MM = 1.0              # a day under this is "dry"
HEAVY_RAIN_MM = 25.0

#: Soil Health Score: each property is scaled 0-1, then weighted to 0-100.
SOIL_WEIGHTS = {"om": 0.30, "aws": 0.25, "ph": 0.15, "drainage": 0.15, "cec": 0.15}
OM_RANGE = (1.0, 5.0)         # % organic matter, 0-30 cm: 1 % -> 0, 5 % -> 1
AWS_RANGE = (8.0, 22.0)       # cm water held in 0-100 cm
CEC_RANGE = (5.0, 25.0)       # cmol(+)/kg, 0-30 cm
PH_OPTIMUM = (6.0, 7.0)       # full score inside, 0 at 1 pH unit outside
DRAINAGE_SCORES = {
    "well drained": 1.0,
    "moderately well drained": 0.9,
    "somewhat poorly drained": 0.7,
    "somewhat excessively drained": 0.6,
    "poorly drained": 0.5,
    "very poorly drained": 0.4,
    "excessively drained": 0.4,
}

#: Field Intelligence Score = soil score and NDVI percentile, equally weighted.
FIS_WEIGHTS = {"soil": 0.5, "ndvi": 0.5}


def settings() -> dict:
    return {
        "season_months": SEASON_MONTHS, "gdd_base_c": GDD_BASE_C, "gdd_cap_c": GDD_CAP_C,
        "hot_day_c": HOT_DAY_C, "dry_day_mm": DRY_DAY_MM, "heavy_rain_mm": HEAVY_RAIN_MM,
        "soil_weights": SOIL_WEIGHTS, "om_range": OM_RANGE, "aws_range": AWS_RANGE,
        "cec_range": CEC_RANGE, "ph_optimum": PH_OPTIMUM, "drainage_scores": DRAINAGE_SCORES,
        "fis_weights": FIS_WEIGHTS,
    }


# ---------------------------------------------------------------- weather
def _longest_run(mask: np.ndarray) -> int:
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


def weather_seasons(weather: pd.DataFrame) -> pd.DataFrame:
    """One row per field-year: season rain, GDD, hot days, dry spell, heavy rain."""
    cols = ["field_id", "year", "season_rain_mm", "season_gdd", "hot_days",
            "longest_dry_spell_days", "heavy_rain_days", "season_tmean_c", "complete"]
    if weather.empty:
        return pd.DataFrame(columns=cols)
    w = weather.copy()
    w["year"] = w["date"].dt.year
    m = w["date"].dt.month
    w = w[(m >= SEASON_MONTHS[0]) & (m <= SEASON_MONTHS[1])]
    tmax = w["T2M_MAX"].clip(upper=GDD_CAP_C)
    tmin = w["T2M_MIN"].clip(lower=GDD_BASE_C)
    w["gdd"] = ((tmax + tmin) / 2 - GDD_BASE_C).clip(lower=0)
    rows = []
    season_days = (pd.Timestamp(2001, SEASON_MONTHS[1] + 1, 1) - pd.Timestamp(2001, SEASON_MONTHS[0], 1)).days
    for (fid, year), g in w.groupby(["field_id", "year"]):
        g = g.sort_values("date")
        rows.append({
            "field_id": fid, "year": int(year),
            "season_rain_mm": g["PRECTOTCORR"].sum(),
            "season_gdd": g["gdd"].sum(),
            "hot_days": int((g["T2M_MAX"] >= HOT_DAY_C).sum()),
            "longest_dry_spell_days": _longest_run((g["PRECTOTCORR"] < DRY_DAY_MM).to_numpy()),
            "heavy_rain_days": int((g["PRECTOTCORR"] >= HEAVY_RAIN_MM).sum()),
            "season_tmean_c": g["T2M"].mean(),
            "complete": g["PRECTOTCORR"].notna().sum() >= season_days - 3,
        })
    return pd.DataFrame(rows, columns=cols)


def monthly_weather(weather: pd.DataFrame) -> pd.DataFrame:
    """Grower-wide monthly rain and mean temperature (mean over fields)."""
    if weather.empty:
        return pd.DataFrame(columns=["year", "month", "rain_mm", "tmean_c"])
    w = weather.assign(year=weather["date"].dt.year, month=weather["date"].dt.month)
    per_field = w.groupby(["field_id", "year", "month"]).agg(
        rain_mm=("PRECTOTCORR", "sum"), tmean_c=("T2M", "mean"), days=("date", "count")
    ).reset_index()
    per_field = per_field[per_field["days"] >= 28]
    return per_field.groupby(["year", "month"])[["rain_mm", "tmean_c"]].mean().reset_index()


# ------------------------------------------------------------------- soil
def _scale(v: float, lo: float, hi: float) -> float:
    if v is None or pd.isna(v):
        return np.nan
    return float(np.clip((v - lo) / (hi - lo), 0, 1))


def _ph_score(ph: float) -> float:
    if ph is None or pd.isna(ph):
        return np.nan
    lo, hi = PH_OPTIMUM
    if lo <= ph <= hi:
        return 1.0
    dist = lo - ph if ph < lo else ph - hi
    return float(np.clip(1 - dist, 0, 1))


def _drainage_score(cls: object) -> float:
    if cls is None or (isinstance(cls, float) and np.isnan(cls)):
        return np.nan
    return DRAINAGE_SCORES.get(str(cls).strip().lower(), np.nan)


def soil_health(soil: pd.DataFrame) -> pd.DataFrame:
    """Soil Health Score (0-100) from OM, AWS, pH, drainage and CEC.

    Missing components are dropped and the remaining weights rescaled, so a
    field with no CEC still gets a score; ``soil_score_parts`` says how many
    of the five parts were available.
    """
    if soil.empty:
        return soil.assign(soil_health_score=pd.Series(dtype=float))
    out = soil.copy()
    parts = pd.DataFrame({
        "om": [_scale(v, *OM_RANGE) for v in out["om_pct"]],
        "aws": [_scale(v, *AWS_RANGE) for v in out["aws_cm"]],
        "ph": [_ph_score(v) for v in out["ph"]],
        "drainage": [_drainage_score(v) for v in out["drainage_class"]],
        "cec": [_scale(v, *CEC_RANGE) for v in out["cec"]],
    }, index=out.index)
    w = pd.Series(SOIL_WEIGHTS)
    avail = parts.notna()
    weighted = (parts.fillna(0) * w).sum(axis=1)
    denom = (avail * w).sum(axis=1)
    out["soil_health_score"] = np.where(denom > 0, 100 * weighted / denom.replace(0, np.nan), np.nan)
    out["soil_score_parts"] = avail.sum(axis=1)
    for k in parts:
        out[f"soil_part_{k}"] = parts[k]
    # The weakest available part is the first thing to look at in the field.
    labels = {"om": "low organic matter", "aws": "low water-holding capacity",
              "ph": "pH outside 6.0-7.0", "drainage": "drainage", "cec": "low CEC"}
    out["soil_main_limit"] = [
        labels[parts.loc[i].idxmin()] if parts.loc[i].notna().any() and parts.loc[i].min() < 0.6 else "none"
        for i in out.index
    ]
    return out


# ------------------------------------------------------------------- NDVI
def ndvi_field_years(scenes: pd.DataFrame) -> pd.DataFrame:
    cols = ["field_id", "year", "peak_ndvi", "peak_date", "midseason_ndvi",
            "ndvi_spread_at_peak", "clear_scenes"]
    if scenes.empty:
        return pd.DataFrame(columns=cols)
    s = scenes[scenes["used"]].copy()
    m = s["date"].dt.month
    s = s[(m >= SEASON_MONTHS[0]) & (m <= SEASON_MONTHS[1])]
    rows = []
    for (fid, year), g in s.groupby(["field_id", "year"]):
        top = g.loc[g["ndvi_mean"].idxmax()]
        mid = g[g["date"].dt.month.isin([7, 8])]["ndvi_mean"]
        rows.append({"field_id": fid, "year": int(year), "peak_ndvi": top["ndvi_mean"],
                     "peak_date": top["date"].date().isoformat(),
                     "midseason_ndvi": mid.mean() if len(mid) else np.nan,
                     "ndvi_spread_at_peak": top["ndvi_p90"] - top["ndvi_p10"],
                     "clear_scenes": int(len(g))})
    return pd.DataFrame(rows, columns=cols)


def relative_ndvi(fy: pd.DataFrame) -> pd.DataFrame:
    """Peak NDVI minus the grower median for the same crop in the same year.

    Comparing within crop-year removes most of the corn-vs-soy and wet-vs-dry
    year differences, so what is left is closer to the field itself. When a
    crop has only one field that year the all-crop median is used instead.
    """
    out = fy.copy()
    if out.empty or out["peak_ndvi"].isna().all():
        out["ndvi_vs_peers"] = np.nan
        return out
    med_crop = out.groupby(["year", "crop_group"])["peak_ndvi"].transform("median")
    n_crop = out.groupby(["year", "crop_group"])["peak_ndvi"].transform("count")
    med_year = out.groupby("year")["peak_ndvi"].transform("median")
    out["ndvi_vs_peers"] = out["peak_ndvi"] - np.where(n_crop >= 2, med_crop, med_year)
    return out


# ------------------------------------------------------------- assemble
def build_tables(data: Integrated) -> dict[str, pd.DataFrame]:
    seasons = weather_seasons(data.weather)
    ndvi_fy = ndvi_field_years(data.ndvi_scenes)
    soil = soil_health(data.soil)

    # field-year table: CDL crop x weather season x NDVI
    fy = data.cdl.merge(seasons, on=["field_id", "year"], how="outer")
    fy = fy.merge(ndvi_fy, on=["field_id", "year"], how="outer")
    fy["crop_group"] = fy["crop_group"].fillna("No CDL")
    fy = relative_ndvi(fy)
    fy = fy.merge(data.fields[["field_id", "field_slug"]], on="field_id", how="left")
    fy = fy.sort_values(["field_slug", "year"]).reset_index(drop=True)

    # field table
    f = pd.DataFrame(data.fields.drop(columns="geometry"))
    f = f.merge(soil, on="field_id", how="left")
    g = fy.groupby("field_id")
    f = f.merge(g.agg(mean_peak_ndvi=("peak_ndvi", "mean"),
                      ndvi_vs_peers=("ndvi_vs_peers", "mean"),
                      mean_ndvi_spread=("ndvi_spread_at_peak", "mean"),
                      ndvi_years=("peak_ndvi", "count"),
                      mean_season_rain_mm=("season_rain_mm", "mean"),
                      mean_season_gdd=("season_gdd", "mean"),
                      mean_hot_days=("hot_days", "mean")).reset_index(),
                on="field_id", how="left")
    if len(data.cdl):
        rot = (data.cdl.sort_values("year").groupby("field_id")
               .apply(lambda d: " > ".join(f"{y % 100:02d} {c[:4]}" for y, c in zip(d["year"], d["crop_group"])),
                      include_groups=False)
               .rename("rotation"))
        last = data.cdl.sort_values("year").groupby("field_id").tail(1).set_index("field_id")
        f = f.merge(rot, left_on="field_id", right_index=True, how="left")
        f["latest_crop"] = f["field_id"].map(last["crop_name"])
        f["latest_cdl_year"] = f["field_id"].map(last["year"])
        corn_share = data.cdl.assign(c=data.cdl["crop_group"].eq("Corn")).groupby("field_id")["c"].mean()
        f["corn_share"] = f["field_id"].map(corn_share)
    # NDVI percentile across this grower's fields (0 = weakest, 100 = strongest)
    f["ndvi_percentile"] = f["ndvi_vs_peers"].rank(pct=True) * 100
    has_ndvi = f["ndvi_percentile"].notna()
    soil_s = f["soil_health_score"]
    f["field_intelligence_score"] = np.where(
        has_ndvi & soil_s.notna(),
        FIS_WEIGHTS["soil"] * soil_s + FIS_WEIGHTS["ndvi"] * f["ndvi_percentile"],
        np.where(soil_s.notna(), soil_s, f["ndvi_percentile"]))
    f["field_status"] = [_status(r, soil_s.median()) for r in f.itertuples()]
    f["recommendation"] = [_recommend(r) for r in f.itertuples()]
    f = f.sort_values("field_intelligence_score", ascending=False).reset_index(drop=True)
    f["rank"] = np.arange(1, len(f) + 1)

    gy = (seasons.groupby("year")[["season_rain_mm", "season_gdd", "hot_days",
                                   "longest_dry_spell_days", "heavy_rain_days", "season_tmean_c"]]
          .mean().reset_index()) if len(seasons) else seasons
    if len(seasons):
        gy["complete"] = seasons.groupby("year")["complete"].all().values
        nd = fy.groupby("year")["peak_ndvi"].mean()
        gy["mean_peak_ndvi"] = gy["year"].map(nd)
    return {"fields": f, "field_year": fy, "grower_year": gy,
            "monthly": monthly_weather(data.weather), "soil": soil}


def _status(r, soil_median: float) -> str:
    soil, nd = r.soil_health_score, r.ndvi_vs_peers
    if pd.isna(nd) and pd.isna(soil):
        return "No data"
    if pd.isna(nd):
        return "Soil only (no NDVI)"
    if pd.isna(soil):
        return "NDVI only (no soil)"
    good_soil = soil >= soil_median
    if nd >= 0 and good_soil:
        return "Strong"
    if nd >= 0:
        return "Outperforming its soil"
    if good_soil:
        return "Underperforming for its soil"
    return "At risk"


def _recommend(r) -> str:
    s = r.field_status
    limit = getattr(r, "soil_main_limit", "none")
    if s == "Strong":
        return "Keep current practices; use as the benchmark field."
    if s == "Outperforming its soil":
        tail = f" Watch {limit}." if isinstance(limit, str) and limit != "none" else ""
        return "Good crop response on weaker soil; protect it with cover crops or residue." + tail
    if s == "Underperforming for its soil":
        return "Soil is not the limit; scout for drainage tile, compaction, pests or stand issues."
    if s == "At risk":
        main = limit if isinstance(limit, str) and limit != "none" else "the weakest soil property"
        return f"First priority: address {main}, then consider variable-rate inputs."
    if s == "NDVI only (no soil)":
        return "Run the pipeline's soil step for this field to score its soil."
    if s == "Soil only (no NDVI)":
        return "Download Sentinel scenes for this field to compare crop response."
    return "Needs boundary, soil or NDVI inputs."


# --------------------------------------------------------------- findings
SOIL_CORR_VARS = {
    "om_pct": "organic matter", "aws_cm": "available water storage", "ph": "soil pH",
    "cec": "CEC", "clay_pct": "clay %", "soil_health_score": "Soil Health Score",
}


def correlations(tables: dict) -> pd.DataFrame:
    """Spearman rank correlation of each soil variable with NDVI vs peers,
    one point per field. NDVI vs peers already removes crop and year, and
    weather is shared across fields, so weather is not included here."""
    f = tables["fields"]
    rows = []
    for col, label in SOIL_CORR_VARS.items():
        if col not in f:
            continue
        d = f[["ndvi_vs_peers", col]].dropna()
        if len(d) < 6 or d[col].nunique() < 3:
            continue
        rho, p = stats.spearmanr(d["ndvi_vs_peers"], d[col])
        if np.isnan(rho):
            continue
        rows.append({"variable": col, "label": label, "rho": rho, "p_value": p, "n": len(d)})
    return pd.DataFrame(rows).sort_values("rho", key=np.abs, ascending=False) if rows else \
        pd.DataFrame(columns=["variable", "label", "rho", "p_value", "n"])


def at_risk_boundary_caveat(fields: pd.DataFrame) -> str | None:
    """Boundary caveat when every at-risk field shares one boundary source."""
    risk = fields[fields["field_status"] == "At risk"]
    others = fields[fields["field_status"] != "At risk"]
    if risk.empty or others.empty or "boundary_source" not in fields:
        return None
    src = risk["boundary_source"].dropna()
    if len(src) != len(risk) or src.nunique() != 1:
        return None
    source = src.iloc[0]
    return (f"All {len(risk)} fields at risk share the same boundary source ({source}); "
            f"their average size is {risk['acres'].mean():,.0f} acres vs "
            f"{others['acres'].mean():,.0f} acres for the other fields. Those boundaries may include "
            "non-crop area (farmstead, trees, grass waterways) that lowers field-mean NDVI, so check "
            "those boundaries before acting.")


def findings(data: Integrated, tables: dict, corr: pd.DataFrame) -> list[str]:
    f, fy, gy = tables["fields"], tables["field_year"], tables["grower_year"]
    out: list[str] = []
    n, acres = len(f), f["acres"].sum()
    out.append(f"{data.grower} has {n} fields covering {acres:,.0f} acres.")
    if f["field_intelligence_score"].notna().sum() >= 2:
        best, worst = f.iloc[0], f.dropna(subset=["field_intelligence_score"]).iloc[-1]
        out.append(f"Strongest field: {best['field_slug']} (Field Intelligence Score "
                   f"{best['field_intelligence_score']:.0f}). Weakest: {worst['field_slug']} "
                   f"({worst['field_intelligence_score']:.0f}), status “{worst['field_status']}”.")
    risk = f[f["field_status"] == "At risk"]
    if len(risk):
        out.append(f"{len(risk)} field(s) are at risk, with both below-median soil and below-peer NDVI: "
                   + ", ".join(risk["field_slug"].head(6)) + ".")
        caveat = at_risk_boundary_caveat(f)
        if caveat:
            out.append(caveat)
    not_risk = f[(f["field_status"] != "At risk") & f["ndvi_vs_peers"].notna()]
    if len(not_risk) >= 2:
        lo, hi = not_risk["ndvi_vs_peers"].min(), not_risk["ndvi_vs_peers"].max()
        out.append(f"Among the {len(not_risk)} fields not at risk, NDVI vs peers ranges only from "
                   f"{lo:+.3f} to {hi:+.3f} (spread {hi - lo:.3f}), so their ranks are close and small "
                   "rank differences between them should not drive decisions.")
    under = f[f["field_status"] == "Underperforming for its soil"]
    if len(under):
        out.append(f"{len(under)} field(s) have good soil but below-peer NDVI, so management, "
                   "drainage or pests are more likely limits than soil: "
                   + ", ".join(under["field_slug"].head(6)) + ".")
    s = f["soil_health_score"].dropna()
    if len(s) >= 2:
        lim = f["soil_main_limit"].value_counts()
        lim = lim[lim.index != "none"]
        tail = f" The most common soil limit is {lim.index[0]} ({lim.iloc[0]} fields)." if len(lim) else ""
        out.append(f"Soil Health Scores range from {s.min():.0f} to {s.max():.0f} "
                   f"(median {s.median():.0f}).{tail}")
    if len(gy) and gy["season_rain_mm"].notna().any():
        g = gy[gy["complete"]] if "complete" in gy else gy
        if len(g) >= 2:
            wet, dry = g.loc[g["season_rain_mm"].idxmax()], g.loc[g["season_rain_mm"].idxmin()]
            span = f"{int(g['year'].min())}–{int(g['year'].max())}"
            txt = (f"Across {len(g)} seasons ({span}), May–September rainfall ranged from "
                   f"{dry['season_rain_mm']:.0f} mm in {int(dry['year'])} to "
                   f"{wet['season_rain_mm']:.0f} mm in {int(wet['year'])}.")
            if "mean_peak_ndvi" in g and g["mean_peak_ndvi"].notna().sum() >= 2:
                gn = g.dropna(subset=["mean_peak_ndvi"])
                lo = gn.loc[gn["mean_peak_ndvi"].idxmin()]
                txt += (f" The lowest average peak NDVI was in {int(lo['year'])} "
                        f"({lo['mean_peak_ndvi']:.2f}, {lo['season_rain_mm']:.0f} mm, "
                        f"{lo['hot_days']:.0f} hot days).")
            out.append(txt)
    if len(corr):
        top = corr.head(3)
        parts = [f"{r.label} (ρ = {r.rho:+.2f}, n = {r.n})" for r in top.itertuples()]
        n_fields = int(corr["n"].max())
        out.append(f"Soil variables most linked to NDVI vs peers (which already removes crop and year, "
                   f"one point per field, n = {n_fields}): " + "; ".join(parts)
                   + f". These are rank correlations from only {n_fields} fields, so treat them as a hint, not a cause.")
    sp = f.dropna(subset=["mean_ndvi_spread"])
    if len(sp) >= 2:
        v = sp.loc[sp["mean_ndvi_spread"].idxmax()]
        out.append(f"{v['field_slug']} has the most uneven canopy (NDVI P90–P10 spread "
                   f"{v['mean_ndvi_spread']:.2f} at peak), a candidate for zone sampling or variable-rate inputs.")
    if fy["peak_ndvi"].isna().all():
        out.append("No Sentinel NDVI was found for this grower, so crop-health findings are missing.")
    return out
