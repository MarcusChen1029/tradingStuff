"""Find the events, what came before and what came after.  python build.py   (needs fetch.py's arrays)"""
import pickle, sys, time, warnings
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from lib import *
warnings.filterwarnings("ignore")
UP, DN = np.array([a / 100 for a, _ in TOUCH]), np.array([b / 100 for _, b in TOUCH])


def pass1(i):
    c, v, o, h, l = load(i)
    first = int(np.argmax(~np.isnan(c))) if (~np.isnan(c)).any() else N
    g = c[G - 1::G]; r24 = np.full(len(g), np.nan, "f4"); r24[288:] = g[288:] / g[:-288] - 1
    r1 = np.full(len(g), np.nan, "f4"); r1[12:] = g[12:] / g[:-12] - 1
    d = c.reshape(-1, DAY)[:, -1]; dc = np.full(len(d), np.nan, "f4"); dc[1:] = d[1:] / d[:-1] - 1
    ok, tv = state(c, v, first)
    ev = {(W, X, s): triggers(c, ok, tv, W, X / 100, s) for W in WS for X in XS for s in (1, -1)} if i in ALT else {}
    jump = np.nanmax(np.abs(np.diff(np.log(c)))) if first < N else 0
    return i, first, r24, r1, dc, ev, jump


def ranks(R):
    """1 = biggest gain in each column; NaN coins get 9999"""
    x = np.where(np.isnan(R), -np.inf, R); o = np.argsort(-x, axis=0, kind="stable")
    k = np.empty_like(o, "i2"); np.put_along_axis(k, o, np.arange(1, len(R) + 1, dtype="i2")[:, None], 0)
    k[np.isnan(R)] = 9999
    return k


