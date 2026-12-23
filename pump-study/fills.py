"""Real prices for getting in and out: reads OKX's trade-by-trade files around each event.
python fills.py -1     falls (buy, then sell)      python fills.py 1     rises (sell short, then buy back)

A market order is sent LAG seconds after the minute has closed. It pays the average price of the trades that takers on
the same side made from then on, until the order size is reached. Out: fills_dn.parquet / fills_up.parquet"""
import io, struct, sys, time, urllib.request, zlib, datetime as dt
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd, pyarrow.csv as pc
from fetch import CDN, FIRST
from lib import *
from analyze import read
LAG, SIZES, HOLD = 2.0, (1000, 10000), (5, 15, 30, 60)
SMALL = 400                                          # so many starts of 3-5% per period are drawn at random; every larger one is read


def fill(ms, px, usd, start, size):
    """average price of the trades from `start` on until `size` USDT is reached, and how many seconds that took"""
    a = np.searchsorted(ms, start); need = size; paid = qty = 0.0
    while a < len(ms):
        take = min(usd[a], need); paid += take; qty += take / px[a]; need -= take
        if need <= 1e-9: return paid / qty, (ms[a] - start) / 1000
        a += 1
    return np.nan, np.nan


def head(url, until, tries=6):
    """the first part of a zipped trade file, up to a trade after `until` (ms): the files are in time order, so the rest of the day is not needed"""
    for a in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
                b = r.read(65536); n, x = struct.unpack("<HH", b[26:30]); z = zlib.decompressobj(-15); out = [z.decompress(b[30 + n + x:])]; c = None
                while not z.eof:
                    b = r.read(262144)
                    if not b: raise RuntimeError("cut off")
                    out.append(z.decompress(b)); full = out[-1].rfind(b"\n"); start = out[-1].rfind(b"\n", 0, full)
                    if full > 0 and start > 0:
                        c = c if c is not None else b"".join(out)[:2000].split(b"\n")[0].decode().strip().split(",").index("created_time")
                        if int(out[-1][start + 1:full].split(b",")[c]) > until: break
            t = b"".join(out); return t[:t.rfind(b"\n") + 1]
        except Exception as e:
            if a == tries - 1: raise RuntimeError(f"{url}: {e}")
            time.sleep(1 + a)


def one(job):
    i, d, items = job; day = FIRST + dt.timedelta(days=int(d))
    try:
        last = max(m for _, _, m, _ in items); f = pc.read_csv(io.BytesIO(head(f"{CDN}/trades/daily/{day:%Y%m%d}/{SYM[i]}-trades-{day:%Y-%m-%d}.zip", T0 + (last + 10) * 60000))).select(["side", "price", "size", "created_time"]).to_pandas()
    except Exception as e: return [], f"{SYM[i]} {day} {str(e)[-60:]}"
    f = f.sort_values("created_time", kind="stable"); ms, px = f.created_time.to_numpy("f8"), f.price.to_numpy("f8"); usd = px * f["size"].to_numpy("f8"); buy = (f.side == "buy").to_numpy()
    k = int((ms[-1] - T0) // 60000); w = ms < T0 + k * 60000; mult = float(np.nansum(mm("v")[i, d * DAY:k]) / usd[w].sum()); usd = usd * mult       # sizes are in contracts; the candle's turnover is in USDT (whole minutes only)
    S = {1: (ms[buy], px[buy], usd[buy]), -1: (ms[~buy], px[~buy], usd[~buy])}; out = []
    for ev, H, minute, side in items:                # side 1: my order buys, -1: it sells
        at = T0 + minute * 60000 + LAG * 1000; k = np.searchsorted(ms, at)
        out.append((ev, H, side, mult, px[k - 1] if k else np.nan, *(x for s in SIZES for x in fill(*S[side], at, s))))
    return out, None


def events(kind):
    f = read("main", ["t", "sym", "kind", "move", "full", "entry"], flash=True); f = f[(f.kind == kind) & f.full & (f.entry > 0)]; b = f.move.abs() >= .05
    s = [z.sample(min(SMALL, len(z)), random_state=5) for z in (f[~b & (f.t < SPLIT)], f[~b & (f.t >= SPLIT)])]
    return pd.concat([f[b], *s]).sort_index()


if __name__ == "__main__":
    t0 = time.time(); kind = int(sys.argv[1]); e = events(kind); rows = []
    for ev, t, i in zip(e.index, e.t, e.sym):
        for H in (0, *HOLD): m = t + 1 + H; rows.append((i, m // DAY, ev, H, m, -kind if H == 0 else kind))
    q = pd.DataFrame(rows, columns=["sym", "d", "ev", "H", "m", "side"]); q = q[q.d < N // DAY]
    jobs = [(int(i), int(d), [tuple(map(int, r)) for r in g[["ev", "H", "m", "side"]].to_numpy()]) for (i, d), g in q.groupby(["sym", "d"])]
    print(len(e), "events,", len(jobs), "files", flush=True); R = []
    with ProcessPoolExecutor(8) as ex:
        for k, r in enumerate(ex.map(one, jobs, chunksize=4)):
            R.append(r)
            if k % 500 == 0: print(f"{k}/{len(jobs)} {time.time()-t0:.0f}s", flush=True)
    o = pd.DataFrame([r for x, _ in R for r in x], columns=["ev", "H", "side", "mult", "last", *(f"{a}{s}" for s in SIZES for a in ("px", "sec"))])
    o.to_parquet(DATA / f"fills_{'dn' if kind < 0 else 'up'}.parquet"); bad = [m for _, m in R if m]
    print("FILLS DONE", o.ev.nunique(), "events, files missing", len(bad), bad[:3], f"{time.time()-t0:.0f}s")
