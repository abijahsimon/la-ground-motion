# Data format for the ground-motion viewer

How a dataset is laid out so the page (`index.html`) can show it. Any MintPy time series that is geocoded (UTM or latitude/longitude) can be exported to this format with `tools/export_web.py`.

## Folder layout

```
(repository root)
  index.html
  data/
    <dataset>/          one folder per dataset; shown with index.html?data=<dataset>
      meta.json         description of the dataset (below)
      d00.png … dNN.png one image per date, in date order
      shade.png         optional grey hillshade, same grid
      series/tYY_XX.png optional: every date in the source file, in tiles, for the point chart (below)
      vlm.png           optional: one map of average vertical speed (CA_VLM); when present the page opens on it (below)
    site/la.json        places, venues, stories, example notes (lat/lon); shared by all datasets
    layers/faults.json  fault lines (lon/lat); shared
    layers/roads.json   freeways (lon/lat); shared
```

`data/la/` is the default dataset (OPERA, provisional). A test copy on a latitude/longitude grid can be made with `tools/make_test_dataset.py data/la data/test-geo`; it is only for checking the page and is not included here.

## Date images (`dNN.png`)

- RGBA PNG, `width` × `height` pixels, row 0 at the top (north-up).
- Each pixel holds displacement in **millimeters** as a 16-bit value: `u = R*256 + G`, `value = u − 32768`. `u = 0` means no data.
- Values are **line-of-sight** displacement, positive toward the satellite, relative to the **first date** and the **reference pixel**. The exporter does this with `ts − ts[0]` on MintPy's referenced series.
- File names: `d` + the date index, zero-padded to at least two digits (`d00`, `d01`, …, `d125`).

## Full record for the chart (`series/`)

The map images may hold only some dates (`--every-months`). The chart's dots need every pass, so gaps in the record show. `tools/export_series.py` adds them after `export_web.py`:

```bash
micromamba run -n mintpy python -I tools/export_series.py MINTPY_DIR data/<name>
```

- One PNG per 16 × 16 block of map pixels: `series/tYY_XX.png` (tile row, tile column). Blocks with no valid pixel are left out.
- Width = number of dates (one column per date, in order). Height = 256 (row `k` = map pixel at row `YY*16 + k // 16`, column `XX*16 + k % 16`).
- Same value encoding as the date images: `R*256 + G − 32768` mm, `0` = no data. Same looks, mask and first-date reference as the map.
- `meta.json` gets `"series": {"dates": […], "tile": 16, "path": "series/t{ty}_{tx}.png"}`. The page fetches one tile when a spot is picked.
- The tool writes `meta.json` only if every map date equals its `dNN.png` exactly. Without `series`, the chart shows dots for the map dates only.

## Average vertical speed (`vlm.png`)

