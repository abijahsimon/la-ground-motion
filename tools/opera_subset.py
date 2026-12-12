#!/usr/bin/env python3
"""Download only an area of OPERA DISP-S1 files, using HTTPS byte ranges.

For each product of one frame, reads `displacement` and `recommended_mask`
(plus `water_mask` once) inside a fixed pixel window and saves them to a small
HDF5 file named like the product. Finished files are skipped, so the command
can be re-run after an interruption.

Earthdata Login comes from ~/.netrc (handled by `requests`; never read here).

Example (LA basin in frame 18904):
  python opera_subset.py --frame 18904 --rows 2385 4262 --cols 2509 4995 \
      --out data/la/subsets --workers 8
"""
import argparse, os, sys, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor, as_completed

import h5py
import numpy as np
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from remote_h5 import RangeFile  # noqa: E402

_local = threading.local()


def session():
    if not hasattr(_local, 's'):
        _local.s = requests.Session()
    return _local.s


def chunk_ranges(dset, r0, r1, c0, c1):
    """Byte ranges (offset, size) of the stored chunks covering the window."""
    cr, cc = dset.chunks
    out = []
    for r in range(r0 // cr * cr, r1, cr):
        for c in range(c0 // cc * cc, c1, cc):
            info = dset.id.get_chunk_info_by_coord((r, c))
            if info.byte_offset is not None and info.size:
                out.append((info.byte_offset, info.size))
    return out


def fetch_one(url, outdir, r0, r1, c0, c1, want_water):
    name = url.rsplit('/', 1)[-1].replace('.nc', '.h5')
    dst = os.path.join(outdir, name)
    if os.path.exists(dst):
        return name, 0, 0.0, 'skip'
    t = time.time()
    for attempt in range(4):
        try:
            f = RangeFile(url, session=session(), block=256 * 1024, max_blocks=64)
            with h5py.File(f, 'r') as h:
                names = ['displacement', 'recommended_mask'] + (['water_mask'] if want_water else [])
                ranges = [rg for n in names for rg in chunk_ranges(h[n], r0, r1, c0, c1)]
                f.prefetch(ranges)
                disp = h['displacement'][r0:r1, c0:c1].astype(np.float32)
                mask = h['recommended_mask'][r0:r1, c0:c1]
                water = h['water_mask'][r0:r1, c0:c1] if want_water else None
                ref_time = float(h['reference_time'][0])
                sec_time = float(h['time'][0])
                ref_units = h['reference_time'].attrs.get('units', b'')
                sec_units = h['time'].attrs.get('units', b'')
            tmp = dst + '.part'
            with h5py.File(tmp, 'w') as o:
                kw = dict(compression='gzip', compression_opts=4, chunks=(256, 256), shuffle=True)
                o.create_dataset('displacement', data=disp, **kw)
                o.create_dataset('recommended_mask', data=mask, **kw)
                if water is not None:
                    o.create_dataset('water_mask', data=water, **kw)
                o.attrs.update(source=url, window=[r0, r1, c0, c1],
                               reference_time=ref_time, time=sec_time,
                               reference_time_units=ref_units, time_units=sec_units)
            os.replace(tmp, dst)
            return name, f.bytes, time.time() - t, 'ok'
        except Exception as e:  # retry network hiccups
            if attempt == 3:
                return name, 0, time.time() - t, 'FAIL ' + ''.join(traceback.format_exception_only(e)).strip()
            time.sleep(5 * (attempt + 1))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--frame', type=int, required=True)
    p.add_argument('--rows', type=int, nargs=2, required=True)
    p.add_argument('--cols', type=int, nargs=2, required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--workers', type=int, default=8)
    p.add_argument('--first', type=int, default=0, help='only the first N products (for testing)')
    a = p.parse_args()
    from opera_utils.disp import search
    prods = sorted(search(frame_id=a.frame), key=lambda q: (q.secondary_datetime, q.reference_datetime))
    urls = [q.filename for q in prods]
    if a.first:
        urls = urls[:a.first]
    os.makedirs(a.out, exist_ok=True)
    (r0, r1), (c0, c1) = a.rows, a.cols
    print(f'{len(urls)} products, window rows {r0}-{r1} cols {c0}-{c1}', flush=True)
    t0, total, done, fails = time.time(), 0, 0, []
    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(fetch_one, u, a.out, r0, r1, c0, c1, i == 0) for i, u in enumerate(urls)]
        for fu in as_completed(futs):
            name, nbytes, secs, status = fu.result()
            done += 1
            total += nbytes
            if status.startswith('FAIL'):
                fails.append(name)
            el = time.time() - t0
            print(f'[{done}/{len(urls)}] {status} {name[:60]} {nbytes/1e6:.1f} MB {secs:.0f}s | '
                  f'total {total/1e9:.2f} GB, {el/60:.1f} min', flush=True)
    print(f'DONE {done - len(fails)} ok, {len(fails)} failed, {total/1e9:.2f} GB in {(time.time()-t0)/60:.1f} min', flush=True)
    for n in fails:
        print('failed:', n)


if __name__ == '__main__':
    main()
