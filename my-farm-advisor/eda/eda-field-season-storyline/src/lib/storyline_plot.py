"""Four aligned panels on one shared date axis, plus a generated caption block."""
from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .storyline_metrics import THRESHOLDS, Event  # noqa: E402

DPI = 150
C = {
    "ndvi": "#2f7d32", "ndvi_band": "#a5d6a7", "ndvi_drop": "#9e9e9e",
    "rain": "#1e88e5", "rain_cum": "#0d47a1", "ref": "#b0bec5",
    "tmax": "#e53935", "tmin": "#1e88e5", "tmean": "#424242", "tband": "#ffcdd2",
    "gdd": "#ef6c00", "event": "#6a1b9a", "dry": "#fff3cd", "hot": "#ffebee",
    "cool": "#e3f2fd", "text": "#212121", "muted": "#616161",
}


def _box(ax, x, y, text, color=C["event"], ha="center", va="bottom", dy=0, dx=0):
    return ax.annotate(text, xy=(x, y), xytext=(dx, 10 + dy), textcoords="offset points",
                       ha=ha, va=va, fontsize=7.5, color=color,
                       bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=color, lw=0.6, alpha=0.9),
                       arrowprops=dict(arrowstyle="-", color=color, lw=0.6))


def _stack_callouts(fig, ax, annotations, step: float = 12.0, max_steps: int = 6) -> None:
    """Keep callout boxes from overlapping each other inside one axes.

    Tries the current offset first, then progressively larger up/down offsets,
    and accepts the first position that stays inside the axes and does not
    overlap a callout already placed. This is what keeps nearby hot-spell
    labels (e.g. late August 2021) readable without letting them run into the
    legend above the panel.
    """
    if not annotations:
        return
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    axes_box = ax.get_window_extent(renderer)
    placed = []
    for ann in annotations:
        x0, y0 = ann.get_position()
        candidates = [0.0]
        for k in range(1, max_steps + 1):
            candidates.extend([k * step, -k * step])
        chosen = None
        for delta in candidates:
            ann.set_position((x0, y0 + delta))
            box = ann.get_window_extent(renderer)
            if box.y0 < axes_box.y0 + 1 or box.y1 > axes_box.y1 - 1:
                continue
            if any(box.overlaps(other) for other in placed):
                continue
            chosen = box
            break
        if chosen is None:
            ann.set_position((x0, y0))
            chosen = ann.get_window_extent(renderer)
        placed.append(chosen)


