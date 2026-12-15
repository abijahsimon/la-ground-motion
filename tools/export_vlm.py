"""Put CA_VLM (vertical land motion, Govorcin et al. 2024) on the viewer's grid.

Usage:
    python -I tools/export_vlm.py <work_dir> <web_dataset_dir>

The source is CA_VLM.tif on Zenodo (record 11154177, CC-BY-4.0): one float32 map of
vertical velocity in mm/yr for 2015-2023, on a 0.000833 degree (about 90 m) WGS84 grid
covering California. The file is 645 MB, uncompressed, one row per strip. This script
fetches only the rows that cover the dataset's grid (about 35 MB) in one HTTP range
request. Zenodo refuses the many small requests that GDAL's /vsicurl/ would make.
A crop already in <work_dir>/CA_VLM_LA.tif is reused.

It then averages the crop onto the dataset grid (meta.json: epsg, x0, y0, dx, dy, width,
height) and writes <web_dataset_dir>/vlm.png in the same 16-bit encoding as the date
images: value = R*256 + G - 32768, with 0 = no data, in units of 0.01 mm/yr. It adds
meta['vlm'] to meta.json and changes nothing else in it.
"""
import json
import os
import struct
import sys
import urllib.request

import numpy as np
from osgeo import gdal, osr
from PIL import Image

gdal.UseExceptions()
URL = 'https://zenodo.org/records/11154177/files/CA_VLM.tif'
SCALE = 100  # stored integer = mm/yr * SCALE


def get(url, a, b):
    req = urllib.request.Request(url, headers={'Range': f'bytes={a}-{b}', 'User-Agent': 'viewer-export'})
    with urllib.request.urlopen(req, timeout=600) as r:
        data = r.read()
    if len(data) != b - a + 1:
        sys.exit(f'expected {b - a + 1} bytes, got {len(data)}')
    return data


def fetch_crop(out, lon0, lat0, lon1, lat1):
    head = get(URL, 0, 1048575)
    if head[:4] != b'II*\x00':
        sys.exit('expected a little-endian classic TIFF')
    off = struct.unpack('<I', head[4:8])[0]
    n = struct.unpack('<H', head[off:off + 2])[0]
    tags = {}
    for i in range(n):
        e = head[off + 2 + 12 * i: off + 14 + 12 * i]
        tag, typ, cnt = struct.unpack('<HHI', e[:8])
        tags[tag] = (typ, cnt, e[8:12])

    def one(tag):
        typ, cnt, v = tags[tag]
        return struct.unpack('<H' if typ == 3 else '<I', v[:2] if typ == 3 else v)[0]

    W, H = one(256), one(257)
    if one(259) != 1 or one(278) != 1 or one(258) != 32:
        sys.exit('expected uncompressed float32 with one row per strip')
    typ, cnt, v = tags[273]
    so = struct.unpack(f'<{cnt}I', head[struct.unpack('<I', v)[0]:][:4 * cnt])
    ps = struct.unpack('<3d', head[struct.unpack('<I', tags[33550][2])[0]:][:24])
    tp = struct.unpack('<6d', head[struct.unpack('<I', tags[33922][2])[0]:][:48])
    gx, gy, px = tp[3], tp[4], ps[0]
    r0, r1 = int((gy - lat1) / px), int((gy - lat0) / px) + 1
    c0, c1 = int((lon0 - gx) / px), int((lon1 - gx) / px) + 2
    row = W * 4
    if any(so[r] != so[r0] + (r - r0) * row for r in range(r0, r1 + 1)):
        sys.exit('rows are not stored one after another')
    print(f'fetching rows {r0}-{r1} ({(r1 - r0 + 1) * row / 1e6:.1f} MB of {W * H * 4 / 1e6:.0f} MB)')
    a = np.frombuffer(get(URL, so[r0], so[r1] + row - 1), '<f4').reshape(r1 - r0 + 1, W)[:, c0:c1]
    d = gdal.GetDriverByName('GTiff').Create(out, a.shape[1], a.shape[0], 1, gdal.GDT_Float32, ['COMPRESS=DEFLATE'])
    d.SetGeoTransform((gx + c0 * px, px, 0, gy - r0 * px, 0, -px))
    s = osr.SpatialReference()
    s.ImportFromEPSG(4326)
    d.SetProjection(s.ExportToWkt())
    b = d.GetRasterBand(1)
    b.WriteArray(a)
    b.SetNoDataValue(float('nan'))
    d = None


