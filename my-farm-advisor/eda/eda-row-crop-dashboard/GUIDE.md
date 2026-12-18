# Reading the Row Crop Intelligence dashboard

The page reads top to bottom as a decision story: how the grower's fields
rank, where they are, why (crop response, weather, soil, rotation), and what to
do next.

1. **Summary.** KPI cards and the generated key findings. Start here.
2. **Field map.** Polygons are field boundaries; hover a field to see its rank,
   scores and status. Small dark dots mark field centroids. The menu switches
   the colour layer. Sequential layers use Viridis: yellow/green = more. The
   "NDVI vs peers" layer is diverging: blue above peers, red below, light tan
   even.
3. **Crop health.**
   - *Soil vs crop response* puts each field on two axes. Top right = strong;
     bottom left = at risk; bottom right = good soil but weak crop (look at
     drainage tile, compaction, pests, stand); top left = doing well on weaker
     soil.
   - *Season NDVI curves* show every field's clear-scene NDVI for the season
     you pick, coloured by crop.
   - *Peak NDVI heatmap*: one cell per field and season.
4. **Weather.** Four small charts of season totals (one scale each, no shared
   axis), then monthly rain against the average.
5. **Soil.** Each bar is the Soil Health Score split into the points each
   property adds.
6. **Crop history.** CDL crop per field and year.
7. **Field table.** Everything for each field plus a suggested action.

## Where to change things

| want to change | edit |
|---|---|
| Soil Health Score weights and ranges | `SOIL_WEIGHTS`, `OM_RANGE`, `AWS_RANGE`, `CEC_RANGE`, `PH_OPTIMUM`, `DRAINAGE_SCORES` in `src/lib/dashboard_metrics.py` |
| Field Intelligence Score mix | `FIS_WEIGHTS` in the same file |
| season window, GDD base/cap, hot-day and heavy-rain lines | top of the same file |
| status rules and suggested actions | `_status` and `_recommend` in the same file |
| clear-pixel cut-off for NDVI scenes | `MIN_VALID_FRACTION` in `src/lib/dashboard_data.py` |
| map layers | `MAP_LAYERS` in `src/lib/dashboard_figures.py` |
| colours | top of `src/lib/dashboard_figures.py` |
| page text and section order | `build_html` in `src/lib/dashboard_page.py` |
