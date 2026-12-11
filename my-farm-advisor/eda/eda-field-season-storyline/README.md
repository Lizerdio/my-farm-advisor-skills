# Field-season storyline — weather & NDVI mini-dashboard

One aligned image per field-year that an advisor can read top to bottom:
Sentinel-2 NDVI, daily precipitation, temperature and extremes, and cumulative
GDD on a **shared date axis**, with automatic annotations and a short block of
generated captions. Run it for one field and it draws every year that has all
three inputs, plus a small all-years overview.

## Inputs (approved area: `data-pipeline/` and its children only)

| input | path under `${DATA_PIPELINE_DATA_ROOT}/data-pipeline/` | used for |
|---|---|---|
| CDL tables | `growers/<g>/farms/<f>/derived/tables/<prefix>_<year>_cdl.csv` | crop for the field-year (dominant class by pixel share) |
| daily weather | `growers/<g>/farms/<f>/fields/<field>/weather/daily_weather.csv` | precipitation, Tmax/Tmin/Tmean, GDD |
| Sentinel-2 NDVI | `growers/<g>/farms/<f>/fields/<field>/satellite/sentinel/manifest.json` + the `*_ndvi.tif` scenes it lists | field-mean NDVI per clear scene |
| field boundary | `growers/<g>/farms/<f>/fields/<field>/boundary/field_boundary.geojson` | keeps NDVI pixels inside the field |

Nothing outside `data-pipeline/` is read, and nothing is downloaded.

## Run it

```bash
export DATA_PIPELINE_DATA_ROOT=/absolute/path/to/my-farm-advisor-runtime
PY="$DATA_PIPELINE_DATA_ROOT/data-pipeline/.venv/bin/python"
S=my-farm-advisor/eda/eda-field-season-storyline/src/run_storyline.py

$PY $S --list                               # fields and their usable years + CDL crop
$PY $S --field <field_slug> --years 2023    # prototype one field-year
$PY $S --field <field_slug>                 # every usable year for that field
$PY $S --field <field_slug> --copy-to reports/assignment-3-storylines   # also copy images into the repo
```

Options: `--grower` (if a field slug repeats), `--season-start/--season-end`
(default `04-01`/`10-31`), `--gdd-start` (default `05-01`), `--captions`,
`--out-dir`, `--dpi`.

## Outputs

Written to `data-pipeline/eda/field-season-storyline/<grower>/<field>/`:

| file | what it is |
|---|---|
| `<field>_<year>_storyline.png` | the aligned 4-panel dashboard with annotations and captions |
| `<field>_<year>_events.json` | every detected event, the captions, season summary, thresholds, input paths |
| `<field>_<year>_ndvi_scenes.csv` | per-scene NDVI mean / P10 / P90, clear-pixel share, used or left out |
| `<field>_overview.png` | all years' NDVI and cumulative GDD on one day-of-season axis |
| `storyline_manifest.json` | field, settings, images per year, skipped years and why |

## Weather metrics

- **Precipitation:** daily total (bars), season cumulative (line), and the
  same field's other weather years as a grey min–max band for context.
- **Temperature:** daily Tmin–Tmax band and Tmean; days at or above 32 °C and
  frost days (Tmin ≤ 0 °C) marked.
- **GDD:** standard corn method in °C — Tmax and Tmin each held in 10–30 °C,
  base 10 °C — accumulated from `--gdd-start`, with 500/1000/1500 crossing dates
  and the other years' range and median.

## Events detected (thresholds in `src/lib/storyline_metrics.py`)

| panel | event | rule |
|---|---|---|
| NDVI | highest clear-scene NDVI | highest clear-scene field mean; the caption flags a 30+ day gap next to it as a possible missed peak |
| NDVI | fastest green-up | largest rise between consecutive clear scenes before the peak, ≥ 0.15 |
| NDVI | dip | before the peak, a scene ≥ 0.08 below the previous one that then recovers; the caption names hot/dry/wet days in that window |
| NDVI | senescence or harvest | largest fall after the peak, ≥ 0.15 |
| NDVI | gap | ≥ 30 days between clear scenes (grey bar; the line is interpolated there) |
| Precipitation | heavy rain | a day ≥ 25 mm |
| Precipitation | wet spell | 3-day total ≥ 50 mm not driven by one day |
| Precipitation | dry spell | ≥ 14 days in a row under 1 mm after the GDD start |
| Temperature | heat | ≥ 3 consecutive days with Tmax ≥ 32 °C (the caption describes the longest spell, and the hottest one if different; else the hottest day) |
| Temperature | frost | late spring frost after the GDD start; first fall frost |
| Temperature | cool spell | ≥ 5 summer days in a row with Tmax < 20 °C |
| GDD | season pace | season total vs the median of the field's other weather years |

Captions pick the highest clear-scene NDVI, then the longest heat spell, then
the strongest event on each panel, then the next strongest of a different kind.
Each caption names its panel. Captions say "coincides with" in effect (what the
weather panels show in the same window), never that the weather caused an NDVI
change.

## Known limits

- The pipeline keeps at most one clear Sentinel scene per month (March–November),
  so the NDVI line is roughly monthly; short dips can fall between scenes.
- A scene is left out when under 50 % of the field's pixels are clear after the
  cloud mask; it is drawn as a grey ✕ and listed in the scenes CSV.
- A gap of 30+ days between clear scenes is shaded grey; if that gap sits next
  to the highest clear-scene NDVI, the caption warns that the true peak may be
  missed.
- NASA POWER weather is a ~0.5° grid cell, so nearby fields share weather.
- The CDL crop is the dominant class; the title shows its share, and a share
  under 60 % is called out as mixed.
- The other-years band uses only complete seasons in the same field's weather
  file (2021–2025 by default), so it is context, not a climate normal.
- Planting date is not in the inputs, so the GDD start is a setting, not a
  detected date.

## Self-test without real data

`src/tests/make_demo_runtime.py` builds a small **synthetic** runtime so the
code can be checked anywhere. Its images are made-up numbers: never submit them.

```bash
python my-farm-advisor/eda/eda-field-season-storyline/src/tests/make_demo_runtime.py /tmp/storyline-demo
python my-farm-advisor/eda/eda-field-season-storyline/src/run_storyline.py --data-root /tmp/storyline-demo --field demo-field-01
```