def main(work, web):
    meta_path = os.path.join(web, 'meta.json')
    m = json.load(open(meta_path))
    W, H = m['width'], m['height']
    x0, y0, dx, dy = m['x0'], m['y0'], m['dx'], m['dy']
    x1, y1 = x0 + W * dx, y0 + H * dy
    crop = os.path.join(work, 'CA_VLM_LA.tif')
    if not os.path.exists(crop):
        os.makedirs(work, exist_ok=True)
        s = osr.SpatialReference()
        s.ImportFromEPSG(m['epsg'])
        g = osr.SpatialReference()
        g.ImportFromEPSG(4326)
        g.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        t = osr.CoordinateTransformation(s, g)
        pts = [t.TransformPoint(x, y)[:2] for x in (x0, x1) for y in (y0, y1)]
        fetch_crop(crop, min(p[0] for p in pts) - .02, min(p[1] for p in pts) - .02,
                   max(p[0] for p in pts) + .02, max(p[1] for p in pts) + .02)
    ds = gdal.Warp('', crop, format='MEM', dstSRS=f"EPSG:{m['epsg']}",
                   outputBounds=(x0, min(y0, y1), x1, max(y0, y1)), xRes=abs(dx), yRes=abs(dy),
                   resampleAlg='average', srcNodata=float('nan'), dstNodata=float('nan'))
    v = ds.ReadAsArray().astype(float)
    if dy > 0:
        v = v[::-1]
    q = np.rint(v * SCALE)
    if np.nanmax(np.abs(q)) > 32767:  # -32768 would encode as 0, the no-data value
        sys.exit('value out of range for the 16-bit encoding')
    enc = np.where(np.isfinite(q), q + 32768, 0).astype(np.int64)
    rgb = np.zeros((H, W, 3), np.uint8)
    rgb[..., 0], rgb[..., 1] = enc >> 8, enc & 255
    out = os.path.join(web, 'vlm.png')
    Image.fromarray(rgb).save(out, optimize=True)
    back = np.asarray(Image.open(out).convert('RGB')).astype(int)
    dec = back[..., 0] * 256 + back[..., 1]
    if not np.array_equal(np.where(dec == 0, np.nan, (dec - 32768) / SCALE), np.where(np.isfinite(q), q / SCALE, np.nan), equal_nan=True):
        sys.exit('round trip failed: vlm.png does not decode to the values written')
    p = np.nanpercentile(v, [2, 98])
    m['vlm'] = {
        'path': 'vlm.png', 'scale': SCALE, 'units': 'mm/yr', 'period': '2015–2023',
        'name': 'Vertical land motion (CA_VLM)',
        'credit': 'Govorcin et al. 2024, CA_VLM, Zenodo doi:10.5281/zenodo.11154177, CC-BY-4.0',
        'doi': '10.5281/zenodo.11154177',
        'sign': 'positive = rising',
        'range': 5,
        'noise': 0.5,
        'note': 'noise is a placeholder for a scientist to set: averages under it read as “no clear trend”.',
        'about': ('Average vertical speed, 2015–2023, from Sentinel-1 ascending and descending '
                  'passes combined with GNSS, in a global reference frame (ITRF2014). One map, no dates. '
                  'Averaged here from about 90 m to the 120 m grid.'),
    }
    json.dump(m, open(meta_path, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(f'wrote {out}: {np.isfinite(v).mean():.0%} of the grid has a value; '
          f'2-98% range {p[0]:.1f} to {p[1]:.1f} mm/yr; {os.path.getsize(out) / 1e3:.0f} KB')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
