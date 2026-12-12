#!/usr/bin/env python3
"""Round-trip test of export_web.py, without downloading anything.

For each web dataset given (for example data/la, a UTM grid, and
data/test-geo, a latitude/longitude grid):
  1. rebuild MintPy-format files from it (timeseries.h5 in metres, maskTempCoh.h5,
     inputs/geometryGeo.h5) with MintPy's own writer;
  2. run export_web.py on them (--looks 1);
  3. check that every value of every date, the no-data pattern, the grid, the
     dates and the reference come back exactly as they started.
Also runs once with --looks 2 to check that the averaging path works.

Run inside the MintPy environment:
  micromamba run -n mintpy python -I tools/test_export_roundtrip.py WORKDIR data/la data/test-geo
Exits non-zero if any check fails.
"""
import json, os, subprocess, sys
import numpy as np
from PIL import Image
from mintpy.utils import writefile

HERE = os.path.dirname(os.path.abspath(__file__))
NODATA = -32768


def read_frames(d, meta):
    out = []
    for i in range(len(meta['dates'])):
        a = np.array(Image.open(os.path.join(d, f'd{i:02d}.png')).convert('RGBA')).astype(np.int32)
        u = (a[..., 0] << 8) | a[..., 1]
        out.append(np.where(u == 0, NODATA, u - 32768))
    return np.stack(out)


def to_mintpy(src, dst):
    meta = json.load(open(os.path.join(src, 'meta.json')))
    mm = read_frames(src, meta)
    n, H, W = mm.shape
    geo = meta['epsg'] == 4326
    ts = np.where(mm == NODATA, np.nan, mm / 1000.0).astype(np.float32)
    atr = {'FILE_TYPE': 'timeseries', 'LENGTH': str(H), 'WIDTH': str(W),
           'X_FIRST': str(meta['x0']), 'Y_FIRST': str(meta['y0']), 'X_STEP': str(meta['dx']), 'Y_STEP': str(meta['dy']),
           'X_UNIT': 'degrees' if geo else 'meters', 'Y_UNIT': 'degrees' if geo else 'meters', 'EPSG': str(meta['epsg']),
           'REF_Y': str(meta['ref']['r']), 'REF_X': str(meta['ref']['c']), 'REF_DATE': meta['dates'][0],
           'HEADING': str(meta.get('heading_deg', 190.0)), 'ORBIT_DIRECTION': meta.get('orbit', 'descending').upper(),
           'ANTENNA_SIDE': '-1', 'PROCESSOR': 'roundtrip-test', 'UNIT': 'm'}
    os.makedirs(os.path.join(dst, 'inputs'), exist_ok=True)
    writefile.write({'timeseries': ts, 'date': np.array(meta['dates'], dtype=np.bytes_), 'bperp': np.zeros(n, np.float32)},
                    out_file=os.path.join(dst, 'timeseries.h5'), metadata=atr)
    writefile.write({'mask': np.any(mm != NODATA, axis=0)}, out_file=os.path.join(dst, 'maskTempCoh.h5'),
                    metadata={**atr, 'FILE_TYPE': 'mask', 'UNIT': '1'})
    writefile.write({'height': np.zeros((H, W), np.float32), 'incidenceAngle': np.full((H, W), meta.get('incidence_deg') or 40.0, np.float32)},
                    out_file=os.path.join(dst, 'inputs', 'geometryGeo.h5'), metadata={**atr, 'FILE_TYPE': 'geometry', 'UNIT': 'm'})
    return meta, mm


def export(mdir, out, looks):
    cmd = [sys.executable, '-I', os.path.join(HERE, 'export_web.py'), mdir, out, '--ts', 'timeseries.h5', '--looks', str(looks),
           '--name', 'round-trip test', '--ref-name', 'test reference', '--sensor', 'Sentinel-1', '--corrections', 'none',
           '--caveat', 'test only', '--noise-mm', '20', '--smooth-window-days', '150']
    r = subprocess.run(cmd, capture_output=True, text=True)
    print('   ', (r.stdout + r.stderr).strip().replace('\n', '\n    '))
    if r.returncode:
        raise SystemExit('export_web.py failed')


fails = 0
def check(name, ok):
    global fails
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    fails += not ok

work = sys.argv[1]
for src in sys.argv[2:]:
    tag = os.path.basename(os.path.normpath(src))
    print(f'== {tag}')
    mdir, out1, out2 = (os.path.join(work, tag, x) for x in ('mintpy', 'web1', 'web2'))
    meta, mm = to_mintpy(src, mdir)
    export(mdir, out1, 1)
    m1 = json.load(open(os.path.join(out1, 'meta.json')))
    back = read_frames(out1, m1)
    check('shape', back.shape == mm.shape)
    check('no-data pattern identical', back.shape == mm.shape and bool(np.array_equal(back == NODATA, mm == NODATA)))
    check('every value identical', back.shape == mm.shape and bool(np.array_equal(back, mm)))
    check('dates', m1['dates'] == meta['dates'])
    check('grid (epsg, x0, y0, dx, dy)', all(np.isclose(m1[k], meta[k]) for k in ('x0', 'y0', 'dx', 'dy')) and m1['epsg'] == meta['epsg'])
    check('reference pixel and date', (m1['ref']['r'], m1['ref']['c'], m1['ref']['date']) == (meta['ref']['r'], meta['ref']['c'], meta['dates'][0]))
    check('reference name, corrections, caveats, display', m1['ref']['name'] == 'test reference' and m1['corrections'] == 'none'
          and m1['caveats'] == ['test only'] and m1['display'] == {'noise_mm': 20.0, 'smooth_window_days': 150.0})
    check(f"pixel size plausible ({m1['pixel_m']} m vs {meta.get('pixel_m')})", abs(m1['pixel_m'] - (meta.get('pixel_m') or m1['pixel_m'])) / m1['pixel_m'] < 0.05)
    check('check pixels decode', all(back[:, c['r'], c['c']].tolist() == c['v'] for c in m1['checks']))
    export(mdir, out2, 2)
    m2 = json.load(open(os.path.join(out2, 'meta.json')))
    check('looks 2 halves the grid', (m2['width'], m2['height']) == (meta['width'] // 2, meta['height'] // 2) and np.isclose(m2['dx'], 2 * meta['dx']))
print('ALL PASSED' if not fails else f'{fails} FAILED')
sys.exit(1 if fails else 0)
