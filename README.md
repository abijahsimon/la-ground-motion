# The ground under the Games

A draft web map of how the ground of the Los Angeles basin has moved toward or away from a radar satellite since July 2016. Pick a date to see the whole area, or tap any spot to see its full record.

**Live page:** https://abijahsimon.github.io/la-ground-motion/

This is a draft prototype. The data are provisional, and the captions, stories and place positions have not yet been checked by a scientist. It is not a safety rating for any building or site.

## What it shows

- **Map:** cumulative change in distance along the satellite's line of sight for each date, relative to the first date (19 Jul 2016) and a reference point (GPS station CIT1, Caltech, Pasadena).
- **Point record:** the full time series at any spot, with a CSV download.
- **Context:** freeways, faults, 2028 Games venues and three short stories (groundwater, oil, faults).

## Data and credits

- Ground motion: OPERA Surface Displacement from Sentinel-1 (DISP-S1 v1.0, frame F18904), NASA JPL OPERA project, distributed by ASF DAAC. Contains modified Copernicus Sentinel data 2016–2026. Cut to the LA basin, joined, referenced to CIT1 and resampled to 120 m; no weather correction.
- Faults: USGS Quaternary Fault and Fold Database.
- Freeways: US Census Bureau TIGER/Line.
- Venue positions: © OpenStreetMap contributors (ODbL); venue list from the official LA28 venue page.

## Layout

```
index.html        the whole page (no build step, no dependencies)
data/la/          the dataset: meta.json, one PNG per date, hillshade
data/site/la.json places, venues, stories (lat/lon)
data/layers/      faults and freeways (lon/lat)
tools/            Python scripts that prepared the data (MintPy environment)
DATA_FORMAT.md    the data format and how to add another dataset
```

## Run it locally

```bash
python3 -m http.server 8000
```

Then open http://localhost:8000/.
