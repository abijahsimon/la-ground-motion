# The ground under the Games

A draft web map of where the ground of the Los Angeles basin has been slowly sinking and rising since July 2016, measured by a radar satellite. Search a neighborhood or 2028 Games venue, press play to watch the ground move, and open the explanations only if you want the science behind it.

**Live page:** https://abijahsimon.github.io/la-ground-motion/

This is a draft prototype. The data are provisional, and the captions, interpretations and place positions have not yet been checked by a scientist. It is not a safety rating for any building or site.

## What it shows

- **Opening map:** average up-and-down speed of the ground, 2015–2023 (CA_VLM, Govorcin et al. 2024), over shaded relief. Moving the timeline, pressing Play or clicking the chart switches to the dated map; a note under the map switches back.
- **Dated map:** cumulative change in distance along the satellite's line of sight for each date, relative to the first date (19 Jul 2016) and a reference point (GPS station CIT1, Caltech, Pasadena).
- **Point record:** every satellite pass at any spot (416 dates), shown as dots so gaps in the record are visible, with the 5-month average as a line and a CSV download.
- **Context:** freeways, 2028 Games venues, and (in Settings) fault lines and the reference point; short explanations of why the ground moves (groundwater, oil, faults).
- **Background and color strength:** a layers button switches the background between the simple relief map, a street map and aerial photos (both from USGS The National Map), and fades the ground-movement colors so you can find a place underneath.
- **Radar view:** a small compass shows which way the satellite looks and how far it is tilted from straight down.
- **Three levels of detail:** plain findings first (“sinking / rising”); what it means one click away; exact line-of-sight values, methods and downloads collapsed underneath.

## Data and credits

- Ground motion: OPERA Surface Displacement from Sentinel-1 (DISP-S1 v1.0, frame F18904), NASA JPL OPERA project, distributed by ASF DAAC. Contains modified Copernicus Sentinel data 2016–2026. Cut to the LA basin, joined, referenced to CIT1 and resampled to 120 m; no weather correction.
- Average vertical speed (opening map): Govorcin et al. 2024, CA_VLM, Zenodo [10.5281/zenodo.11154177](https://zenodo.org/records/11154177), CC-BY-4.0. Cut to the LA basin and averaged onto the 120 m grid.
- Faults: USGS Quaternary Fault and Fold Database.
- Freeways: US Census Bureau TIGER/Line.
- Background maps (optional): USGS The National Map, topographic map and orthoimagery (USDA, USGS), public domain.
- Venue positions: © OpenStreetMap contributors (ODbL); venue list from the official LA28 venue page.

## Layout

```
index.html        the whole page (no build step, no dependencies)
data/la/          the dataset: meta.json, one PNG per map date, hillshade,
                  series/ (every date, in tiles, for the point chart),
                  vlm.png (average vertical speed, the opening map)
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
