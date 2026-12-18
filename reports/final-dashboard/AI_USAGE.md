# AI usage — Row Crop Intelligence dashboard (final project)

I used two AI tools for this project and checked their work at each step.

- **Claude (Anthropic), in a chat.** Helped me plan the dashboard and drafted the `eda-row-crop-dashboard` skill as a patch: the data loaders, the Soil Health Score and Field Intelligence Score, the Plotly charts and the HTML page, building on my Assignment 2 and 3 skills. It also reviewed each result and screenshot I sent and wrote the instructions I gave to OpenCode.
- **OpenCode (AI coding agent in my Coder workspace).** Applied the patch on a new branch, installed Plotly, downloaded the missing SSURGO soil and Sentinel-2 scenes for the 7 newer fields, built the dashboard, fixed errors, and tested the page in a headless browser.
- **Plan, then approve.** Every change started as a plan that I read and approved before OpenCode ran it. Nothing was committed or pushed until I approved it.

**What I checked and changed after review**
- Data coverage: the first check showed only 3 of 10 fields had soil and satellite data, so I had the missing layers downloaded before building.
- Correlations: the first version said hot days were the variable most linked to NDVI. All fields share the same NASA POWER weather and there were only 3 seasons, so that was really 3 data points. I changed it to compare soil properties with each field's NDVI vs peers (one point per field, n = 10) and labelled it as a hint, not a cause.
- Years: I made the weather cards and charts use the same 2021–2023 seasons as the NDVI.
- Map: when I opened the downloaded file in Chrome the map was blank, then showed blocked OpenStreetMap tiles. OpenCode found that Chrome blocks the map's background worker on file:// pages and that OpenStreetMap blocks tile requests from files; it fixed the worker, switched to Esri tiles, and tested with a pixel check. I then asked for outlines, a colour-blind-safe Viridis scale and centroid dots because the fields were hard to see.
- I opened the final dashboard myself, checked every section, and compared the results with what I know about the area (2023 was the driest season, and drainage is the most common soil limit in Story County).

I understand the methods and the outputs I am submitting.
