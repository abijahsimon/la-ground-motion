#!/usr/bin/env python3
"""Export a MintPy time series to small web files for the Ground Motion Explorer.

Reads geocoded MintPy output, in UTM or latitude/longitude (EPSG:4326)
(timeseries*.h5, maskTempCoh.h5, optional waterMask.h5, inputs/geometryGeo.h5)
and writes to OUTDIR (format: see DATA_FORMAT.md):
  meta.json     grid, dates, units, reference, satellite geometry, display
                choices, caveats, check values
  dNN.png       one PNG per date: 16-bit millimetres packed into R (high byte)
                and G (low byte); value 0 means "no data"
  shade.png     grey hillshade from the DEM, for context under the colours

Displacement is shown relative to the FIRST date and to MintPy's reference
pixel. Averaging (--looks) uses MintPy's own multilook so it can be checked
against multilook.py.

Run inside the MintPy environment, for example:
  micromamba run -n mintpy python export_web.py MINTPY_DIR OUTDIR --looks 2 \
      --name "Los Angeles basin (2014-2026)" --ref-name "GPS station CIT1 (Caltech, Pasadena)"

Places, venues, stories, faults and freeways are not part of a dataset: the page
reads them in latitude/longitude from data/site and data/layers.
"""
import argparse, json, os
import numpy as np
from PIL import Image
from mintpy.utils import readfile
from mintpy.multilook import multilook_data

NODATA = -32768


def parse():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('mintpy_dir')
    p.add_argument('outdir')
    p.add_argument('--ts', default='timeseries_demErr.h5', help='time-series file inside mintpy_dir')
    p.add_argument('--looks', type=int, default=2, help='average N x N pixels (MintPy multilook, mean)')
    p.add_argument('--name', required=True, help='dataset name shown on the page')
    p.add_argument('--credit', default='', help='credit line shown on the page')
    p.add_argument('--ref-name', default='', help='name of the reference point, e.g. a GPS station')
    p.add_argument('--sensor', default='', help='satellite, e.g. Sentinel-1')
    p.add_argument('--corrections', default='', help='corrections applied, in words (e.g. "ERA5 troposphere, ramp, DEM error")')
    p.add_argument('--caveat', action='append', default=[], help='limitation shown on the page; repeatable')
    p.add_argument('--range-mm', type=float, help='color limit in mm (default: chosen by the page from the data)')
    p.add_argument('--noise-mm', type=float, help='changes smaller than this read as "no clear change" (scientist to set)')
    p.add_argument('--smooth-window-days', type=float, help='display smoothing window, full width in days (page default 150)')
    p.add_argument('--checks', type=int, default=12, help='number of test pixels stored for decode checks')
    p.add_argument('--mask', default='maskTempCoh.h5', help='mask file inside mintpy_dir (1 = keep)')
    p.add_argument('--every-months', type=int, default=0,
                   help='keep one acquisition per N calendar months (the one nearest the 15th); 0 = all dates')
    return p.parse_args()


def pick_dates(dates, every):
    """One acquisition per `every` calendar months: the one nearest the 15th."""
    if not every:
        return dates
    from datetime import date
    d = [date(int(x[:4]), int(x[4:6]), int(x[6:])) for x in dates]
    out, (y, m) = [], (d[0].year, d[0].month)
    while (y, m) <= (d[-1].year, d[-1].month):
        mid = date(y, m, 15)
        k = min(range(len(d)), key=lambda i: abs((d[i] - mid).days))
        if abs((d[k] - mid).days) <= 20 and dates[k] not in out:
            out.append(dates[k])
        m += every
        y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    if dates[0] not in out:
        out.insert(0, dates[0])
    return out


def ml(a, n):
    return a if n == 1 else multilook_data(a, n, n, method='mean')


