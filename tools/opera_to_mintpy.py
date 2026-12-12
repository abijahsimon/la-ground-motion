#!/usr/bin/env python3
"""Turn OPERA DISP-S1 area subsets (from opera_subset.py) into MintPy files.

Writes to OUTDIR, in MintPy's own formats:
  timeseries.h5                    continuous displacement (m), one start date
  recommended_mask_90thresh.h5     pixel kept by OPERA's recommended_mask in
                                   >= 90 % of dates (opera-utils' default rule)
  waterMask.h5                     OPERA water mask (1 = land)
  inputs/geometryGeo.h5            DEM height, incidence and azimuth angles
                                   from the OPERA DISP-S1 static layers

Changing reference dates are joined with opera-utils' own
`rebase_timeseries`. The series is then referenced in space to a point
(mean of a small window around it), stored as REF_Y/REF_X/REF_LAT/REF_LON.
Not applied: troposphere, ionosphere and solid-earth-tide corrections.
"""
import argparse, glob, os
import numpy as np
import h5py
from osgeo import gdal, osr
from opera_utils.disp import DispProduct
from opera_utils.disp._rebase import rebase_timeseries


def parse():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('subsets_dir')
    p.add_argument('static_dir', help='folder with dem.tif and line_of_sight_enu.tif cut to the same window')
    p.add_argument('outdir')
    p.add_argument('--frame-x0', type=float, required=True, help='left edge (m) of the full frame grid')
    p.add_argument('--frame-y0', type=float, required=True, help='top edge (m) of the full frame grid')
    p.add_argument('--epsg', type=int, required=True)
    p.add_argument('--ref-lat', type=float, required=True)
    p.add_argument('--ref-lon', type=float, required=True)
    p.add_argument('--ref-half', type=int, default=2, help='reference window half-size in pixels (2 -> 5x5)')
    p.add_argument('--block', type=int, default=256, help='rows processed at a time')
    return p.parse_args()


def write(path, dsets, attrs):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with h5py.File(path, 'w') as f:
        for k, v in dsets.items():
            f.create_dataset(k, data=v, chunks=True if np.ndim(v) > 1 else None)
        f.attrs.update({k: str(v) for k, v in attrs.items()})


