#!/usr/bin/env python3
"""Convert US Census TIGER primary roads (freeways; GeoJSON, lon/lat) for the web page in
longitude/latitude (WGS84), simplified for drawing, each tagged with its route number
where known.

Usage: roads_to_grid.py roads.geojson out.json

Source: TIGERweb Transportation MapServer, layer 2 (Primary Roads), queried
by the map's bounding box. Public domain (US Census Bureau).
Writes {"source", "roads": [{"r": route number or "", "p": [[lon, lat], ...]}]}, rounded to 5 decimals.
"""
import json, re, sys

# Segments are named either by number ("I- 405") or by freeway name; the names
# below are mapped to their best-known route number, for labels only.
NAMES = {
    'San Diego Fwy': '405', 'Santa Monica Fwy': '10', 'San Bernardino Fwy': '10',
    'W San Bernadino Fwy': '10', 'Harbor Fwy': '110', 'N Harbor Fwy': '110',
    'Harbor Frwy & Transit Way': '110', 'Pasadena Fwy': '110', 'Hollywood Fwy': '101',
    'Ventura Fwy': '101', 'Santa Ana Fwy': '5', 'S Santa Ana Fwy': '5', 'Golden State Fwy': '5',
    'Long Beach Fwy': '710', 'San Gabriel River Fwy': '605', 'Artesia Fwy': '91',
    'Riverside Fwy': '91', 'Glenn Anderson Frwy & Transit Way': '105', 'Century Fwy': '105',
    'Pomona Fwy': '60', 'Orange Fwy': '57', 'Foothill Fwy': '210', 'Glendale Fwy': '2',
    'Costa Mesa Fwy': '55', 'Garden Grove Fwy': '22', 'Marina Fwy': '90',
}
TOL = 0.0004   # simplification tolerance, degrees (about 40 m)


def rdp(pts, tol):
    """Douglas-Peucker line simplification."""
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    L = (dx * dx + dy * dy) ** 0.5 or 1e-9
    i, dmax = 0, -1.0
    for k in range(1, len(pts) - 1):
        d = abs(dy * (pts[k][0] - x1) - dx * (pts[k][1] - y1)) / L
        if d > dmax:
            i, dmax = k, d
    if dmax <= tol:
        return [pts[0], pts[-1]]
    return rdp(pts[:i + 1], tol)[:-1] + rdp(pts[i:], tol)


def route(name):
    m = re.match(r'(?:I-|State Rte|US Hwy)\s*(\d+)', name or '')
    return m.group(1) if m else NAMES.get(name, '')


src, out = sys.argv[1:3]
roads = []
for f in json.load(open(src))['features']:
    g = f['geometry']
    parts = g['coordinates'] if g['type'] == 'MultiLineString' else [g['coordinates']]
    for part in parts:
        pts = []
        for lon, lat in part:
            pts.append((lon, lat))
        pts = [[round(x, 5), round(y, 5)] for x, y in rdp(pts, TOL)]
        if len(pts) > 1:
            roads.append({'r': route(f['properties'].get('NAME')), 'p': pts})
json.dump({'source': 'US Census Bureau TIGER/Line primary roads (TIGERweb)', 'coords': 'lon,lat (WGS84)', 'roads': roads},
          open(out, 'w'), separators=(',', ':'))
print(len(roads), 'lines', sum(len(r['p']) for r in roads), 'points;',
      'unlabeled:', sum(1 for r in roads if not r['r']))