def main():
    a = parse()
    os.makedirs(a.outdir, exist_ok=True)
    ts_file = os.path.join(a.mintpy_dir, a.ts)
    atr = readfile.read_attribute(ts_file)
    if 'Y_FIRST' not in atr:
        raise SystemExit('Needs geocoded (map-coordinate) MintPy output; run geocode.py first.')
    geo_deg = atr.get('X_UNIT', '').startswith('deg') or atr.get('EPSG') in (None, '4326')
    epsg = 4326 if geo_deg else int(atr['EPSG'])
    all_dates = [d.split('-')[-1] for d in readfile.get_slice_list(ts_file)]
    dates = pick_dates(all_dates, a.every_months)
    ts, _ = readfile.read(ts_file, datasetName=['timeseries-' + d for d in dates] if len(dates) < len(all_dates) else None)
    ts = ts.reshape(len(dates), *ts.shape[-2:])          # metres, (n, rows, cols)
    ts = ts - ts[0]                                      # relative to the first date

    mask = readfile.read(os.path.join(a.mintpy_dir, a.mask))[0].astype(bool)
    wm_path = os.path.join(a.mintpy_dir, 'waterMask.h5')
    if os.path.exists(wm_path):
        mask &= readfile.read(wm_path)[0].astype(bool)

    n = a.looks
    good = ml(mask.astype(np.float32), n) >= 0.5         # keep blocks that are at least half good
    out = np.stack([ml(f, n) for f in ts]) * 1000.0       # millimetres
    out = np.where(np.isfinite(out) & good[None], np.rint(out), NODATA)
    out = np.clip(out, -32767, 32767).astype(np.int16)
    out[:, ~good] = NODATA
    nd, H, W = out.shape

    # Pack each date as a PNG (value + 32768 split into two bytes).
    for i in range(nd):
        u = (out[i].astype(np.int32) + 32768).astype(np.uint16)
        rgba = np.zeros((H, W, 4), np.uint8)
        rgba[..., 0] = u >> 8
        rgba[..., 1] = u & 255
        rgba[..., 3] = 255
        Image.fromarray(rgba, 'RGBA').save(os.path.join(a.outdir, f'd{i:02d}.png'), optimize=True)

    # Hillshade from the DEM for context.
    geo = os.path.join(a.mintpy_dir, 'inputs', 'geometryGeo.h5')
    dem = ml(readfile.read(geo, datasetName='height')[0].astype(np.float32), n)
    dem = np.nan_to_num(dem, nan=np.nanmedian(dem))
    lat_c = float(atr['Y_FIRST']) + float(atr['Y_STEP']) * int(atr['LENGTH']) / 2 if geo_deg else 0
    px = abs(float(atr['X_STEP'])) * n * (111320 * np.cos(np.radians(lat_c)) if geo_deg else 1)   # metres
    py = abs(float(atr['Y_STEP'])) * n * (110540 if geo_deg else 1)
    gy, gx = np.gradient(dem, py, px)
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(45)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(shade, 0, 1)
    Image.fromarray((shade * 255).astype(np.uint8), 'L').save(os.path.join(a.outdir, 'shade.png'), optimize=True)
    inc = readfile.read(geo, datasetName='incidenceAngle')[0]
    inc_mean = float(np.nanmean(inc[inc > 0])) if np.any(inc > 0) else None

    x0, y0 = float(atr['X_FIRST']), float(atr['Y_FIRST'])
    dx, dy = float(atr['X_STEP']) * n, float(atr['Y_STEP']) * n

    # Test pixels so the page can confirm it decodes values exactly.
    rng = np.random.default_rng(7)
    vr, vc = np.nonzero(out[-1] != NODATA)
    pick = rng.choice(len(vr), size=min(a.checks, len(vr)), replace=False)
    checks = [{'r': int(vr[k]), 'c': int(vc[k]), 'v': [int(x) for x in out[:, vr[k], vc[k]]]} for k in pick]

    heading = float(atr.get('HEADING', 'nan'))
    side = int(atr.get('ANTENNA_SIDE', -1))              # -1 = right-looking
    look_az = (heading + (90 if side == -1 else -90)) % 360
    meta = {
        'name': a.name, 'credit': a.credit,
        'dates': dates, 'width': W, 'height': H, 'nodata': NODATA, 'units': 'mm',
        'pixel_m': round(px, 1), 'epsg': epsg, 'sensor': a.sensor,
        'x0': x0, 'y0': y0, 'dx': dx, 'dy': dy,
        'ref': {'r': int(atr['REF_Y']) // n, 'c': int(atr['REF_X']) // n, 'date': dates[0], 'name': a.ref_name},
        'orbit': atr.get('ORBIT_DIRECTION', '').lower(), 'heading_deg': round(heading % 360, 1),
        'look_az_deg': round(look_az, 1), 'incidence_deg': round(inc_mean, 1) if inc_mean else None,
        'sign': 'positive = toward the satellite', 'checks': checks,
        'corrections': a.corrections or 'not stated', 'caveats': a.caveat,
        'display': {k: v for k, v in (('range_mm', a.range_mm), ('noise_mm', a.noise_mm), ('smooth_window_days', a.smooth_window_days)) if v is not None},
        'source': {'file': a.ts, 'processor': atr.get('PROCESSOR'), 'looks': n, 'mask': a.mask,
                   'dates_in_file': len(all_dates), 'every_months': a.every_months},
    }
    with open(os.path.join(a.outdir, 'meta.json'), 'w') as f:
        json.dump(meta, f, separators=(',', ':'))
    valid = out[-1] != NODATA
    print(f'{nd} dates, {W}x{H} px at {px:.0f} m, {valid.mean()*100:.0f}% valid, '
          f'last-date range {out[-1][valid].min()}..{out[-1][valid].max()} mm')
    mem = W * H * nd * 2 / 2**20
    print(f'browser memory for the full record: about {mem:.0f} MB'
          + ('  (over ~250 MB: phones may struggle; use --looks or --every-months)' if mem > 250 else ''))


if __name__ == '__main__':
    main()