The page opens on this map when the dataset has it, over the shaded relief. It is CA_VLM (Govorcin et al. 2024, Zenodo [10.5281/zenodo.11154177](https://zenodo.org/records/11154177), CC-BY-4.0): average vertical land motion for 2015–2023 in mm/yr, from Sentinel-1 ascending and descending passes tied to GNSS in ITRF2014. Positive = rising. `tools/export_vlm.py` makes it:

```bash
micromamba run -n mintpy python -I tools/export_vlm.py data/ca_vlm data/<name>
```

- The source `CA_VLM.tif` is 645 MB (uncompressed, one row per strip). The tool fetches only the rows over the dataset's grid, about 35 MB, in one HTTP range request, and keeps the crop as `data/ca_vlm/CA_VLM_LA.tif`. Zenodo refuses the many small requests GDAL's `/vsicurl/` would make.
- **Frame seam:** CA_VLM has a straight frame edge in the LA view. North-west of it (San Fernando Valley, Santa Monica Mountains) the map reads about 0.5 mm/yr higher, with a raised strip about 4 pixels wide along the slanted part. `fix_seam` levels it for display: it measures the jump as the median of about 600 short cross-sections (0.52 mm/yr), subtracts it on the north-west side, and refills the strip with a Gaussian-weighted average of the pixels around it. The edges are fixed in `SEAM` (lon/lat). `meta.vlm.adjusted` says what was done, and the page shows it under “Data and methodology”. A weaker edge (about 0.2 mm/yr) running south from the seam toward the coast near Santa Monica is left as is.
- It averages the crop onto the dataset grid (`epsg`, `x0`, `y0`, `dx`, `dy`), so each pixel lines up with the date images.
- Same encoding as the date images, but in **0.01 mm/yr**: `value = (R*256 + G − 32768) / scale`, `scale` = 100, `0` = no data. The tool checks that the PNG decodes to the values written.
- `meta.json` gets `"vlm": {"path", "scale", "units", "period", "name", "credit", "doi", "sign", "range", "noise", "about", "note", "adjusted"}`. `range` is the color limit (mm/yr); `noise` is a placeholder below which a spot reads as “no clear trend”.
- It is one map with no dates. The timeline, Play and the chart use the date images; using them switches the map to the dated record.
- CA_VLM and the date images measure different things (vertical in a global frame vs. line of sight relative to the reference pixel), so they can disagree. The page says so wherever both appear.

## `meta.json`

The page checks these fields and refuses to draw, with a message naming the problem, if a required one is missing or unsupported.

| Field | Required | Meaning |
|---|---|---|
| `dates` | yes | `["YYYYMMDD", …]`, one per image, in order |
| `width`, `height` | yes | grid size in pixels |
| `nodata` | yes | value used for no data after decoding (−32768) |
| `epsg` | yes | 4326 (lat/lon), 326zz (UTM north) or 327zz (UTM south) |
| `x0`, `y0`, `dx`, `dy` | yes | top-left corner of the grid and pixel steps, in the grid's units (`dy` negative) |
| `ref` | yes | `{"r", "c", "date", "name"}`: reference pixel (row, column), reference date, and a plain name such as "GPS station CIT1 (Caltech, Pasadena)" |
| `units` | | must be `"mm"` |
| `name`, `credit` | | shown on the page and in downloads |
| `sensor`, `orbit`, `heading_deg`, `look_az_deg`, `incidence_deg` | | satellite geometry; used for the "Reading the map" wording and the map’s radar-view compass (shown only if `look_az_deg` is set) |
| `pixel_m` | | pixel size in meters (computed if missing) |
| `sign` | | sign convention in words |
| `corrections` | | corrections applied, in words, for example "ERA5 troposphere, phase ramp, DEM error" |
| `caveats` | | list of plain sentences on the data's limitations, shown on the page |
| `display` | | `{"range_mm", "noise_mm", "smooth_window_days"}`: color limit, the "no clear change" level, and the smoothing window (full width, in days, centered on each date). If missing, the page picks the color limit from the data and uses 20 mm and 150 days. The window is in days, so it means the same for monthly or 6-day data. |
| `checks` | | test pixels `{"r", "c", "v": [values for every date]}`; the page confirms it decodes them exactly |
| `source` | | `{"file", "processor", "looks", "mask", "dates_in_file", …}`, shown under "About this data" |
| `series` | | `{"dates", "tile", "path"}`: every date in the source file, for the chart's dots (see above) |
| `vlm` | | average vertical speed map shown first (see above) |

## Size limits

The page holds the whole record in memory to draw point time series: about **width × height × dates × 2 bytes**. Smoothed maps are made only when needed, with only the last 12 kept.

| Record | Memory measured in Chrome | Full load (local) |
|---|---|---|
| LA draft, 621 × 469, 126 dates | 83 MB | 0.9 s |
| Stress test, 621 × 469, 504 dates  | 294 MB | 1.2 s cached, 10 s first time |

Keep a dataset under about **250 MB** by that formula so it works on phones. The export tool prints the estimate. For a longer or finer record, use `--looks` (coarser pixels) or `--every-months` (fewer dates for the map). Beyond that, the format needs chunking: maps loaded by date range and point series served separately. That's a known next step (requirements 6.5–6.6).

The download size is about 180 KB per date at 621 × 469: 23 MB for the LA draft. The page first loads only the dates in the latest smoothing window, then the rest when someone plays, moves the slider or picks a spot.

The stress test repeated the LA frames to 504 dates; it is not included here.

## Shared content in latitude/longitude

Places, venues, stories and example notes (`data/site/la.json`) are stored as `[lat, lon]`. Faults and freeways (`data/layers/`) are stored as `[lon, lat]`, as in GeoJSON. The page places all of these on whatever grid the dataset uses. Anything outside the dataset's area is left off, and venues outside it are listed as "Outside this dataset".

Faults and freeways are rebuilt with `tools/faults_to_web.py` and `tools/roads_to_web.py` from USGS and Census GeoJSON.

`more_venues` in `data/site/la.json` holds the other LA-area 2028 competition venues (from the official venue list, positions from OpenStreetMap). They are found by search but not shown as buttons.

## Adding a new dataset

1. Export:
   ```bash
   micromamba run -n mintpy python tools/export_web.py MINTPY_DIR data/<name> --ts timeseries_ERA5_ramp_demErr.h5 --looks 2 --name "…" --credit "…" --ref-name "…" --sensor Sentinel-1 --corrections "…"
   ```
2. Open `index.html?data=<name>` and check "About this data". The data check must say "Passed".
3. Once a scientist has set them, add the display choices (`--noise-mm`, `--range-mm`, `--smooth-window-days`) and caveats.
4. To make it the default, change `'la'` in the page's dataset line.

## Testing the export tool

`tools/test_export_roundtrip.py` turns existing web datasets back into MintPy-format files (with MintPy's own writer), runs `export_web.py` on them, and checks that every value of every date, the no-data pattern, the grid, the dates and the reference come back unchanged. It also checks that `--looks 2` halves the grid. It needs no download:

```bash
micromamba run -n mintpy python -I tools/test_export_roundtrip.py SCRATCH_DIR data/la data/test-geo
```

On 11 Dec 2026 it passed for both the UTM and the latitude/longitude grid. It proves the tool's reading, encoding and metadata. It does not prove it handles every attribute variant in real MintPy output; run it on new MintPy files too.
