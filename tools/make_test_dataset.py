#!/usr/bin/env python3
"""Build a small TEST dataset in latitude/longitude (EPSG:4326) from an exported
web dataset in UTM, to check that the page adapts to a different grid, area,
date spacing and reference point. Not for publication as data.

Usage: make_test_dataset.py SRC_DIR OUT_DIR
  - grid: 0.0012 deg, lat 33.80-34.10, lon -118.48 to -118.10 (part of the LA area,
    so some venues fall outside)
  - every 2nd date; values re-referenced to the pixel nearest REF_LL
  - no 'display' block, so the page must fall back to its defaults
Prints expected values at a few points for checking the page.
"""
import json, os, sys
import numpy as np
from PIL import Image
from pyproj import Transformer

src, out = sys.argv[1:3]
REF_LL = (34.0407, -118.2468)        # downtown LA, a test reference only
STEP, LAT0, LAT1, LON0, LON1 = 0.0012, 34.10, 33.80, -118.48, -118.10
m = json.load(open(os.path.join(src, 'meta.json')))
os.makedirs(out, exist_ok=True)
NOD = 0

def load(i):
    a = np.array(Image.open(os.path.join(src, f'd{i:02d}.png')).convert('RGBA')).astype(np.int32)
    u = (a[..., 0] << 8) | a[..., 1]
    return np.where(u == 0, np.nan, u - 32768).astype(np.float64)

lats = LAT0 - STEP * (np.arange(int(round((LAT0 - LAT1) / STEP))) + .5)
lons = LON0 + STEP * (np.arange(int(round((LON1 - LON0) / STEP))) + .5)
LO, LA = np.meshgrid(lons, lats)
t = Transformer.from_crs(4326, m['epsg'], always_xy=True)
E, Nn = t.transform(LO, LA)
c = np.floor((E - m['x0']) / m['dx']).astype(int); r = np.floor((Nn - m['y0']) / m['dy']).astype(int)
ok = (c >= 0) & (r >= 0) & (c < m['width']) & (r < m['height'])
c, r = np.clip(c, 0, m['width'] - 1), np.clip(r, 0, m['height'] - 1)
idx = list(range(0, len(m['dates']), 2))
stack = np.stack([np.where(ok, load(i)[r, c], np.nan) for i in idx])
ri = int(np.argmin(np.abs(lats - REF_LL[0]))); ci = int(np.argmin(np.abs(lons - REF_LL[1])))
stack = stack - stack[:, ri:ri + 1, ci:ci + 1]
stack = stack - stack[0]
H, W = stack.shape[1:]
for k, f in enumerate(stack):
    u = np.where(np.isfinite(f), np.rint(f) + 32768, 0).astype(np.uint16)
    rgba = np.zeros((H, W, 4), np.uint8); rgba[..., 0] = u >> 8; rgba[..., 1] = u & 255; rgba[..., 3] = 255
    Image.fromarray(rgba, 'RGBA').save(os.path.join(out, f'd{k:02d}.png'), optimize=True)
sh = np.array(Image.open(os.path.join(src, 'shade.png')).convert('L'))[r, c]
Image.fromarray(sh.astype(np.uint8), 'L').save(os.path.join(out, 'shade.png'), optimize=True)
vals = np.where(np.isfinite(stack), np.rint(stack), -32768).astype(int)
rng = np.random.default_rng(3); vr, vc = np.nonzero(vals[-1] != -32768)
pick = rng.choice(len(vr), 8, replace=False)
meta = {'name': 'TEST ONLY: LA subset on a latitude/longitude grid', 'credit': 'Test copy derived from ' + m['name'],
        'dates': [m['dates'][i] for i in idx], 'width': W, 'height': H, 'nodata': -32768, 'units': 'mm',
        'epsg': 4326, 'x0': LON0, 'y0': LAT0, 'dx': STEP, 'dy': -STEP,
        'ref': {'r': ri, 'c': ci, 'date': m['dates'][0], 'name': 'test reference (downtown LA)'},
        'orbit': m['orbit'], 'heading_deg': m['heading_deg'], 'look_az_deg': m['look_az_deg'], 'incidence_deg': m['incidence_deg'],
        'sign': m['sign'], 'checks': [{'r': int(vr[k]), 'c': int(vc[k]), 'v': [int(x) for x in vals[:, vr[k], vc[k]]]} for k in pick],
        'source': {'file': 'derived test copy', 'dates_in_file': len(m['dates'])}, 'caveats': ['This is a test dataset for checking the page, not data for interpretation.']}
json.dump(meta, open(os.path.join(out, 'meta.json'), 'w'), separators=(',', ':'))
print(f'{len(idx)} dates, {W}x{H}')
for name, (la, lo) in {'Coliseum': (34.0141, -118.2879), 'Inglewood': (33.9535, -118.3392), 'probe': (33.95, -118.20)}.items():
    i, j = int((LAT0 - la) // STEP), int((lo - LON0) // STEP)
    print(name, 'row', i, 'col', j, 'last', vals[-1, i, j], 'pixel center', round(LAT0 - (i + .5) * STEP, 5), round(LON0 + (j + .5) * STEP, 5))
