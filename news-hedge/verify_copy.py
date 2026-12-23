"""Is the public copy the same as Dukascopy's own files? Everything that is on disk from both is compared.

python verify_copy.py          ticks hour by hour and 1-minute candles, every downloaded month
python verify_copy.py results  the simulator's rows for one whole month (2024-03) from both sources
"""
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

import numpy as np

import fetch_ticks
import ticks

HOUR = 3_600_000


def compare(path):
    """Counts for one month file; hours and minutes that lie completely inside a downloaded span."""
    pair, name = path.stem.split("_")
    t, bid, ask, spans = ticks.copy_month(pair, name)
    folder = fetch_ticks.OUT / pair / name[:4] / f"{int(name[5:]) - 1:02}"
    n, bad = Counter(), []
    start = lambda f, h=0: int(datetime(int(name[:4]), int(name[5:]), int(f.parent.name), h, tzinfo=timezone.utc).timestamp() * 1000)
    for f in folder.glob("*/*h_ticks.bi5"):
        h = start(f, int(f.name[:2]))
        if not ((spans[:, 0] <= h) & (spans[:, 1] >= h + HOUR)).any():
            continue
        ot, ob, oa = ticks.decode_ticks(f.read_bytes(), h, ticks.POINT[pair])
        i, j = np.searchsorted(t, [h, h + HOUR])
        same = len(ot) == j - i and (ot == t[i:j]).all() and (ob == bid[i:j]).all() and (oa == ask[i:j]).all()
        n["hours"] += 1
        n["hours the same"] += bool(same)
        n["ticks"] += len(ot)
        if not same:
            bad.append(f"{pair} {name}-{f.parent.name} {f.name[:3]} original {len(ot)} copy {j - i}")
    for f in folder.glob("*/*_candles_min_1.bi5"):
        ot, ox = ticks.decode_day(f.read_bytes(), start(f), ticks.POINT[pair])
        for lo, hi in np.unique(spans, axis=0):
            i, j = np.searchsorted(t, [lo, hi])
            ct, cx = ticks.candles(t[i:j], (bid if "BID" in f.name else ask)[i:j])
            k = (ot >= lo) & (ot < hi)
            _, p, q = np.intersect1d(ot[k], ct, return_indices=True)
            moved = (ox[k] != ox[k][:, :1]).any(1)
            n["minutes"] += len(p)
            n["minutes the same"] += int((np.abs(ox[k][p] - cx[q]) < 1e-9).all(1).sum())
            n["minutes that moved, missing in the copy"] += int((moved & ~np.isin(ot[k], ct)).sum())
    return pair, n, bad


def everything():
    files = sorted(ticks.COPY.glob("*.npz"))
    with ProcessPoolExecutor(3) as pool:
        got = list(pool.map(compare, files, chunksize=4))
    for pair in ticks.POINT:
        n, bad = Counter(), []
        for p, c, b in got:
            if p == pair:
                n += c
                bad += b
        print(pair, sum(p == pair for p, _, _ in got), "months", dict(n), "\n  differ:", len(bad), bad[:12])


def results():
    """Needs both whole months in data/hf/*_2024-03.parquet and pyarrow."""
    import tempfile
    from pathlib import Path
    import pyarrow.parquet as pq
    with tempfile.TemporaryDirectory() as tmp:
        for pair in ticks.POINT:
            x = pq.read_table(ticks.COPY / f"{pair}_2024-03.parquet")
            t = x["timestamp"].cast("int64").to_numpy()
            np.savez(Path(tmp) / f"{pair}_2024-03.npz", spans=np.array([[t[0], t[-1]]]), timestamp=t, **{c: x[c].to_numpy() for c in ("bid", "ask", "bid_volume", "ask_volume")})
        ticks.COPY = Path(tmp)
        for pair in ticks.POINT:
            times = [t for t in fetch_ticks.news() if fetch_ticks.utc(t).strftime("%Y-%m") == "2024-03" and ticks.original(pair, t) and ticks.copied(pair, t)]
            a, b = ([ticks.one((pair, t, ""), f)[0] for t in times] for f in (ticks.original, ticks.copied))
            print(pair, len(times), "news times,", sum(map(len, a)), "rows each, equal:", sum(u == v for x, y in zip(a, b) for u, v in zip(x, y)))
        ticks.copy_month.cache_clear()


if __name__ == "__main__":
    results() if sys.argv[1:] == ["results"] else everything()