def pass2(i):
    ev = EV[i]; first = FIRST[i]; rng = np.random.default_rng(1000 + i)
    c, v, o, h, l = load(i); ok, tv = state(c, v, first)
    lr = np.zeros(N); lr[1:] = np.log(c[1:] / c[:-1]); cv, cr = cum(v), cum(lr * lr); EX = extremes(h, l)
    P, C = ev[(5, 3, 1)], ev[(5, 3, -1)]; RU, RD = raw(c, 5, .03); RA = np.sort(np.concatenate([RU, RD]))
    def moved(a, b): return np.searchsorted(RA, b, "right") > np.searchsorted(RA, a, "left")          # any 3% move, up or down, that fired in minutes a..b
    def ago(R, s): k = np.searchsorted(R, s, "right"); return np.where(k > 0, np.minimum((s - R[np.maximum(k - 1, 0)]) / 60, 168.0), 168.0) if len(R) else np.full(len(s), 168.0)
    rk, dr = np.load(DATA / "rank.npy", mmap_mode="r")[i], np.load(DATA / "dayrank.npy", mmap_mode="r")[i]
    r24g = np.load(DATA / "r24.npy", mmap_mode="r")[i]
    def frame(ts, W, X, kind):
        e, ret, touch, tt, both, mfe, mae, mb, tp, full = outcome(c, o, h, l, ts, UP, DN, np.array(HOR))
        g = np.maximum((ts + 1) // G - 1, 0)                                         # last finished board step at t
        f = pd.DataFrame({"sym": i, "t": ts, "W": W, "X": X, "kind": kind, "entry": e, "full": full, "mfe": mfe, "mae": mae, "mae_before_peak": mb, "t_peak": tp,
                          "tv24": tv[ts - max(W, 0)], "move": c[ts] / c[ts - W] - 1 if W else 0.0, "rank0": rk[g], "r24_0": r24g[g],
                          "best_rank": [rk[a + 1:a + 289].min() if a + 289 <= len(rk) else 9999 for a in g],
                          "end_rank": [rk[a + 288] if a + 288 < len(rk) else 9999 for a in g], "day_rank": dr[ts // DAY]})
        for q, H in enumerate(HOR): f[f"ret{H}"] = ret[:, q]
        for q, (a, b) in enumerate(TOUCH): f[f"touch{a}_{b}"], f[f"tt{a}_{b}"], f[f"both{a}_{b}"] = touch[:, q], tt[:, q], both[:, q]
        return f
    def states(f, s):
        b = pd.DataFrame(before(c, EX, cv, cr, s, P, C), columns=BEFORE, index=f.index)
        g = np.maximum((s + 1) // G - 1, 0)
        b["h_up3"], b["h_dn3"] = ago(RU, s), ago(RD, s)
        b["btc1h"], b["btc24h"], b["breadth1h"] = MK["btc1h"][s], MK["btc24h"][s], MK["breadth"][g]
        b["others1h"] = MK["cumP"][s + 1] - MK["cumP"][s - 59] - (np.searchsorted(P, s, "right") - np.searchsorted(P, s - 60, "right"))
        b["age_d"] = ((s * 60000 + T0 - LIST[i]) / 86400000) if LIST[i] else np.nan
        b["hour"], b["dow"], b["price"] = s // 60 % 24, s // DAY % 7, c[s]
        ft, fr, iv = FUND.get(SYM[i], (np.array([]), np.array([]), np.array([])))
        k = np.searchsorted(ft, s, "right") - 1
        b["fund8h"] = np.where(k >= 0, fr[k] * 480 / iv[k], np.nan) if len(ft) else np.nan
        return pd.concat([f, b], axis=1)
    grid = [frame(ts, W, X, s) for (W, X, s), ts in ev.items() if len(ts)]
    main = []
    for s, ts in ((1, P), (-1, C)):
        if not len(ts): continue
        f = states(frame(ts, 5, 3, s), ts - 5); f["fresh"] = ~moved(ts - 240, ts - 1); f["btc_w"] = MK["btc"][ts] / MK["btc"][ts - 5] - 1
        w = np.array([(cv[t + 1] - cv[t - 4]) for t in ts]); f["rv_trig"] = w / 5 / ((cv[ts - 59] - cv[ts - 1439]) / 1380)
        f["last_min"] = (c[ts] / c[ts - 1] - 1) / f["move"]; f["others15"] = MK["cumP"][ts + 1] - MK["cumP"][ts - 14] - (np.searchsorted(P, ts, "right") - np.searchsorted(P, ts - 15, "right")); f["up_mins"] = sum((c[ts - q] > c[ts - q - 1]).astype(int) for q in range(5))
        f["done"] = (f.entry / c[ts - 5] - 1) / (f.entry * (1 + f.mfe) / c[ts - 5] - 1); main.append(f)
    # quiet minutes of the same coin, same calendar month, nothing within 4 h either way
    allv = np.sort(np.concatenate([P, C])); busy = np.zeros(N + 1, "i4")
    for t in allv: busy[max(0, t - 5 - 240)] += 1; busy[min(N, t + 241)] -= 1
    free = np.flatnonzero((np.cumsum(busy)[:N] == 0) & ok & (tv >= 1e6) & (np.arange(N) >= 1500) & (np.arange(N) < N - 2)); fm = MONTH[free // DAY]
    if len(P) + len(C):
        mon = np.unique(MONTH[allv // DAY]); pick = []
        for m in mon:
            pool = free[fm == m]; k = 5 * int((MONTH[allv // DAY] == m).sum())
            if len(pool): pick.append(np.sort(rng.choice(pool, min(k, len(pool)), replace=False)))
        if pick:
            s = np.concatenate(pick); f = states(frame(s, 0, 0, 0), s); f["fresh"] = ~moved(s - 235, s); main.append(f)
        # any minute at all, same coin and month, nothing asked about what follows: the fair yardstick for "what usually happens"
        anyt = np.flatnonzero(ok & (tv >= 1e6) & ~np.isnan(c) & (np.arange(N) >= 1500) & (np.arange(N) < N - 2)); am = MONTH[anyt // DAY]
        pick = [rng.choice(anyt[am == m], min(3 * int((MONTH[allv // DAY] == m).sum()), int((am == m).sum())), replace=False) for m in mon if (am == m).any()]
        if pick:
            s = np.sort(np.concatenate(pick)); f = states(frame(s, 0, 0, 2), s); f["fresh"] = ~moved(s - 235, s); main.append(f)
    # every 30th minute (random phase): the sample for "will one start within the hour?"
    s = np.arange(rng.integers(1500, 1530), N - 1442, 30); s = s[ok[s] & (tv[s] >= 1e6) & ~np.isnan(c[s])]
    if len(s):
        f = pd.DataFrame({"sym": i, "t": s, "tv24": tv[s]}); f = states(f, s)
        def nxt(ts, w=60): return (np.searchsorted(ts, s + 5 + w, "right") - np.searchsorted(ts, s + 5, "right")) > 0      # s + 5: the 5-minute move itself begins after s
        f["pump60"], f["crash60"] = nxt(RU), nxt(RD); f["fresh"] = ~moved(s - 235, s)             # every 3% move counts, not only the first of an event
        e = o[s + 1]; f["f60"], f["f1440"] = c[s + 60] / e - 1, c[s + 1440] / e - 1
        f = f.astype({k: "f4" for k in f.columns if f[k].dtype == "f8"})
    else: f = None
    return pd.concat(grid, ignore_index=True) if grid else None, pd.concat(main, ignore_index=True) if main else None, f


def market():
    """pass 1: triggers of every coin, ranks, market-wide numbers -> pass1.pkl"""
    t0 = time.time()
    with ProcessPoolExecutor(5) as ex: R = list(ex.map(pass1, range(len(SYM)), chunksize=4))
    print(f"pass 1 {time.time()-t0:.0f}s", flush=True)
    first = [r[1] for r in R]; r24, r1, dc = (np.stack([r[k] for r in R]) for k in (2, 3, 4)); ev = {r[0]: r[5] for r in R}
    print("biggest 1-minute jumps", sorted(((round(float(r[6]), 2), NAME[r[0]]) for r in R if r[0] in ALT), reverse=True)[:12]); del R
    nb = np.ones(len(SYM), bool); nb[BOARD] = False; r24[nb] = np.nan; dc[nb] = np.nan
    a = r1[ALT]; n = (~np.isnan(a)).sum(0); breadth = np.where(n > 20, (a > 0).sum(0) / np.maximum(n, 1), np.nan); del a, r1
    np.save(DATA / "r24.npy", r24); np.save(DATA / "dayrank.npy", ranks(dc)); np.save(DATA / "daychg.npy", dc)
    np.save(DATA / "rank.npy", np.concatenate([ranks(r24[:, k:k + 20000]) for k in range(0, r24.shape[1], 20000)], axis=1)); del r24
    b = pd.Series(row("c", NAME.index("BTC"))).replace(0, np.nan).ffill().bfill().to_numpy()
    lag = lambda w: np.concatenate([np.full(w, np.nan), b[w:] / b[:-w] - 1])
    cnt = np.zeros(N + 1)
    for e in ev.values():
        for t in e.get((5, 3, 1), []): cnt[t + 1] += 1
    mk = {"btc": b, "btc1h": lag(60), "btc24h": lag(1440), "breadth": breadth, "cumP": np.cumsum(cnt)}
    F = pd.read_parquet(DATA / "funding.parquet").dropna(); F["m"] = (F.funding_time - T0) // 60000; F = F.drop_duplicates(["instrument_name", "m"]).sort_values("m"); fund = {}
    for s, x in F[F.instrument_name.isin(SYM)].groupby("instrument_name"):
        d = np.diff(x.m.to_numpy(), prepend=np.nan); d[0] = d[1] if len(d) > 1 else 480; fund[s] = (x.m.to_numpy(), x.funding_rate.to_numpy("f8"), np.clip(d, 60, 480))
    lst = [min(M["listTime"].get(s) or 9e15, T0 + first[i] * 60000 if first[i] > 0 or M["listTime"].get(s) else 9e15) for i, s in enumerate(SYM)]; lst = [None if x == 9e15 else x for x in lst]      # a coin listed twice counts from the first time
    month = pd.to_datetime(T0 + 8 * 3600000 + np.arange(N // DAY) * 86400000, unit="ms").strftime("%Y%m").astype(int).to_numpy()
    pickle.dump({"EV": ev, "FIRST": first, "MK": mk, "FUND": fund, "LIST": lst, "MONTH": month}, open(DATA / "pass1.pkl", "wb")); print(f"market done {time.time()-t0:.0f}s", flush=True)


def px(i):
    """last traded price of each minute, a gap of up to an hour is filled with the price before it"""
    return pd.Series(row("c", i)).replace(0, np.nan).ffill(limit=60).to_numpy()


def ctx1(job):
    i, um, ue = job; c = px(i); r = (c[um] / c[um - DAY] - 1).astype("f4") if i in BOARD else None
    if i not in ALT: return r, None
    c0, v, o, h, l = load(i); ok, tv = state(c0, v, FIRST[i]); e = np.where(ok[ue - 5] & (tv[ue - 5] >= 1e6), o[ue + 1], np.nan); q = []
    for H in (15, 60, 1440): x = np.where(ue + H < N, c[np.minimum(ue + H, N - 1)], np.nan) / e - 1; x[np.abs(x) < 2e-5] = 0; q.append(up(x).astype("f4"))
    return r, np.stack(q)


def context():
    """the place on the board at the very minute (not at the last 5-minute step), and what the other coins did after the same minute"""
    t0 = time.time(); m, g = pd.read_parquet(DATA / "main.parquet"), pd.read_parquet(DATA / "grid.parquet"); um = np.unique(np.concatenate([m.t, g.t])); ev = m.kind.abs().to_numpy() == 1; ue = np.unique(m.t[ev])
    ue = ue[ue < N - 1]; R = np.full((len(SYM), len(um)), np.nan, "f4"); S, K = np.zeros((3, len(ue))), np.zeros((3, len(ue)))
    with ProcessPoolExecutor(4, initializer=init) as ex:
        for i, (r, q) in enumerate(ex.map(ctx1, ((i, um, ue) for i in range(len(SYM))), chunksize=4)):
            if r is not None: R[i] = r
            if q is not None: S += np.nan_to_num(q); K += ~np.isnan(q)
    print(f"context read {time.time()-t0:.0f}s", flush=True)
    for f, n in ((m, "main"), (g, "grid")):
        k, s = np.searchsorted(um, f.t), f.sym.to_numpy(); own = R[s, k]; rank = np.empty(len(f), "i2")
        for a in range(0, len(f), 20000): z = slice(a, a + 20000); rank[z] = (R[:, k[z]] > own[z]).sum(0) + 1
        rank[np.isnan(own)] = 9999; print(n, "rank changed by the exact minute", round(float((rank != f.rank0).mean()), 3), "in/out of the top 10", int(((rank <= 10) != (f.rank0 <= 10)).sum()), "of", len(f)); f["rank0"], f["r24_0"] = rank, own
        if n == "main":
            k = np.minimum(np.searchsorted(ue, f.t), len(ue) - 1); hit = ev & (ue[k] == f.t)
            for j, H in enumerate((15, 60, 1440)): u = up(f[f"ret{H}"]); f[f"mk{H}"] = np.where(hit, (S[j, k] - np.nan_to_num(u)) / np.maximum(K[j, k] - ~np.isnan(u), 1), np.nan)
        f.to_parquet(DATA / f"{n}.parquet")
    print(f"context done {time.time()-t0:.0f}s", flush=True)


def init(): globals().update(pickle.load(open(DATA / "pass1.pkl", "rb"))); globals()["LIST"] = [min(a, T0 + b * 60000) if a else a for a, b in zip(LIST, FIRST)]


def coins():
    """pass 2: what came before and after, coin by coin"""
    t0 = time.time(); Q = []
    with ProcessPoolExecutor(5, initializer=init) as ex:
        for k, q in enumerate(ex.map(pass2, ALT, chunksize=2)):
            Q.append(q)
            if k % 60 == 0: print(f"coin {k}/{len(ALT)} {time.time()-t0:.0f}s", flush=True)
    for k, n in enumerate(("grid", "main", "sample")):
        f = pd.concat([q[k] for q in Q if q[k] is not None], ignore_index=True); f.to_parquet(DATA / f"{n}.parquet"); print(n, f.shape, f"{time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    for step in sys.argv[1:] or ["market", "coins", "context"]: {"market": market, "coins": coins, "context": context}[step]()
    print("BUILD DONE", flush=True)
