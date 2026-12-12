#!/usr/bin/env python3
"""Convert USGS Quaternary fault lines (GeoJSON, lon/lat) for the web page, in
longitude/latitude (WGS84), so they fit any dataset's grid.

Usage: faults_to_grid.py faults.geojson out.json

Keeps only the faults named in SHOW (USGS name -> name shown on the page).
Blind (buried) faults are flagged so the page can draw them differently.
Writes {"source", "faults": [{"n", "buried", "lines": [{"t": linetype,
"p": [[lon, lat], ...]}]}]}, rounded to 5 decimals (about 1 m),
points closer than about 50 m to the previous one dropped.
"""
import json, sys

SHOW = {
    'Newport-Inglewood-Rose Canyon fault zone': 'Newport-Inglewood fault',
    'Santa Monica fault': 'Santa Monica fault',
    'Hollywood fault': 'Hollywood fault',
    'Raymond fault': 'Raymond fault',
    'Sierra Madre fault zone': 'Sierra Madre fault',
    'Elsinore fault zone': 'Whittier fault',          # only its Whittier section is in the area
    'Palos Verdes fault zone': 'Palos Verdes fault',
    'Puente Hills blind thrust system': 'Puente Hills fault (buried)',
}

src, out = sys.argv[1:3]
faults = {}
for f in json.load(open(src))['features']:
    name = SHOW.get(f['properties']['fault_name'])
    if not name:
        continue
    g = f['geometry']
    parts = g['coordinates'] if g['type'] == 'MultiLineString' else [g['coordinates']]
    for part in parts:
        pts = []
        for lon, lat in part:
            p = [round(lon, 5), round(lat, 5)]
            if not pts or abs(p[0] - pts[-1][0]) + abs(p[1] - pts[-1][1]) >= 0.0005:
                pts.append(p)
        if len(pts) > 1:
            fa = faults.setdefault(name, {'n': name, 'buried': 'blind' in f['properties']['fault_name'], 'lines': []})
            fa['lines'].append({'t': f['properties']['linetype'], 'p': pts})
json.dump({'source': 'USGS Quaternary Fault and Fold Database (Qfaults, California layer)', 'coords': 'lon,lat (WGS84)',
           'faults': list(faults.values())}, open(out, 'w'), separators=(',', ':'))
for fa in faults.values():
    print(f"{fa['n']:30s} {len(fa['lines']):4d} lines {sum(len(l['p']) for l in fa['lines']):5d} points")