def draw_dashboard(*, title: str, subtitle: str, daily: pd.DataFrame, ndvi: pd.DataFrame,
                   ref: pd.DataFrame, events: list[Event], captions: list[Event],
                   gdd_start: pd.Timestamp, footer: str, out_path: Path, dpi: int = DPI) -> Path:
    t = THRESHOLDS
    lo, hi = daily["date"].min(), daily["date"].max()
    fig = plt.figure(figsize=(11, 13.5))
    gs = fig.add_gridspec(4, 1, height_ratios=[1.15, 1, 1, 0.9], hspace=0.2,
                          left=0.08, right=0.9, top=0.925, bottom=0.235)
    axes = [fig.add_subplot(gs[0])]
    for k in range(1, 4):
        axes.append(fig.add_subplot(gs[k], sharex=axes[0]))
    ax_ndvi, ax_p, ax_t, ax_g = axes
    ax_cap = fig.add_axes([0.08, 0.015, 0.84, 0.19])
    ax_cap.axis("off")

    fig.suptitle(title, x=0.08, ha="left", fontsize=14, fontweight="bold", y=0.985)
    fig.text(0.08, 0.952, subtitle, fontsize=9, color=C["muted"], ha="left")

    # Shaded event windows shared across panels so the eye can scan down.
    for e in events:
        if e.kind in ("dry_spell", "hot_spell", "cool_spell"):
            col = {"dry_spell": C["dry"], "hot_spell": C["hot"], "cool_spell": C["cool"]}[e.kind]
            for ax in axes:
                ax.axvspan(e.start - pd.Timedelta(hours=12), e.end + pd.Timedelta(hours=12),
                           color=col, zorder=0, lw=0)
    for ax in axes:
        ax.axvline(gdd_start, color=C["muted"], lw=0.7, ls=":", zorder=1)

    # 1. NDVI ----------------------------------------------------------------
    used = ndvi[ndvi["used"]] if not ndvi.empty else ndvi
    dropped = ndvi[~ndvi["used"]] if not ndvi.empty else ndvi
    if not used.empty:
        ax_ndvi.fill_between(used["date"], used["ndvi_p10"], used["ndvi_p90"],
                             color=C["ndvi_band"], alpha=0.55, lw=0, label="field P10–P90")
        ax_ndvi.plot(used["date"], used["ndvi_mean"], "-o", color=C["ndvi"], ms=5, lw=1.8,
                     label=f"Sentinel-2 field mean ({len(used)} clear scenes)")
    if not dropped.empty:
        ax_ndvi.scatter(dropped["date"], dropped["ndvi_mean"].fillna(0.05), marker="x",
                        color=C["ndvi_drop"], s=28, zorder=3,
                        label=f"left out: <{50}% clear ({len(dropped)})")
    ax_ndvi.set_ylim(-0.05, 1.0)
    ax_ndvi.set_ylabel("NDVI")
    ax_ndvi.set_title("1 · Vegetation (Sentinel-2 NDVI)", loc="left", fontsize=10)
    nd_events = [e for e in events if e.panel == "NDVI" and e.kind != "ndvi_gap"]
    for k, e in enumerate(sorted(nd_events, key=lambda e: e.end)):
        row = used[used["date"] == e.end]
        if row.empty:
            continue
        y = float(row["ndvi_mean"].iloc[0])
        # Keep high-canopy labels below the point so they cannot run into the
        # legend that sits above the panel (e.g. a 0.86 peak in 2021).
        if e.kind == "ndvi_dip":
            dy, va = -38, "top"
        elif y > 0.75:
            dy, va = -16, "top"
        else:
            dy, va = (k % 2) * 12, "bottom"
        _box(ax_ndvi, e.end, y, e.label, dy=dy, va=va)
    for e in events:
        if e.kind == "ndvi_gap":
            ax_ndvi.axvspan(e.start, e.end, ymin=0, ymax=0.05, color=C["ndvi_drop"], alpha=0.5, lw=0)
            ax_ndvi.text(e.start + (e.end - e.start) / 2, 0.0, f"no clear scene {int(e.value)} d",
                         ha="center", va="bottom", fontsize=7, color=C["muted"])
    ax_ndvi.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=7.5, frameon=False, ncol=3, borderaxespad=0.2)

    # 2. Precipitation ---------------------------------------------------------
    ax_p.bar(daily["date"], daily["precip_mm"], width=1.0, color=C["rain"], label="daily rain")
    ax_p.set_ylabel("mm / day")
    ax_p.set_title("2 · Precipitation", loc="left", fontsize=10)
    ax_p.axhline(t["heavy_rain_mm"], color=C["rain"], lw=0.6, ls="--",
                 label=f"heavy rain ({t['heavy_rain_mm']:.0f} mm)")
    pmax = max(float(daily["precip_mm"].max() or 0), t["heavy_rain_mm"]) * 1.35
    ax_p.set_ylim(0, pmax)
    ax_pc = ax_p.twinx()
    if not ref.empty:
        rd = lo + pd.to_timedelta(ref["doy"], unit="D")
        ax_pc.fill_between(rd, ref["precip_lo"], ref["precip_hi"], color=C["ref"], alpha=0.35,
                           lw=0, label=f"other years range (n={int(ref['n_years'].max())})")
    ax_pc.plot(daily["date"], daily["precip_cum"], color=C["rain_cum"], lw=1.6,
               label="cumulative (right)")
    ax_pc.set_ylabel("cumulative mm", color=C["rain_cum"])
    ax_pc.tick_params(axis="y", colors=C["rain_cum"])
    for k, e in enumerate(sorted([e for e in events if e.panel == "Precipitation"],
                                 key=lambda e: -e.rank)[:4]):
        if e.kind in ("heavy_rain", "wet_spell"):
            y = float(daily.loc[daily["date"] == e.end, "precip_mm"].iloc[0])
            _box(ax_p, e.end, y, e.label, color=C["rain_cum"], dy=(k % 2) * 10)
        elif e.kind == "dry_spell":
            mid = e.start + (e.end - e.start) / 2
            ax_p.text(mid, pmax * 0.9, e.label, ha="center", va="top", fontsize=7.5,
                      color="#8d6e00")
    h1, l1 = ax_p.get_legend_handles_labels()
    h2, l2 = ax_pc.get_legend_handles_labels()
    ax_p.legend(h1 + h2, l1 + l2, loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=7.5, frameon=False, ncol=4, borderaxespad=0.2)

    # 3. Temperature -----------------------------------------------------------
    ax_t.fill_between(daily["date"], daily["T2M_MIN"], daily["T2M_MAX"], color=C["tband"],
                      lw=0, label="daily range")
    ax_t.plot(daily["date"], daily["T2M_MAX"], color=C["tmax"], lw=0.8, label="Tmax")
    ax_t.plot(daily["date"], daily["T2M_MIN"], color=C["tmin"], lw=0.8, label="Tmin")
    ax_t.plot(daily["date"], daily["T2M"], color=C["tmean"], lw=1.0, label="Tmean")
    ax_t.axhline(t["hot_day_c"], color=C["tmax"], lw=0.6, ls="--")
    ax_t.axhline(t["frost_c"], color=C["tmin"], lw=0.6, ls="--")
    ax_t.text(hi, t["hot_day_c"], f" {t['hot_day_c']:.0f}°C", va="center", fontsize=7,
              color=C["tmax"], clip_on=False)
    ax_t.text(hi, t["frost_c"], f" {t['frost_c']:.0f}°C", va="center", fontsize=7,
              color=C["tmin"], clip_on=False)
    hot = daily[daily["T2M_MAX"] >= t["hot_day_c"]]
    ax_t.scatter(hot["date"], hot["T2M_MAX"], s=10, color=C["tmax"], zorder=3)
    frost = daily[daily["T2M_MIN"] <= t["frost_c"]]
    ax_t.scatter(frost["date"], frost["T2M_MIN"], s=10, color=C["tmin"], marker="v", zorder=3)
    ax_t.set_ylim(min(float(daily["T2M_MIN"].min()), t["frost_c"]) - 4,
                  max(float(daily["T2M_MAX"].max()), t["hot_day_c"]) + 9)
    ax_t.set_ylabel("°C")
    ax_t.set_title("3 · Temperature and extremes", loc="left", fontsize=10)
    hot_callouts = []
    for k, e in enumerate([e for e in events if e.panel == "Temperature"]):
        if e.kind in ("hot_spell", "hottest_day"):
            y = float(daily.loc[(daily["date"] >= e.start) & (daily["date"] <= e.end), "T2M_MAX"].max())
            # Adjacent hot spells can be only days apart. Alternate the
            # callout to the left/right of the peak and stagger it slightly;
            # _stack_callouts removes any remaining collision.
            hot_callouts.append(_box(
                ax_t, e.start + (e.end - e.start) / 2, y, e.label, color=C["tmax"],
                dy=(k % 2) * 10, dx=(-18 if k % 2 == 0 else 18)))
        elif e.kind in ("late_frost", "first_fall_frost"):
            y = float(daily.loc[daily["date"] == e.start, "T2M_MIN"].iloc[0])
            ax_t.annotate(e.label, xy=(e.start, y), xytext=(0, 12), textcoords="offset points",
                          ha="center", va="bottom", fontsize=7.5, color=C["tmin"],
                          bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))
        elif e.kind == "cool_spell":
            mid = e.start + (e.end - e.start) / 2
            ax_t.text(mid, float(daily["T2M_MIN"].min()), e.label, ha="center", va="bottom",
                      fontsize=7.5, color=C["tmin"])
    _stack_callouts(fig, ax_t, hot_callouts)
    ax_t.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=7.5, frameon=False, ncol=4, borderaxespad=0.2)

    # 4. Cumulative GDD ----------------------------------------------------------
    if not ref.empty:
        rd = lo + pd.to_timedelta(ref["doy"], unit="D")
        ax_g.fill_between(rd, ref["gdd_lo"], ref["gdd_hi"], color=C["ref"], alpha=0.4, lw=0,
                          label=f"other years range (n={int(ref['n_years'].max())})")
        ax_g.plot(rd, ref["gdd_med"], color=C["muted"], lw=0.9, ls="--", label="other years median")
    ax_g.plot(daily["date"], daily["gdd_cum"], color=C["gdd"], lw=2.0, label="this season")
    total = float(daily["gdd_cum"].iloc[-1])
    for mark in (500, 1000, 1500):
        hit = daily[daily["gdd_cum"] >= mark]
        if hit.empty:
            continue
        d0 = hit["date"].iloc[0]
        ax_g.plot([d0], [mark], "o", color=C["gdd"], ms=4)
        ax_g.annotate(f"{mark} on {d0:%b} {d0.day}", xy=(d0, mark), xytext=(6, -14),
                      textcoords="offset points", fontsize=7, color=C["gdd"])
    ax_g.annotate(f"{total:,.0f} °C·d", xy=(hi, total), xytext=(-4, -16), textcoords="offset points",
                  ha="right", fontsize=8, color=C["gdd"], fontweight="bold")
    ax_g.set_ylim(0, max(total, float(ref["gdd_hi"].max()) if not ref.empty else total) * 1.12)
    ax_g.set_ylabel("GDD (°C·d)")
    ax_g.set_title(f"4 · Cumulative GDD (base 10 °C, cap 30 °C, from {gdd_start:%b} {gdd_start.day})",
                   loc="left", fontsize=10)
    ax_g.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), fontsize=7.5, frameon=False, ncol=3, borderaxespad=0.2)

    # Shared x axis ----------------------------------------------------------------
    for ax in axes:
        ax.grid(axis="y", color="#e0e0e0", lw=0.6)
        ax.set_xlim(lo, hi)
        ax.spines[["top"]].set_visible(False)
    for ax in axes[:-1]:
        plt.setp(ax.get_xticklabels(), visible=False)
    ax_g.xaxis.set_major_locator(mdates.MonthLocator())
    ax_g.xaxis.set_major_formatter(mdates.DateFormatter("%b 1"))
    ax_g.xaxis.set_minor_locator(mdates.MonthLocator(bymonthday=15))

    # Caption block ------------------------------------------------------------------
    ax_cap.text(0, 1.0, "What the season shows (generated from the plotted data)",
                fontsize=10, fontweight="bold", va="top", transform=ax_cap.transAxes)
    y = 0.86
    for e in captions:
        wrapped = textwrap.fill(e.caption, 125)
        ax_cap.text(0.0, y, "•", fontsize=9, va="top", transform=ax_cap.transAxes)
        ax_cap.text(0.015, y, wrapped, fontsize=8.6, va="top", transform=ax_cap.transAxes,
                    color=C["text"])
        y -= 0.085 * (wrapped.count("\n") + 1)
    ax_cap.text(0, y - 0.03, footer, fontsize=6.6, color=C["muted"], va="top",
                transform=ax_cap.transAxes, linespacing=1.4)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    return out_path


