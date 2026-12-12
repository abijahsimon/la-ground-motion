"""Read parts of a remote HDF5/netCDF file over HTTPS with byte-range requests.

Earthdata Login is handled by `requests`, which takes the user's credentials
from ~/.netrc for urs.earthdata.nasa.gov (this code never reads or stores them).
The data URL is resolved once to its final (signed) address; after that only
the byte ranges h5py asks for are downloaded, in blocks, and counted.
"""
import io
from collections import OrderedDict

import requests


class RangeFile(io.RawIOBase):
    def __init__(self, url, session=None, block=1 << 20, max_blocks=256):
        self.s = session or requests.Session()
        r = self.s.get(url, headers={'Range': 'bytes=0-0'}, stream=True, timeout=60)
        if r.status_code != 206:
            raise RuntimeError(f'range request refused: HTTP {r.status_code} ({r.url.split("?")[0]})')
        self.size = int(r.headers['Content-Range'].split('/')[-1])
        self.url = r.url                       # final signed URL
        r.close()
        self.block, self.max_blocks = block, max_blocks
        self.cache = OrderedDict()
        self.pos = 0
        self.bytes = 0                         # bytes actually downloaded
        self.requests = 0
        self.extents = []                      # prefetched (start, bytes)

    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos

    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos

    def _get(self, i):
        if i in self.cache:
            self.cache.move_to_end(i)
            return self.cache[i]
        a = i * self.block
        b = min(a + self.block, self.size) - 1
        r = self.s.get(self.url, headers={'Range': f'bytes={a}-{b}'}, timeout=120)
        r.raise_for_status()
        data = r.content
        self.bytes += len(data)
        self.requests += 1
        self.cache[i] = data
        if len(self.cache) > self.max_blocks:
            self.cache.popitem(last=False)
        return data

    def prefetch(self, ranges, gap=64 * 1024, threads=4):
        """Download the given (offset, size) ranges, merged when close, in parallel."""
        from concurrent.futures import ThreadPoolExecutor
        merged = []
        for a, n in sorted(ranges):
            if merged and a <= merged[-1][1] + gap:
                merged[-1][1] = max(merged[-1][1], a + n)
            else:
                merged.append([a, a + n])

        def get(ab):
            a, b = ab
            r = self.s.get(self.url, headers={'Range': f'bytes={a}-{b - 1}'}, timeout=300)
            r.raise_for_status()
            if len(r.content) != b - a:
                raise IOError(f'short read {len(r.content)} != {b - a}')
            return a, r.content

        with ThreadPoolExecutor(threads) as ex:
            for a, data in ex.map(get, merged):
                self.extents.append((a, data))
                self.bytes += len(data)
                self.requests += 1

    def readinto(self, buf):
        n = min(len(buf), self.size - self.pos)
        if n <= 0:
            return 0
        for a, data in self.extents:
            if a <= self.pos and self.pos + n <= a + len(data):
                o = self.pos - a
                memoryview(buf)[:n] = data[o:o + n]
                self.pos += n
                return n
        out, p, end = memoryview(buf), self.pos, self.pos + n
        while p < end:
            i = p // self.block
            blk = self._get(i)
            o = p - i * self.block
            k = min(len(blk) - o, end - p)
            out[p - self.pos:p - self.pos + k] = blk[o:o + k]
            p += k
        self.pos = end
        return n
