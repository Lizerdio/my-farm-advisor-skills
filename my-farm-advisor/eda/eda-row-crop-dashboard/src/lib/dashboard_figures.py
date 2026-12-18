"""Plotly figures for the Row Crop Intelligence dashboard.

Colours follow one fixed, colour-blind-checked palette: crops always keep the
same colour, map magnitudes use Viridis (a blue ramp on charts), "above/below
peers" uses a red-tan-blue diverging scale, and field status uses reserved
status colours that always come with a text label.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.colors import sequential
from plotly.subplots import make_subplots

from .dashboard_data import Integrated
from .dashboard_metrics import SOIL_WEIGHTS

FONT = "Inter, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
CROP_COLORS = {"Corn": SERIES[0], "Soybeans": SERIES[1], "Wheat": SERIES[2],
               "Hay/Pasture": SERIES[3], "Alfalfa": SERIES[4], "Other": "#9c9c9c",
               "Unknown": "#cfcfcf", "No CDL": "#cfcfcf"}
STATUS_COLORS = {"Strong": "#0aac23", "Outperforming its soil": "#257de0",
                 "Underperforming for its soil": "#fbb315", "At risk": "#dc3c3d",
                 "Soil only (no NDVI)": "#9c9c9c", "NDVI only (no soil)": "#9c9c9c", "No data": "#cfcfcf"}
STATUS_SYMBOLS = {"Strong": "circle", "Outperforming its soil": "diamond",
                  "Underperforming for its soil": "square", "At risk": "x",
                  "Soil only (no NDVI)": "circle-open", "NDVI only (no soil)": "circle-open", "No data": "circle-open"}
BLUE_SEQ = [[0, "#cce3fd"], [0.25, "#84b9f3"], [0.5, "#338ced"], [0.75, "#1b64be"], [1, "#0e3d7e"]]
VIRIDIS = [[i / (len(sequential.Viridis) - 1), c] for i, c in enumerate(sequential.Viridis)]
DIVERGING = [[0, "#dc3c3d"], [0.25, "#ef9a9a"], [0.5, "#f4e4c1"], [0.75, "#84b9f3"], [1, "#1b64be"]]


def _style(fig: go.Figure, height: int, **kw) -> go.Figure:
    fig.update_layout(
        height=height, font=dict(family=FONT, size=13, color=TEXT),
        paper_bgcolor="white", plot_bgcolor="white",
        margin=dict(l=60, r=20, t=40, b=50), hoverlabel=dict(font_family=FONT),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title_text=""), **kw)
    fig.update_xaxes(showgrid=False, linecolor="#bdbdbd", ticks="outside", tickcolor="#bdbdbd",
                     title_font_color=TEXT2)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor="#bdbdbd", title_font_color=TEXT2)
    return fig


def _empty(msg: str, height: int = 240) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=msg, showarrow=False, font=dict(color=TEXT2, size=14),
                       xref="paper", yref="paper", x=0.5, y=0.5)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _style(fig, height)


# ------------------------------------------------------------------- map
MAP_LAYERS = [
    # column, title, colorscale, symmetric?, format
    ("field_intelligence_score", "Field Intelligence Score (0-100)", VIRIDIS, False, ".0f"),
    ("soil_health_score", "Soil Health Score (0-100)", VIRIDIS, False, ".0f"),
    ("ndvi_vs_peers", "Peak NDVI vs peers (same crop & year)", DIVERGING, True, "+.03f"),
    ("mean_ndvi_spread", "Within-field NDVI spread (P90-P10)", VIRIDIS, False, ".2f"),
    ("om_pct", "Organic matter, 0-30 cm (%)", VIRIDIS, False, ".1f"),
    ("aws_cm", "Available water storage, 0-100 cm (cm)", VIRIDIS, False, ".1f"),
]


MAP_HEIGHT = 650
MAP_TOP = 46
MAP_PAD = 28


def field_map(data: Integrated, fields: pd.DataFrame) -> go.Figure:
    gdf = data.fields[["field_id", "geometry"]].merge(fields, on="field_id")
    geojson = json.loads(gdf[["field_id", "geometry"]].to_json())
    layers = [l for l in MAP_LAYERS if l[0] in gdf and gdf[l[0]].notna().any()]
    if not layers:
        return _empty("No field scores to map")
    custom = np.stack([
        gdf["rank"].astype(int), gdf["field_slug"], gdf["acres"].round(1),
        gdf["latest_crop"].fillna("–") if "latest_crop" in gdf else ["–"] * len(gdf),
        gdf["soil_health_score"].round(0), gdf["ndvi_vs_peers"].round(3), gdf["field_status"],
        gdf["drainage_class"].fillna("–"),
    ], axis=-1)
    hover = ("<b>%{customdata[1]}</b> · rank %{customdata[0]}<br>%{customdata[2]} ac · latest crop %{customdata[3]}"
             "<br>Soil Health Score %{customdata[4]}<br>NDVI vs peers %{customdata[5]}"
             "<br>Drainage: %{customdata[7]}<br>Status: %{customdata[6]}<extra></extra>")

    def zrange(col, sym):
        v = gdf[col].dropna()
        if sym:
            m = max(abs(v.min()), abs(v.max()), 1e-3)
            return -m, m
        return float(v.min()), float(v.max()) if v.max() > v.min() else float(v.min()) + 1

    col, title, cs, sym, fmt = layers[0]
    zmin, zmax = zrange(col, sym)
    fig = go.Figure(go.Choroplethmap(
        geojson=geojson, featureidkey="properties.field_id", locations=gdf["field_id"],
        z=gdf[col], colorscale=cs, zmin=zmin, zmax=zmax,
        marker=dict(line=dict(color="#333333", width=0.8), opacity=1.0),
        customdata=custom, hovertemplate=hover,
        colorbar=dict(title=dict(text=title, side="right"), thickness=12, len=0.8)))
    buttons = []
    for col, title, cs, sym, fmt in layers:
        zmin, zmax = zrange(col, sym)
        buttons.append(dict(label=title.split(" (")[0], method="restyle",
                            args=[{"z": [gdf[col].tolist()], "colorscale": [cs], "zmin": [zmin],
                                   "zmax": [zmax], "colorbar.title.text": [title]}, [0]]))
    minx, miny, maxx, maxy = data.fields.total_bounds

    def _merc_y(lat: float) -> float:
        return float(np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)))

    # Fit the full latitude span in Mercator pixels inside the map subplot,
    # leaving a small clear margin above and below the outermost fields.
    merc_span = _merc_y(maxy) - _merc_y(miny)
    usable = MAP_HEIGHT - MAP_TOP - 2 * MAP_PAD
    zoom = float(np.clip(np.log2(usable / (512 * merc_span / (2 * np.pi))), 3, 15))
    center_lat = float(np.degrees(2 * np.arctan(np.exp((_merc_y(miny) + _merc_y(maxy)) / 2)) - np.pi / 2))
    # Small centroid dots, scaled down on tiny fields so the fill stays visible.
    bounds = gdf.geometry.bounds
    px_per_merc = 512 * 2 ** zoom / (2 * np.pi)
    dx = np.radians(bounds.maxx - bounds.minx) * px_per_merc
    dy = (np.log(np.tan(np.pi / 4 + np.radians(bounds.maxy) / 2))
          - np.log(np.tan(np.pi / 4 + np.radians(bounds.miny) / 2))) * px_per_merc
    dot_size = np.clip(0.42 * np.minimum(dx, dy), 1.5, 4.0).tolist()
    centroids = gdf.geometry.to_crs(5070).centroid.to_crs(4326)
    fig.add_trace(go.Scattermap(
        lon=centroids.x, lat=centroids.y, mode="markers",
        marker=dict(size=dot_size, color="#333333", opacity=1.0), customdata=custom, hovertemplate=hover,
        showlegend=False, name=""))
    esri_tiles = ["https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/"
                  "World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"]
    fig.update_layout(
        map=dict(style="white-bg", center=dict(lon=(minx + maxx) / 2, lat=center_lat), zoom=zoom,
                 layers=[dict(sourcetype="raster", source=esri_tiles, type="raster",
                              sourceattribution="Tiles © Esri — Esri, HERE, Garmin, © OpenStreetMap contributors",
                              below="traces", minzoom=0, maxzoom=16, opacity=1)]),
        updatemenus=[dict(buttons=buttons, direction="down", x=0, y=1.0, xanchor="left", yanchor="bottom",
                          bgcolor="white", bordercolor="#bdbdbd", showactive=True)])
    fig = _style(fig, MAP_HEIGHT)
    fig.update_layout(margin=dict(l=0, r=0, t=MAP_TOP, b=0))
    return fig


# ------------------------------------------------------------- NDVI
def ndvi_heatmap(fy: pd.DataFrame, fields: pd.DataFrame) -> go.Figure:
    d = fy.dropna(subset=["peak_ndvi"])
    if d.empty:
        return _empty("No Sentinel NDVI found for this grower")
    order = fields.sort_values("rank")["field_slug"].tolist()
    order = [f for f in order if f in set(d["field_slug"])]
    years = sorted(d["year"].unique())
    z = d.pivot(index="field_slug", columns="year", values="peak_ndvi").reindex(index=order, columns=years)
    crop = d.pivot(index="field_slug", columns="year", values="crop_group").reindex(index=order, columns=years)
    fig = go.Figure(go.Heatmap(
        z=z.values, x=[str(y) for y in years], y=order, colorscale=BLUE_SEQ, xgap=2, ygap=2,
        customdata=crop.fillna("–").values,
        hovertemplate="<b>%{y}</b> · %{x}<br>Peak NDVI %{z:.2f}<br>Crop %{customdata}<extra></extra>",
        colorbar=dict(title="Peak NDVI", thickness=12)))
    fig.update_yaxes(autorange="reversed", title="Field (ranked best to weakest)")
    fig.update_xaxes(title="Season", type="category")
    return _style(fig, max(320, 22 * len(order) + 120))


def ndvi_curves(scenes: pd.DataFrame, fy: pd.DataFrame, fields: pd.DataFrame) -> go.Figure:
    s = scenes[scenes["used"]].copy() if len(scenes) else scenes
    if s.empty:
        return _empty("No clear Sentinel scenes to plot")
    s = s.merge(fields[["field_id", "field_slug"]], on="field_id")
    s = s.merge(fy[["field_id", "year", "crop_group"]], on=["field_id", "year"], how="left")
    s["crop_group"] = s["crop_group"].fillna("No CDL")
    years = sorted(s["year"].unique())
    fig = go.Figure()
    vis_by_year = []
    for y in years:
        sy = s[s["year"] == y]
        shown: set[str] = set()
        idx = []
        for (slug, crop), g in sy.groupby(["field_slug", "crop_group"]):
            g = g.sort_values("date")
            fig.add_trace(go.Scatter(
                x=g["date"].dt.strftime("2000-%m-%d"), y=g["ndvi_mean"], mode="lines+markers",
                line=dict(width=1.5, color=CROP_COLORS.get(crop, "#9c9c9c")), marker=dict(size=6),
                opacity=0.75, name=crop, legendgroup=crop, showlegend=crop not in shown, visible=(y == years[-1]),
                customdata=g["date"].dt.strftime("%b %d, %Y"),
                hovertemplate=f"<b>{slug}</b> ({crop})<br>%{{customdata}}<br>NDVI %{{y:.2f}}<extra></extra>"))
            shown.add(crop)
            idx.append(len(fig.data) - 1)
        vis_by_year.append(idx)
    buttons = []
    for y, idx in zip(years, vis_by_year):
        vis = [i in idx for i in range(len(fig.data))]
        buttons.append(dict(label=str(y), method="update", args=[{"visible": vis}]))
    fig.update_layout(updatemenus=[dict(buttons=buttons, active=len(years) - 1, direction="right",
                                        type="buttons", x=1, xanchor="right", y=1.12, yanchor="bottom")])
    fig.update_xaxes(title="Date in season", tickformat="%b", range=["2000-03-15", "2000-11-15"])
    fig.update_yaxes(title="Field-mean NDVI (clear scenes)", range=[0, 1])
    return _style(fig, 420)


def quadrant(fields: pd.DataFrame) -> go.Figure:
    d = fields.dropna(subset=["soil_health_score", "ndvi_vs_peers"])
    if len(d) < 2:
        return _empty("Needs soil and NDVI for at least two fields")
    fig = go.Figure()
    for status, g in d.groupby("field_status"):
        fig.add_trace(go.Scatter(
            x=g["soil_health_score"], y=g["ndvi_vs_peers"], mode="markers+text" if status == "At risk" else "markers",
            name=status, text=g["field_slug"] if status == "At risk" else None, textposition="top center",
            textfont=dict(size=11, color=TEXT2),
            marker=dict(size=np.clip(np.sqrt(g["acres"].fillna(40)) * 1.6, 9, 30),
                        color=STATUS_COLORS.get(status, "#9c9c9c"), symbol=STATUS_SYMBOLS.get(status, "circle"),
                        line=dict(color="white", width=2)),
            customdata=np.stack([g["field_slug"], g["acres"], g["soil_main_limit"].fillna("none")], axis=-1),
            hovertemplate="<b>%{customdata[0]}</b> · %{customdata[1]:.0f} ac<br>Soil Health Score %{x:.0f}"
                          "<br>NDVI vs peers %{y:+.3f}<br>Main soil limit: %{customdata[2]}<extra></extra>"))
    med = d["soil_health_score"].median()
    fig.add_vline(x=med, line=dict(color="#9c9c9c", dash="dot", width=1))
    fig.add_hline(y=0, line=dict(color="#9c9c9c", dash="dot", width=1))
    fig.add_annotation(x=med, y=1, yref="paper", text=f"median soil score {med:.0f}", showarrow=False,
                       xanchor="left", yanchor="top", font=dict(color=TEXT2, size=11))
    xlo, xhi = d["soil_health_score"].min(), d["soil_health_score"].max()
    span = max(float(xhi - xlo), 1.0)
    # Leave room for the at-risk field labels beside the plot edges.
    pad = max(span * 0.35, 4.0)
    fig.update_xaxes(title="Soil Health Score (0-100)", range=[max(0.0, float(xlo) - pad), min(100.0, float(xhi) + pad * 0.5)])
    fig.update_yaxes(title="Peak NDVI vs peers (same crop & year)")
    return _style(fig, 440)


# ---------------------------------------------------------- weather
def weather_seasons(gy: pd.DataFrame) -> go.Figure:
    if gy.empty:
        return _empty("No weather found for this grower")
    g = gy.copy()
    g["label"] = g["year"].astype(str) + np.where(g.get("complete", True), "", " (partial)")
    panels = [("season_rain_mm", "May–Sep rainfall (mm)", SERIES[0]),
              ("season_gdd", "Growing degree days (base 10 °C)", SERIES[1]),
              ("hot_days", "Hot days (Tmax ≥ 32 °C)", SERIES[7]),
              ("longest_dry_spell_days", "Longest dry spell (days < 1 mm)", SERIES[3])]
    fig = make_subplots(rows=1, cols=4, subplot_titles=[p[1] for p in panels], horizontal_spacing=0.06)
    for i, (col, title, color) in enumerate(panels, start=1):
        full = g[g.get("complete", True)] if "complete" in g else g
        mean = full[col].mean()
        fig.add_trace(go.Bar(x=g["label"], y=g[col], marker_color=color, marker_line_width=0,
                             name=title, showlegend=False,
                             hovertemplate="%{x}<br>" + title + ": %{y:.0f}<extra></extra>"), row=1, col=i)
        if pd.notna(mean):
            fig.add_hline(y=mean, line=dict(color=TEXT2, dash="dot", width=1), row=1, col=i,
                          annotation_text=f"avg {mean:.0f}", annotation_font_size=10,
                          annotation_font_color=TEXT2, annotation_position="top left")
    fig.update_annotations(font_size=12)
    fig = _style(fig, 330)
    fig.update_xaxes(type="category", tickangle=-45)
    fig.update_layout(bargap=0.25)
    return fig


def monthly_rain(monthly: pd.DataFrame) -> go.Figure:
    if monthly.empty:
        return _empty("No monthly weather")
    m = monthly[(monthly["month"] >= 4) & (monthly["month"] <= 10)]
    years = sorted(m["year"].unique())
    recent = years[-5:]
    clim = m.groupby("month")["rain_mm"].mean()
    months = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct"]
    fig = go.Figure()
    for y in years:
        if y in recent:
            continue
        g = m[m["year"] == y]
        fig.add_trace(go.Scatter(x=[months[i - 4] for i in g["month"]], y=g["rain_mm"], mode="lines",
                                 line=dict(color="#d6d6d6", width=1), name=str(y), showlegend=False,
                                 hovertemplate=f"{y} %{{x}}: %{{y:.0f}} mm<extra></extra>"))
    for i, y in enumerate(recent):
        g = m[m["year"] == y]
        fig.add_trace(go.Scatter(x=[months[k - 4] for k in g["month"]], y=g["rain_mm"], mode="lines+markers",
                                 line=dict(color=SERIES[i], width=2), marker=dict(size=7), name=str(y),
                                 hovertemplate=f"{y} %{{x}}: %{{y:.0f}} mm<extra></extra>"))
    fig.add_trace(go.Scatter(x=[months[k - 4] for k in clim.index], y=clim.values, mode="lines",
                             line=dict(color=TEXT, width=2, dash="dash"), name=f"{years[0]}–{years[-1]} average",
                             hovertemplate="Average %{x}: %{y:.0f} mm<extra></extra>"))
    fig.update_yaxes(title="Monthly rainfall (mm, mean of fields)")
    return _style(fig, 380)


# ------------------------------------------------------------- soil
def soil_scores(fields: pd.DataFrame) -> go.Figure:
    d = fields.dropna(subset=["soil_health_score"]).sort_values("soil_health_score")
    if d.empty:
        return _empty("No SSURGO soil found for this grower")
    labels = {"om": "Organic matter", "aws": "Water storage", "ph": "pH", "drainage": "Drainage", "cec": "CEC"}
    fig = go.Figure()
    for i, (k, w) in enumerate(SOIL_WEIGHTS.items()):
        part = d[f"soil_part_{k}"]
        # contribution in score points, rescaled the same way as the score
        avail_w = sum(SOIL_WEIGHTS[j] * d[f"soil_part_{j}"].notna() for j in SOIL_WEIGHTS)
        pts = 100 * part.fillna(0) * w / avail_w.replace(0, np.nan)
        fig.add_trace(go.Bar(y=d["field_slug"], x=pts, orientation="h", name=labels[k],
                             marker_color=SERIES[i], marker_line_color="white", marker_line_width=2,
                             customdata=part.round(2),
                             hovertemplate="<b>%{y}</b><br>" + labels[k] +
                                           ": %{x:.1f} pts (part score %{customdata})<extra></extra>"))
    fig.add_trace(go.Scatter(y=d["field_slug"], x=d["soil_health_score"] + 1.5, mode="text",
                             text=d["soil_health_score"].round(0).astype(int).astype(str),
                             textposition="middle right", showlegend=False, hoverinfo="skip",
                             textfont=dict(color=TEXT, size=11)))
    fig.update_layout(barmode="stack")
    fig.update_xaxes(title="Soil Health Score (points from each property)", range=[0, 108])
    return _style(fig, max(320, 22 * len(d) + 120))


def rotation(cdl: pd.DataFrame, fields: pd.DataFrame) -> go.Figure:
    if cdl.empty:
        return _empty("No CDL crop tables found")
    d = cdl.merge(fields[["field_id", "field_slug", "rank"]], on="field_id")
    groups = [g for g in CROP_COLORS if g in set(d["crop_group"])]
    code = {g: i for i, g in enumerate(groups)}
    order = d.drop_duplicates("field_slug").sort_values("rank")["field_slug"].tolist()
    years = sorted(d["year"].unique())
    z = d.pivot(index="field_slug", columns="year", values="crop_group").reindex(index=order, columns=years)
    pct = d.pivot(index="field_slug", columns="year", values="crop_pct").reindex(index=order, columns=years)
    n = max(len(groups), 1)
    cs = []
    for g, i in code.items():
        cs += [[i / n, CROP_COLORS[g]], [(i + 1) / n, CROP_COLORS[g]]]
    fig = go.Figure(go.Heatmap(
        z=z.replace(code).astype(float).values, x=[str(y) for y in years], y=order, colorscale=cs,
        zmin=0, zmax=n, xgap=2, ygap=2, showscale=False,
        customdata=np.dstack([z.fillna("–").values, pct.round(0).fillna(0).values]),
        hovertemplate="<b>%{y}</b> · %{x}<br>%{customdata[0]} (%{customdata[1]}% of field)<extra></extra>"))
    for g in groups:  # legend entries
        fig.add_trace(go.Scatter(x=[None], y=[None], mode="markers", name=g,
                                 marker=dict(size=12, symbol="square", color=CROP_COLORS[g])))
    fig.update_yaxes(autorange="reversed", title="Field (ranked best to weakest)")
    fig.update_xaxes(type="category", title="CDL year")
    return _style(fig, max(320, 22 * len(order) + 120))