def draw_overview(*, title: str, seasons: list[dict], out_path: Path, dpi: int = DPI) -> Path:
    """Small multi-year strip: NDVI and cumulative GDD per year, same day-of-season axis."""
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
    cmap = plt.get_cmap("viridis", max(len(seasons), 2))
    for k, s in enumerate(seasons):
        lo = s["daily"]["date"].min()
        col = cmap(k)
        used = s["ndvi"][s["ndvi"]["used"]] if not s["ndvi"].empty else s["ndvi"]
        if not used.empty:
            a1.plot((used["date"] - lo).dt.days, used["ndvi_mean"], "-o", ms=3, color=col,
                    label=f"{s['year']} · {s['crop']}")
        a2.plot((s["daily"]["date"] - lo).dt.days, s["daily"]["gdd_cum"], color=col,
                label=f"{s['year']} · {s['crop']}")
    a1.set_ylabel("NDVI")
    a1.set_title("Sentinel-2 NDVI by year", loc="left", fontsize=10)
    a2.set_ylabel("GDD (°C·d)")
    a2.set_title("Cumulative GDD by year", loc="left", fontsize=10)
    a2.set_xlabel("days since season start")
    for a in (a1, a2):
        a.grid(color="#e0e0e0", lw=0.6)
        a.legend(fontsize=7.5, frameon=False, ncol=3)
    fig.suptitle(title, x=0.08, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi)
    plt.close(fig)
    return out_path
