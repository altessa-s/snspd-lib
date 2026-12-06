# Copyright 2026 ALTESSA SOLUTIONS INC.
# Use of this source code is governed by an MIT-style license that can be
# found in the LICENSE file.
"""Compare spd_open + free on the same synthetic tiles across shared builds."""
from contextlib import closing
import ctypes as c
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
import time

from generate_fixtures import layer, png


def reader(path):
    lib = c.CDLL(path)
    lib.spd_open.argtypes = [c.c_void_p, c.c_size_t, c.c_void_p,
                             c.POINTER(c.c_void_p), c.c_void_p]
    lib.spd_open.restype = c.c_int
    lib.spd_drawing_free.argtypes = [c.c_void_p]
    lib.spd_drawing_free.restype = None

    def run(data):
        drawing = c.c_void_p()
        if lib.spd_open(data, len(data), None, c.byref(drawing), None):
            raise RuntimeError(f'{path}: spd_open failed')
        lib.spd_drawing_free(drawing)

    return run


def measure(paths):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'tiles.spd'
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE config(name TEXT PRIMARY KEY,value BLOB)')
            db.executemany('INSERT INTO config VALUES (?,?)',
                           [('fmt_ver', b'2'), ('ls', layer(1, b'L'))])
            db.execute('CREATE TABLE surface_1(tid INTEGER PRIMARY KEY NOT NULL,'
                       'tile BLOB NOT NULL) WITHOUT ROWID')
            tile = png()
            db.executemany('INSERT INTO surface_1 VALUES (?,?)',
                           ((i, tile) for i in range(32768)))
            db.commit()
        data = path.read_bytes()

    readers = [reader(path) for path in paths]
    times = [[] for _ in paths]
    for run in readers:
        for _ in range(3):
            run(data)
    for sample in range(9):
        indices = range(len(readers))
        if sample % 2:
            indices = reversed(indices)
        for i in indices:
            start = time.perf_counter()
            for _ in range(5):
                readers[i](data)
            times[i].append(1000 * (time.perf_counter() - start) / 5)
    for path, samples in zip(paths, times):
        print(f'{path}: median {statistics.median(samples):.2f} ms '
              f'({len(samples)} batches of 5 opens, 32768 tiles, {len(data)} file bytes)')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit('usage: bench_tiles.py shared-library [shared-library ...]')
    measure(sys.argv[1:])
