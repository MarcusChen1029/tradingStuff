"""The quotes Dukascopy's own server did not give in time, from a public copy of them on Hugging Face, into data/hf/.

Only the parts of a month that lie around a news time whose original files are not all on disk (data/duka/).
Each month becomes one .npz with the raw columns. verify_copy.py checks the copy against the original files.

python -I fetch_copy.py size     how much there is to get
python -I fetch_copy.py fetch    get it (can be stopped and started again)
"""
import io
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path += [str(HERE), os.path.join(os.environ["APPDATA"], "Python", "Python314", "site-packages")]      # -I leaves these out

import numpy as np
import pyarrow.parquet as pq

import fetch_ticks

OUT = HERE / "data" / "hf"
BASE = "https://huggingface.co/datasets/Henrik404/dukascopy-ticks/resolve/main/data"
LAST = {"EURUSD": "2026-04", "XAUUSD": "2026-03"}                     # the copy ends here
HOUR = 3_600_000
BEFORE, AFTER = 5 * HOUR, 4 * HOUR                                    # 4 hours for the ATR, one more so that a price stands at its start
COLUMNS = ["timestamp", "bid", "ask", "bid_volume", "ask_volume"]
TAIL = 1 << 16
ONE = threading.Lock()


def wanted():
    """{(pair, month): [(from, to), ...]} for the news times without all original files."""
    out = defaultdict(list)
    for t in fetch_ticks.news():
        for pair in fetch_ticks.PAIRS:
            if all((fetch_ticks.OUT / p).exists() for p in fetch_ticks.paths(t) if p.startswith(pair)):
                continue
            for name in sorted({fetch_ticks.utc(m).strftime("%Y-%m") for m in (t - BEFORE, t + AFTER)}):
                if name <= LAST[pair]:
                    out[pair, name].append((t - BEFORE, t + AFTER))
    return out


def get(url, rng):
    for attempt in range(6):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "python-urllib", "Range": f"bytes={rng}"})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                if r.status == 206:
                    return body, int(r.headers["Content-Range"].split("/")[1])
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                raise
        except (OSError, ValueError):
            pass
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(url)


class Pieces(io.RawIOBase):
    """A file of which only some pieces were downloaded; the rest reads as zeros and is never decoded."""

    def __init__(self, size, parts):
        self.size, self.parts, self.pos = size, parts, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, to, whence=0):
        self.pos = to + (0, self.pos, self.size)[whence]
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        a = self.pos
        b = self.pos = self.size if n is None or n < 0 else min(a + n, self.size)
        for start, body in self.parts:
            if start <= a and b <= start + len(body):
                return bytes(memoryview(body)[a - start:b - start])
        out = bytearray(b - a)
        for start, body in self.parts:
            lo, hi = max(a, start), min(b, start + len(body))
            if lo < hi:
                out[lo - a:hi - a] = memoryview(body)[lo - start:hi - start]
        return bytes(out)


def plan(job):
    (pair, name), spans = job
    url = f"{BASE}/{pair}/{pair}_{name}.parquet"
    tail, size = get(url, f"-{TAIL}")
    meta = pq.ParquetFile(Pieces(size, [(size - len(tail), tail)])).metadata
    groups, ranges = [], []
    for k in range(meta.num_row_groups):
        g = meta.row_group(k)
        s = g.column(0).statistics
        a, b = (int(x.timestamp() * 1000) for x in (s.min, s.max))
        if any(a <= hi and b >= lo for lo, hi in spans):
            c = [g.column(i) for i in range(g.num_columns)]
            lo = min(min(x.data_page_offset, x.dictionary_page_offset or x.data_page_offset) for x in c)
            groups.append(k)
            hi = lo + sum(x.total_compressed_size for x in c)
            if ranges and ranges[-1][1] == lo:
                ranges[-1] = (ranges[-1][0], hi)
            else:
                ranges.append((lo, hi))
    return pair, name, url, size, tail, groups, ranges


def month(job):
    pair, name = job[0]
    to = OUT / f"{pair}_{name}.npz"
    if to.exists():
        return 0
    pair, name, url, size, tail, groups, ranges = plan(job)
    parts = [(size - len(tail), tail)]
    parts += [(a, get(url, f"{a}-{b - 1}")[0]) for a, b in ranges]
    got = []
    with ONE:                                                         # one part in memory at a time, also with many connections
        f = pq.ParquetFile(Pieces(size, parts))
        for k in groups:
            g = f.read_row_group(k, columns=COLUMNS, use_threads=False)
            t = g["timestamp"].cast("int64").to_numpy()
            keep = np.zeros(len(t), bool)
            for lo, hi in job[1]:
                keep |= (t >= lo) & (t < hi)
            got.append([(t if c == "timestamp" else g[c].to_numpy())[keep] for c in COLUMNS])
    x = {c: np.concatenate(v) for c, v in zip(COLUMNS, zip(*got))} if got else {c: np.empty(0, np.int64) for c in COLUMNS}
    tmp = to.with_suffix(".part")
    with open(tmp, "wb") as f:
        np.savez(f, spans=np.array(job[1]), **x)
    tmp.replace(to)
    print("  ", to.name, len(x["bid"]), "rows", flush=True)
    return sum(b - a for a, b in ranges)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = sorted(wanted().items(), key=lambda j: j[0][::-1])
    t0, total = time.time(), 0
    if sys.argv[1] == "size":
        some = jobs[::7]
        with ThreadPoolExecutor(6) as pool:
            for pair, name, _, size, _, groups, ranges in pool.map(plan, some):
                total += sum(b - a for a, b in ranges)
                print(pair, name, f"{size / 1e6:.0f} MB, need {len(groups)} parts = {sum(b - a for a, b in ranges) / 1e6:.1f} MB")
        print(f"{len(jobs)} month files; sample of {len(some)}: {total / 1e6:.0f} MB -> about {total / len(some) * len(jobs) / 1e6:.0f} MB, {time.time() - t0:.0f} s")
    else:
        with ThreadPoolExecutor(8) as pool:
            for k, n in enumerate(pool.map(month, jobs), 1):
                total += n
                print(f"{time.time() - t0:.0f} s: {k} of {len(jobs)} months, {total / 1e6:.0f} MB", flush=True)
