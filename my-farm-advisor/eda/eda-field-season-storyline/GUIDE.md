# Reading a field-season storyline

Scan **down** a single date: the four panels share the x axis, so a point in
the NDVI line sits directly above the rain, temperature and GDD for the same
days.

1. **Vegetation (NDVI).** Green line = field-mean NDVI from clear Sentinel-2
   scenes; light band = the field's 10th–90th percentile (spread across the
   field). Grey ✕ = a scene left out for clouds. Grey bar on the floor = a long
   gap with no clear scene. Boxes mark the peak, the fastest green-up and the
   largest fall.
2. **Precipitation.** Bars = daily rain (dashed line at 25 mm). Dark line =
   running season total on the right axis; grey band = the same field's other
   seasons, so you can see whether the season ran wet or dry.
3. **Temperature and extremes.** Pink band = daily low to high; black = daily
   mean. Red dots = days at or above 32 °C; blue triangles = frost.
4. **Cumulative GDD.** Orange = this season from the GDD start (dotted line);
   grey band and dashed line = other seasons' range and median.

Shading across all panels: yellow = dry spell, red = heat spell, blue = cool
spell. The caption block repeats the most important events in words, each
naming the panel that shows it.

## Where to change things

| want to change | edit |
|---|---|
| event thresholds (25 mm, 32 °C, 0.15 NDVI…) | `THRESHOLDS` in `src/lib/storyline_metrics.py` |
| GDD base/cap | `GDD_BASE_C`, `GDD_CAP_C` in the same file |
| season window or GDD start | `--season-start`, `--season-end`, `--gdd-start` |
| clear-pixel cut-off for NDVI scenes | `MIN_VALID_FRACTION` in `src/lib/storyline_inputs.py` |
| number of caption lines | `--captions` |
| colours, panel order, labels | `src/lib/storyline_plot.py` |