def main():
    a = parse()
    files = glob.glob(os.path.join(a.subsets_dir, '*.h5'))
    prods = [DispProduct.from_filename(os.path.basename(f)[:-3] + '.nc') for f in files]
    order = np.argsort([p.secondary_datetime for p in prods], kind='stable')
    files, prods = [files[i] for i in order], [prods[i] for i in order]
    secs = [p.secondary_datetime for p in prods]
    if len(set(secs)) != len(secs):
        raise SystemExit('Two products share a date; keep one before converting.')
    refs = [p.reference_datetime for p in prods]
    with h5py.File(files[0]) as f:
        r0, r1, c0, c1 = [int(v) for v in f.attrs['window']]
        water = next((h5py.File(x)['water_mask'][()] for x in files if 'water_mask' in h5py.File(x)), None)
    ny, nx, nt = r1 - r0, c1 - c0, len(files)
    dates = [refs[0].strftime('%Y%m%d')] + [s.strftime('%Y%m%d') for s in secs]   # first reference = zero

    x_first, y_first = a.frame_x0 + c0 * 30.0, a.frame_y0 - r0 * 30.0
    srs = osr.SpatialReference(); srs.ImportFromEPSG(a.epsg)
    ll = osr.SpatialReference(); ll.ImportFromEPSG(4326); ll.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ex, ey, _ = osr.CoordinateTransformation(ll, srs).TransformPoint(a.ref_lon, a.ref_lat)
    ref_y, ref_x = int((y_first - ey) // 30), int((ex - x_first) // 30)

    # Geometry from the static layers (same window, same grid).
    dem = gdal.Open(os.path.join(a.static_dir, 'dem.tif')).ReadAsArray().astype(np.float32)
    enu = gdal.Open(os.path.join(a.static_dir, 'line_of_sight_enu.tif')).ReadAsArray().astype(np.float32)
    east, north, up = enu
    inc = np.degrees(np.arccos(up))
    az = (-np.degrees(np.arctan2(east, north))) % 360          # opera-utils / MintPy convention
    look_from_sat = (np.degrees(np.arctan2(-east, -north))) % 360   # direction the radar looks, ground-ward
    look = float(np.degrees(np.arctan2(np.nanmean(np.sin(np.radians(look_from_sat))), np.nanmean(np.cos(np.radians(look_from_sat))))) % 360)
    heading = (look - 90) % 360                                 # Sentinel-1 is right-looking
    orbit = 'DESCENDING' if 90 < heading < 270 else 'ASCENDING'
    if dem.shape != (ny, nx):
        raise SystemExit(f'static layers {dem.shape} do not match window {(ny, nx)}')

    attrs = dict(FILE_TYPE='timeseries', UNIT='m', DATA_TYPE='float32', LENGTH=ny, WIDTH=nx,
                 X_FIRST=x_first, Y_FIRST=y_first, X_STEP=30.0, Y_STEP=-30.0, X_UNIT='meters', Y_UNIT='meters',
                 EPSG=a.epsg, PLATFORM='Sentinel-1', PROCESSOR='opera_disp_s1', WAVELENGTH=0.05546576,
                 ORBIT_DIRECTION=orbit, HEADING=round(heading, 2), ANTENNA_SIDE=-1, HEIGHT=750000.0,
                 REF_DATE=dates[0], START_DATE=dates[0], END_DATE=dates[-1],
                 REF_Y=ref_y, REF_X=ref_x, REF_LAT=a.ref_lat, REF_LON=a.ref_lon,
                 REF_WINDOW=f'{2*a.ref_half+1}x{2*a.ref_half+1} mean',
                 OPERA_FRAME=prods[0].frame_id, OPERA_WINDOW=f'rows {r0}-{r1} cols {c0}-{c1}',
                 CORRECTIONS='none (no troposphere, ionosphere or solid-earth-tide correction)')

    # Reliability mask: kept in >= 90 % of dates.
    cnt = np.zeros((ny, nx), np.int32)
    for f in files:
        cnt += h5py.File(f)['recommended_mask'][()] == 1
    reliable = cnt >= int(np.ceil(0.9 * nt))

    # Time series in row blocks: rebase in time, then reference in space.
    os.makedirs(a.outdir, exist_ok=True)
    ts_path = os.path.join(a.outdir, 'timeseries.h5')
    with h5py.File(ts_path, 'w') as out:
        ts = out.create_dataset('timeseries', (nt + 1, ny, nx), np.float32, chunks=(1, min(256, ny), min(256, nx)))
        out.create_dataset('date', data=np.array(dates, dtype='S8'))
        out.create_dataset('bperp', data=np.zeros(nt + 1, np.float32))
        out.attrs.update({k: str(v) for k, v in attrs.items()})
        ts[0] = 0
        for b0 in range(0, ny, a.block):
            b1 = min(ny, b0 + a.block)
            blk = np.stack([h5py.File(f)['displacement'][b0:b1] for f in files])
            ts[1:, b0:b1] = rebase_timeseries(blk, refs)
            print(f'rows {b0}-{b1} of {ny}', flush=True)
        h = a.ref_half
        win = ts[:, ref_y - h:ref_y + h + 1, ref_x - h:ref_x + h + 1]
        refv = np.nanmean(win.reshape(nt + 1, -1), axis=1)
        if not np.all(np.isfinite(refv)):
            raise SystemExit('reference window has no valid data on some dates; choose another point')
        for i in range(nt + 1):
            ts[i] = ts[i] - refv[i]
    print('reference window reliable fraction:', float(reliable[ref_y - h:ref_y + h + 1, ref_x - h:ref_x + h + 1].mean()))

    m_attrs = {k: v for k, v in attrs.items() if not k.startswith(('REF_DATE', 'START_DATE', 'END_DATE'))}
    write(os.path.join(a.outdir, 'recommended_mask_90thresh.h5'), {'mask': reliable.astype(np.int8)},
          m_attrs | dict(FILE_TYPE='mask', DATA_TYPE='int8', UNIT='1'))
    if water is not None:
        write(os.path.join(a.outdir, 'waterMask.h5'), {'waterMask': (water == 1).astype(np.int8)},
              m_attrs | dict(FILE_TYPE='waterMask', DATA_TYPE='int8', UNIT='1'))
    write(os.path.join(a.outdir, 'inputs', 'geometryGeo.h5'),
          {'height': dem, 'incidenceAngle': inc.astype(np.float32), 'azimuthAngle': az.astype(np.float32)},
          m_attrs | dict(FILE_TYPE='geometry', UNIT='1'))
    print(f'{nt + 1} dates {dates[0]}..{dates[-1]}, {ny}x{nx} px, heading {heading:.1f}, look {look:.1f}, '
          f'{orbit}, reliable {reliable.mean()*100:.0f}%, ref pixel r{ref_y} c{ref_x}')


if __name__ == '__main__':
    main()
