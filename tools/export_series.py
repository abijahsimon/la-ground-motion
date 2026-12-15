#!/usr/bin/env python3
"""Add every acquisition date to an exported web dataset, for the point chart.

The map images (dNN.png) hold only the dates chosen with --every-months, so the
page's chart would show evenly spaced values and hide real gaps in the record.
This tool writes each pixel's FULL record (every date in the MintPy file) as
small tiles that the page fetches only for the spot someone picks:

  series/tYY_XX.png   one tile per TILE x TILE block of map pixels
                      (YY = tile row, XX = tile column, zero-padded to 2 digits)
                      width  = number of dates (one column per date, in order)
                      height = TILE*TILE (one row per pixel: row k = map pixel
                               (YY*TILE + k // TILE, XX*TILE + k % TILE))
                      value  = R*256 + G - 32768 mm, R*256 + G == 0 = no data
                      (the same encoding as dNN.png)

Tiles with no valid pixel are not written. meta.json gets a "series" entry
({"dates", "tile", "path"}). Values are made exactly as export_web.py makes the
map images (same file, looks, mask and first-date reference), and the tool
stops without writing meta.json unless every map date matches its dNN.png.

Run inside the MintPy environment after export_web.py, for example:
  micromamba run -n mintpy python -I tools/export_series.py data/la/mintpy data/la
"""
import argparse, json, os
import numpy as np
import h5py
from PIL import Image
from mintpy.utils import readfile
from mintpy.multilook import multilook_data

NODATA = -32768


def ml(a, n):
    return a if n == 1 else multilook_data(a, n, n, method='mean')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('mintpy_dir')
    p.add_argument('dataset_dir', help='folder written by export_web.py (holds meta.json and dNN.png)')
    p.add_argument('--tile', type=int, default=16, help='tile size in map pixels (default 16)')
    a = p.parse_args()

    meta_path = os.path.join(a.dataset_dir, 'meta.json')
    meta = json.load(open(meta_path))
    src = meta['source']
    n, T = int(src['looks']), a.tile
    ts_file = os.path.join(a.mintpy_dir, src['file'])

    # Same mask as export_web.py: the chosen mask, and the water mask if present.
    mask = readfile.read(os.path.join(a.mintpy_dir, src['mask']))[0].astype(bool)
    wm_path = os.path.join(a.mintpy_dir, 'waterMask.h5')
    if os.path.exists(wm_path):
        mask &= readfile.read(wm_path)[0].astype(bool)
    good = ml(mask.astype(np.float32), n) >= 0.5

    with h5py.File(ts_file, 'r') as f:
        dates = [d.decode() for d in f['date'][:]]
        H, W = meta['height'], meta['width']
        out = np.full((len(dates), H, W), NODATA, np.int16)
        first = f['timeseries'][0].astype(np.float32)
        for i in range(len(dates)):
            d = (f['timeseries'][i].astype(np.float32) - first)        # relative to the first date
            v = ml(d, n) * 1000.0                                      # millimetres
            v = np.where(np.isfinite(v) & good, np.rint(v), NODATA)
            v = np.clip(v, -32767, 32767).astype(np.int16)
            v[~good] = NODATA
            if v.shape != (H, W):
                raise SystemExit(f'grid {v.shape} does not match meta.json {(H, W)}')
            out[i] = v
            if i % 50 == 0:
                print(f'read {i + 1}/{len(dates)} dates', flush=True)

    # Check: every map date must equal its image exactly, or nothing is published.
    if dates[0] != meta['dates'][0]:
        raise SystemExit('first date differs from the map export; values would not share a reference')
    for k, d in enumerate(meta['dates']):
        img = np.asarray(Image.open(os.path.join(a.dataset_dir, f'd{k:02d}.png')).convert('RGBA')).astype(np.int32)
        u = img[..., 0] * 256 + img[..., 1]
        ref = np.where(u == 0, NODATA, u - 32768)
        bad = int((ref != out[dates.index(d)]).sum())
        if bad:
            raise SystemExit(f'map date {d}: {bad} pixels differ from d{k:02d}.png; not writing meta.json')
    print(f'check passed: all {len(meta["dates"])} map dates equal their images exactly')

    sdir = os.path.join(a.dataset_dir, 'series')
    os.makedirs(sdir, exist_ok=True)
    for old in os.listdir(sdir):
        if old.endswith('.png'):
            os.remove(os.path.join(sdir, old))
    written = total = 0
    for ty in range((H + T - 1) // T):
        for tx in range((W + T - 1) // T):
            blk = np.full((len(dates), T, T), NODATA, np.int16)
            part = out[:, ty * T:(ty + 1) * T, tx * T:(tx + 1) * T]
            blk[:, :part.shape[1], :part.shape[2]] = part
            if (blk == NODATA).all():
                continue
            u = np.where(blk == NODATA, 0, blk.astype(np.int32) + 32768).astype(np.uint16)
            u = u.reshape(len(dates), T * T).T                          # rows = pixels, columns = dates
            rgb = np.zeros((T * T, len(dates), 3), np.uint8)
            rgb[..., 0] = u >> 8
            rgb[..., 1] = u & 255
            path = os.path.join(sdir, f't{ty:02d}_{tx:02d}.png')
            Image.fromarray(rgb, 'RGB').save(path, optimize=True)
            written += 1
            total += os.path.getsize(path)

    meta['series'] = {'dates': dates, 'tile': T, 'path': 'series/t{ty}_{tx}.png'}
    with open(meta_path, 'w') as f:
        json.dump(meta, f, separators=(',', ':'))
    print(f'{len(dates)} dates, {written} tiles of {T}x{T} pixels, {total / 2**20:.1f} MB '
          f'(about {total / max(written, 1) / 1024:.0f} KB fetched per picked spot)')


if __name__ == '__main__':
    main()
