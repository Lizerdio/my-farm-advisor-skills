"""Seasonal weather metrics and event detection for one field-year.

Units follow NASA POWER: temperature in deg C, precipitation in mm/day.
GDD uses the standard corn convention in deg C: Tmax and Tmin are each held
inside [10, 30] C before averaging (the 50/86 F method), base 10 C.

Every event carries the panel that shows it, the dates, and the numbers that
triggered it, so captions can only say what the data says. Thresholds live in
``THRESHOLDS`` and are written into the events JSON next to each image.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

GDD_BASE_C = 10.0
GDD_CAP_C = 30.0

THRESHOLDS = {
    "heavy_rain_mm": 25.0,        # one day >= 1 inch
    "wet_spell_3day_mm": 50.0,    # three-day total >= 2 inches
    "dry_day_mm": 1.0,            # a day under this counts as dry
    "dry_spell_days": 14,         # consecutive dry days for a dry spell
    "hot_day_c": 32.0,            # Tmax >= 90 F
    "extreme_heat_c": 35.0,       # Tmax >= 95 F
    "hot_spell_days": 3,
    "frost_c": 0.0,               # Tmin <= 32 F
    "cool_day_tmax_c": 20.0,      # midsummer Tmax under 68 F
    "cool_spell_days": 5,
    "ndvi_greenup_rise": 0.15,    # rise between consecutive clear scenes
    "ndvi_dip_drop": 0.08,        # scene below both neighbours by this much
    "ndvi_senescence_drop": 0.15, # largest fall after the peak
    "ndvi_gap_days": 30,          # gaps this long (or longer) are flagged
}


@dataclass
class Event:
    kind: str
    panel: str            # NDVI | Precipitation | Temperature | GDD
    start: pd.Timestamp
    end: pd.Timestamp
    value: float
    unit: str
    label: str            # short on-plot annotation
    caption: str          # one-sentence generated caption
    rank: float = 0.0     # higher = more worth a caption
    extra: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        d = asdict(self)
        d["start"] = self.start.date().isoformat()
        d["end"] = self.end.date().isoformat()
        d["value"] = None if pd.isna(self.value) else round(float(self.value), 3)
        return d


def _d(ts: pd.Timestamp) -> str:
    return f"{ts:%b} {ts.day}"


def _span(a: pd.Timestamp, b: pd.Timestamp) -> str:
    if a == b:
        return _d(a)
    if a.month == b.month:
        return f"{a:%b} {a.day}–{b.day}"
    return f"{_d(a)}–{_d(b)}"


def _runs(mask: pd.Series) -> list[tuple[int, int]]:
    """(start_idx, end_idx) inclusive for each run of True."""
    runs, start = [], None
    vals = mask.to_numpy()
    for i, v in enumerate(vals):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(vals) - 1))
    return runs


# ----------------------------------------------------------------- metrics
def daily_metrics(weather: pd.DataFrame, season: tuple[pd.Timestamp, pd.Timestamp],
                  gdd_start: pd.Timestamp) -> pd.DataFrame:
    """Season-window daily table with GDD and cumulative precipitation."""
    lo, hi = season
    w = weather[(weather["date"] >= lo) & (weather["date"] <= hi)].copy()
    w = w.set_index("date").reindex(pd.date_range(lo, hi, freq="D"))
    w.index.name = "date"
    tmax = w["T2M_MAX"].clip(GDD_BASE_C, GDD_CAP_C)
    tmin = w["T2M_MIN"].clip(GDD_BASE_C, GDD_CAP_C)
    w["gdd"] = ((tmax + tmin) / 2.0 - GDD_BASE_C).clip(lower=0.0)
    w.loc[w.index < gdd_start, "gdd"] = 0.0
    w["gdd_cum"] = w["gdd"].fillna(0.0).cumsum()
    w["precip_mm"] = w["PRECTOTCORR"]
    w["precip_cum"] = w["precip_mm"].fillna(0.0).cumsum()
    w["missing"] = w[["T2M_MAX", "T2M_MIN", "PRECTOTCORR"]].isna().any(axis=1)
    return w.reset_index()


def other_year_reference(weather_all: pd.DataFrame, year: int,
                         season_md: tuple[str, str], gdd_start_md: str) -> pd.DataFrame:
    """Day-of-season min/median/max of cumulative GDD and precip in the field's other years.

    Uses only the same field's daily_weather.csv, so it is context from the
    approved input, not a climate normal.
    """
    frames = []
    for y in sorted(set(weather_all["date"].dt.year) - {year}):
        lo = pd.Timestamp(f"{y}-{season_md[0]}")
        hi = pd.Timestamp(f"{y}-{season_md[1]}")
        sub = weather_all[(weather_all["date"] >= lo) & (weather_all["date"] <= hi)]
        if len(sub) < 0.9 * ((hi - lo).days + 1):
            continue  # incomplete season (e.g. current year) is not a fair reference
        m = daily_metrics(weather_all, (lo, hi), pd.Timestamp(f"{y}-{gdd_start_md}"))
        m["doy"] = (m["date"] - lo).dt.days
        m["ref_year"] = y
        frames.append(m[["doy", "ref_year", "gdd_cum", "precip_cum"]])
    if not frames:
        return pd.DataFrame(columns=["doy", "n_years", "gdd_lo", "gdd_med", "gdd_hi",
                                     "precip_lo", "precip_med", "precip_hi"])
    allm = pd.concat(frames)
    g = allm.groupby("doy")
    return pd.DataFrame({
        "n_years": g["ref_year"].nunique(),
        "gdd_lo": g["gdd_cum"].min(), "gdd_med": g["gdd_cum"].median(),
        "gdd_hi": g["gdd_cum"].max(),
        "precip_lo": g["precip_cum"].min(), "precip_med": g["precip_cum"].median(),
        "precip_hi": g["precip_cum"].max(),
    }).reset_index()


def season_summary(daily: pd.DataFrame, ndvi: pd.DataFrame) -> dict:
    t = THRESHOLDS
    used = ndvi[ndvi["used"]] if not ndvi.empty else ndvi
    return {
        "season_start": daily["date"].min().date().isoformat(),
        "season_end": daily["date"].max().date().isoformat(),
        "weather_days": int((~daily["missing"]).sum()),
        "weather_missing_days": int(daily["missing"].sum()),
        "precip_total_mm": round(float(daily["precip_mm"].sum()), 1),
        "heavy_rain_days": int((daily["precip_mm"] >= t["heavy_rain_mm"]).sum()),
        "gdd_total_c": round(float(daily["gdd_cum"].iloc[-1]), 0),
        "tmax_max_c": round(float(daily["T2M_MAX"].max()), 1),
        "tmin_min_c": round(float(daily["T2M_MIN"].min()), 1),
        "hot_days": int((daily["T2M_MAX"] >= t["hot_day_c"]).sum()),
        "extreme_heat_days": int((daily["T2M_MAX"] >= t["extreme_heat_c"]).sum()),
        "ndvi_scenes_total": int(len(ndvi)),
        "ndvi_scenes_used": int(len(used)),
        "ndvi_peak": None if used.empty else round(float(used["ndvi_mean"].max()), 3),
        "ndvi_peak_date": None if used.empty
        else used.loc[used["ndvi_mean"].idxmax(), "date"].date().isoformat(),
    }


# ------------------------------------------------------------------ events
def weather_events(daily: pd.DataFrame, gdd_start: pd.Timestamp,
                   ref: pd.DataFrame) -> list[Event]:
    t = THRESHOLDS
    ev: list[Event] = []
    d = daily
    in_crop = d["date"] >= gdd_start

    # Heavy single-day rain.
    for _, r in d[d["precip_mm"] >= t["heavy_rain_mm"]].iterrows():
        ev.append(Event("heavy_rain", "Precipitation", r["date"], r["date"], r["precip_mm"], "mm",
                        f"{r['precip_mm']:.0f} mm",
                        f"Heaviest rain: {r['precip_mm']:.0f} mm fell on {_d(r['date'])} (Precipitation).",
                        rank=2 + r["precip_mm"] / 25))

    # Three-day wet spell (not already one heavy day).
    roll = d["precip_mm"].rolling(3, min_periods=3).sum()
    used_until = -1
    for i in np.argsort(-roll.fillna(0).to_numpy()):
        if roll.iloc[i] < t["wet_spell_3day_mm"] or i - 2 <= used_until:
            break
        window = d.iloc[i - 2:i + 1]
        if window["precip_mm"].max() >= 0.8 * roll.iloc[i]:
            continue
        ev.append(Event("wet_spell", "Precipitation", window["date"].iloc[0], window["date"].iloc[-1],
                        roll.iloc[i], "mm", f"{roll.iloc[i]:.0f} mm / 3 d",
                        f"Wet spell: {roll.iloc[i]:.0f} mm over three days, "
                        f"{_span(window['date'].iloc[0], window['date'].iloc[-1])} (Precipitation).",
                        rank=2.5))
        used_until = i
        break

    # Longest dry spell after the GDD start.
    dry = (d["precip_mm"] < t["dry_day_mm"]) & in_crop
    runs = [r for r in _runs(dry) if r[1] - r[0] + 1 >= t["dry_spell_days"]]
    if runs:
        a, b = max(runs, key=lambda r: r[1] - r[0])
        n = b - a + 1
        ev.append(Event("dry_spell", "Precipitation", d["date"].iloc[a], d["date"].iloc[b], n, "days",
                        f"{n} dry days",
                        f"Dry spell: {n} days under {t['dry_day_mm']:.0f} mm/day, "
                        f"{_span(d['date'].iloc[a], d['date'].iloc[b])} (Precipitation).",
                        rank=3 + n / 14))

    # Hot spells and extreme heat. A spell is a run of consecutive days at or
    # above the threshold; the caption describes the longest spell and names
    # the hottest one as well when that is a different spell.
    hot = d["T2M_MAX"] >= t["hot_day_c"]
    spells = []
    for a, b in _runs(hot):
        n = b - a + 1
        if n < t["hot_spell_days"]:
            continue
        spells.append({"a": a, "b": b, "n": n,
                       "peak": float(d["T2M_MAX"].iloc[a:b + 1].max())})
    if spells:
        longest = max(spells, key=lambda s: (s["n"], s["peak"]))
        hottest = max(spells, key=lambda s: (s["peak"], s["n"]))
        summary = (f"Heat: {longest['n']} consecutive days at or above "
                   f"{t['hot_day_c']:.0f} °C, "
                   f"{_span(d['date'].iloc[longest['a']], d['date'].iloc[longest['b']])}, "
                   f"peaking at {longest['peak']:.1f} °C")
        if (hottest["a"], hottest["b"]) != (longest["a"], longest["b"]):
            summary += (f"; the hottest spell was {hottest['n']} days, "
                        f"{_span(d['date'].iloc[hottest['a']], d['date'].iloc[hottest['b']])}, "
                        f"peaking at {hottest['peak']:.1f} °C")
        summary += " (Temperature)."
        for s in spells:
            caption = summary if s is longest else (
                f"Heat: {s['n']} consecutive days at or above {t['hot_day_c']:.0f} °C, "
                f"{_span(d['date'].iloc[s['a']], d['date'].iloc[s['b']])}, "
                f"peaking at {s['peak']:.1f} °C (Temperature).")
            ev.append(Event("hot_spell", "Temperature", d["date"].iloc[s["a"]], d["date"].iloc[s["b"]],
                            s["peak"], "C", f"{s['n']} d ≥{t['hot_day_c']:.0f}°C", caption,
                            rank=6.0 if s is longest else 3 + s["n"] / 10))
    if not any(e.kind == "hot_spell" for e in ev) and hot.any():
        r = d.loc[d["T2M_MAX"].idxmax()]
        ev.append(Event("hottest_day", "Temperature", r["date"], r["date"], r["T2M_MAX"], "C",
                        f"{r['T2M_MAX']:.0f}°C",
                        f"Hottest day: {r['T2M_MAX']:.1f} °C on {_d(r['date'])}; "
                        f"{int(hot.sum())} day(s) reached {t['hot_day_c']:.0f} °C (Temperature).",
                        rank=2))

    # Frost after the GDD start, and the first fall frost.
    frost = d["T2M_MIN"] <= t["frost_c"]
    late = d[frost & in_crop & (d["date"].dt.month <= 6)]
    if not late.empty:
        r = late.iloc[-1]
        ev.append(Event("late_frost", "Temperature", r["date"], r["date"], r["T2M_MIN"], "C",
                        "late frost",
                        f"Late spring frost: {r['T2M_MIN']:.1f} °C on {_d(r['date'])} (Temperature).",
                        rank=3.5))
    fall = d[frost & (d["date"].dt.month >= 8)]
    if not fall.empty:
        r = fall.iloc[0]
        ev.append(Event("first_fall_frost", "Temperature", r["date"], r["date"], r["T2M_MIN"], "C",
                        "first frost",
                        f"First fall frost: {r['T2M_MIN']:.1f} °C on {_d(r['date'])} (Temperature).",
                        rank=2.2))

    # Midsummer cool spell.
    summer = d["date"].dt.month.isin([6, 7, 8])
    cool = (d["T2M_MAX"] < t["cool_day_tmax_c"]) & summer
    cruns = [r for r in _runs(cool) if r[1] - r[0] + 1 >= t["cool_spell_days"]]
    if cruns:
        a, b = max(cruns, key=lambda r: r[1] - r[0])
        n = b - a + 1
        ev.append(Event("cool_spell", "Temperature", d["date"].iloc[a], d["date"].iloc[b], n, "days",
                        f"{n} cool days",
                        f"Cool spell: {n} summer days with highs under {t['cool_day_tmax_c']:.0f} °C, "
                        f"{_span(d['date'].iloc[a], d['date'].iloc[b])} (Temperature).",
                        rank=2.4))

    # GDD pace against the field's other weather years.
    total = float(d["gdd_cum"].iloc[-1])
    end_doy = len(d) - 1
    refrow = ref[ref["doy"] == end_doy]
    if not refrow.empty and refrow["n_years"].iloc[0] >= 2:
        med = float(refrow["gdd_med"].iloc[0])
        pct = (total - med) / med * 100 if med else 0.0
        word = "ahead of" if pct > 0 else "behind"
        ev.append(Event("gdd_pace", "GDD", d["date"].iloc[-1], d["date"].iloc[-1], total, "C·d",
                        f"{total:,.0f} GDD",
                        f"Season GDD: {total:,.0f} °C·d, {abs(pct):.0f}% {word} the median of this field's "
                        f"other {int(refrow['n_years'].iloc[0])} weather years (GDD).",
                        rank=2.8 + abs(pct) / 10, extra={"other_years_median": round(med, 0)}))
    else:
        ev.append(Event("gdd_total", "GDD", d["date"].iloc[-1], d["date"].iloc[-1], total, "C·d",
                        f"{total:,.0f} GDD",
                        f"Season GDD: {total:,.0f} °C·d from {_d(gdd_start)} (GDD).", rank=2.5))
    return ev


def ndvi_events(ndvi: pd.DataFrame, daily: pd.DataFrame) -> list[Event]:
    t = THRESHOLDS
    ev: list[Event] = []
    if ndvi.empty:
        return ev
    s = ndvi[ndvi["used"]].reset_index(drop=True)
    if s.empty:
        return ev

    pk = s["ndvi_mean"].idxmax()
    pr = s.loc[pk]
    peak_caption = f"Highest clear-scene NDVI: {pr['ndvi_mean']:.2f} on {_d(pr['date'])}"
    neighbour_gaps = []
    if pk > 0:
        neighbour_gaps.append((pr["date"] - s.loc[pk - 1, "date"]).days)
    if pk < len(s) - 1:
        neighbour_gaps.append((s.loc[pk + 1, "date"] - pr["date"]).days)
    if neighbour_gaps and max(neighbour_gaps) >= t["ndvi_gap_days"]:
        peak_caption += " (NDVI; long cloud gap nearby; the true peak may be missed)."
    else:
        peak_caption += " (NDVI)."
    ev.append(Event("ndvi_peak", "NDVI", pr["date"], pr["date"], pr["ndvi_mean"], "NDVI",
                    f"highest {pr['ndvi_mean']:.2f}", peak_caption, rank=4))

    diff = s["ndvi_mean"].diff()
    if len(s) >= 2:
        i = int(diff.iloc[:pk + 1].idxmax()) if pk >= 1 else None
        if i is not None and diff.iloc[i] >= t["ndvi_greenup_rise"]:
            a, b = s.loc[i - 1], s.loc[i]
            ev.append(Event("ndvi_greenup", "NDVI", a["date"], b["date"], diff.iloc[i], "NDVI",
                            f"ΔNDVI {diff.iloc[i]:+.2f}",
                            f"Fastest green-up: NDVI rose {a['ndvi_mean']:.2f}→{b['ndvi_mean']:.2f} "
                            f"between {_d(a['date'])} and {_d(b['date'])} (NDVI).", rank=3.6))
        post = diff.iloc[pk + 1:]
        if not post.empty and post.min() <= -t["ndvi_senescence_drop"]:
            j = int(post.idxmin())
            a, b = s.loc[j - 1], s.loc[j]
            ev.append(Event("ndvi_senescence", "NDVI", a["date"], b["date"], post.min(), "NDVI",
                            f"ΔNDVI {post.min():+.2f}",
                            f"Senescence or harvest: NDVI fell {a['ndvi_mean']:.2f}→{b['ndvi_mean']:.2f} "
                            f"between {_d(a['date'])} and {_d(b['date'])} (NDVI).", rank=3.0))

    # Dips: during the canopy build-up (before the peak), a clear scene that
    # falls below the previous one and then recovers. Scenes over bare soil
    # (previous NDVI under 0.3) are skipped: small changes there are noise.
    for k in range(1, min(len(s) - 1, pk + 1)):
        prev, cur, nxt = s.loc[k - 1], s.loc[k], s.loc[k + 1]
        drop = prev["ndvi_mean"] - cur["ndvi_mean"]
        if prev["ndvi_mean"] < 0.3 or drop < t["ndvi_dip_drop"] or nxt["ndvi_mean"] <= cur["ndvi_mean"]:
            continue
        win = daily[(daily["date"] > prev["date"]) & (daily["date"] <= cur["date"])]
        context = []
        if not win.empty:
            hot = int((win["T2M_MAX"] >= t["hot_day_c"]).sum())
            dry = int((win["precip_mm"] < t["dry_day_mm"]).sum())
            rain = float(win["precip_mm"].sum())
            if hot:
                context.append(f"{hot} hot day(s)")
            if dry >= 0.7 * len(win):
                context.append(f"{dry} of {len(win)} days dry")
            if rain >= 75:
                context.append(f"{rain:.0f} mm rain")
        tail = (f"; the weather panels show {', '.join(context)} between those scenes"
                if context else "")
        ev.append(Event("ndvi_dip", "NDVI", prev["date"], cur["date"], -drop, "NDVI",
                        f"ΔNDVI {-drop:+.2f}",
                        f"NDVI dip: fell {prev['ndvi_mean']:.2f}→{cur['ndvi_mean']:.2f} between "
                        f"{_d(prev['date'])} and {_d(cur['date'])}, then recovered{tail} (NDVI).",
                        rank=4.5 + drop * 5, extra={"weather_context": context}))

    # Gaps between clear scenes inside the season.
    gaps = s["date"].diff().dt.days
    for k in gaps[gaps >= t["ndvi_gap_days"]].index:
        a, b = s.loc[k - 1, "date"], s.loc[k, "date"]
        ev.append(Event("ndvi_gap", "NDVI", a, b, gaps.loc[k], "days", "no clear scene",
                        f"No clear Sentinel scene for {int(gaps.loc[k])} days, {_span(a, b)}; "
                        f"the NDVI line is interpolated there (NDVI).", rank=1.5))
    return ev


def pick_captions(events: list[Event], n: int = 5) -> list[Event]:
    """Best ``n`` events: one per panel first, then the best of each remaining kind.

    Ranks are capped so one extreme event cannot crowd out the other panels,
    and a kind (e.g. two hot spells) repeats only when nothing else is left.
    """
    by_rank = sorted(events, key=lambda e: -min(e.rank, 6.0))
    chosen: list[Event] = [e for e in by_rank if e.kind == "ndvi_peak"][:1]
    for panel in ["NDVI", "Precipitation", "Temperature", "GDD"]:
        first = next((e for e in by_rank if e.panel == panel and e not in chosen), None)
        if first:
            chosen.append(first)
    kinds = {e.kind for e in chosen}
    for e in by_rank:
        if len(chosen) >= n:
            break
        if e not in chosen and e.kind not in kinds and e.kind != "ndvi_gap":
            chosen.append(e)
            kinds.add(e.kind)
    for e in by_rank:
        if len(chosen) >= n:
            break
        if e not in chosen:
            chosen.append(e)
    order = {"NDVI": 0, "Precipitation": 1, "Temperature": 2, "GDD": 3}
    return sorted(chosen[:n], key=lambda e: (order[e.panel], e.start))
