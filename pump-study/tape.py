"""Trade by trade: 30 minutes before and 10 minutes after the start of a move, for a random sample of events and quiet minutes of the same coins."""
import io, sys, time, zipfile, datetime as dt
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from fetch import get, CDN, FIRST
from lib import *
from analyze import read


def one(job):
    i, d, items = job
    day = FIRST + dt.timedelta(days=int(d))
    try:
        z = zipfile.ZipFile(io.BytesIO(get(f"{CDN}/trades/daily/{day:%Y%m%d}/{SYM[i]}-trades-{day:%Y-%m-%d}.zip", 3))); f = pd.read_csv(z.open(z.namelist()[0]), usecols=["side", "price", "size", "created_time"])
    except Exception as e: return [], f"{SYM[i]} {day} {str(e)[-60:]}"
    f = f.sort_values("created_time", kind="stable"); m = (f.created_time.to_numpy() - T0) / 60000; usd = (f.price * f["size"]).to_numpy(); buy = (f.side == "buy").to_numpy(); px = f.price.to_numpy(); out = []
    for ev, kind, s in items:                               # s = last minute before the move; its end is s + 1
        z0 = s + 1.0
        for k in range(-30, 10):
            a, b = np.searchsorted(m, [z0 + k, z0 + k + 1]); u, w = usd[a:b], buy[a:b]; tot = u.sum()
            out.append((ev, i, kind, k, b - a, tot, u[w].sum(), u.max() if b > a else 0.0, px[b - 1] if b > a else np.nan))
    return out, None


if __name__ == "__main__":
    t = time.time(); n = int(sys.argv[1]); f = read("main"); rng = np.random.default_rng(11)
    f = f[(f.t % DAY > 40) & (f.t % DAY < 1420)].reset_index(drop=True); pick = []
    for k in (1, -1): pick.append(f[f.kind == k].sample(n, random_state=5))
    p = pick[0]; q = f[f.kind == 2]; q = q[q.sym.isin(p.sym)]; w = p.sym.value_counts(); q = pd.concat([g.sample(min(len(g), int(w[s])), random_state=5) for s, g in q.groupby("sym")])
    e = pd.concat(pick + [q]); e["ev"] = e.index; e["s"] = np.where(e.kind == 2, e.t, e.t - 5); jobs = [(int(i), int(d), [(int(a), int(b), int(c)) for a, b, c in g[["ev", "kind", "s"]].to_numpy()]) for (i, d), g in e.groupby(["sym", e.t // DAY])]
    print(len(e), "minutes to read,", len(jobs), "files", flush=True)
    with ProcessPoolExecutor(8) as ex: R = list(ex.map(one, jobs, chunksize=4))
    o = pd.DataFrame([r for x, _ in R for r in x], columns=["ev", "sym", "kind", "k", "trades", "usd", "buy", "biggest", "px"]); o["t"], o["fresh"] = o.ev.map(e.t), o.ev.map(e.fresh.astype(bool)); o.to_parquet(DATA / "tape.parquet")
    bad = [m for _, m in R if m]; print(o.ev.nunique(), "read, files missing", len(bad), bad[:3], f"{time.time()-t:.0f}s")
