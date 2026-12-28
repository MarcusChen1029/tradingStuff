"""Trend pullbacks (SPEC_PULLBACK.md). Usage: python pullback.py dev | exam"""
import concurrent.futures as cf, json, pathlib, sys
import numpy as np, pandas as pd
import crypto as C, daily as D, engine as E
HERE = pathlib.Path(__file__).parent
P, X = ["P1", "P2", "P3", "P4", "P5", "P6", "P0"], ["X1", "X2", "X3"]
CELLS = [f"{p}{x}" for p in P for x in X]
SECOND = dict(SPY=["DIA", "IWM", "MDY", "EFA", "EEM", "XLK", "XLF", "XLE"], GLD=["SLV", "GDX"], EURUSD=["USDCAD", "USDCHF", "NZDUSD", "EURJPY"])
SECOND["QQQ"] = SECOND["SPY"]
SECOND |= {k: SECOND["EURUSD"] for k in ("GBPUSD", "USDJPY", "AUDUSD")}
D.FX = D.FX + SECOND["EURUSD"]

def mirror(b): return pd.DataFrame(dict(open=-b.open, high=-b.low, low=-b.high, close=-b.close), b.index)

def swing(b, n=40):
    """Depth of the pullback from the highest high of n bars, as a share of the rise that led to it."""
    h, l = b.high.to_numpy(), b.low.to_numpy()
    out = np.full(len(b), np.nan)
    H = np.lib.stride_tricks.sliding_window_view(h, n)
    top = H.argmax(axis=1)
    for j, k in enumerate(top):
        i = j + n - 1
        if 0 < k < n - 1:
            hi, lo = h[j + k], l[j:j + k].min()
            if hi > lo:
                out[i] = (hi - l[j + k + 1:i + 1].min()) / (hi - lo)
    return pd.Series(out, b.index)

def longs(b):
    o, h, l, c = b.open, b.high, b.low, b.close
    e20, e50, e200 = (E.ema(c, n) for n in (20, 50, 200))
    up, green, r = (c > e200) & (e50 > e200), c > o, E.rsi(c, 14)
    dep = swing(b)
    hi55 = h.rolling(55).max().shift()
    level = hi55.where((c > hi55) & (c.shift() <= hi55.shift())).ffill(limit=20).shift()     # price of the latest breakout
    red = c < c.shift()
    s = dict(P1=(l <= e20) & (c > e20) & green, P2=(l <= e50) & (c > e50) & green, P3=(r > 40) & (r.shift() <= 40),
             P4=(dep >= 0.5) & (dep <= 0.786) & (c > h.shift()), P5=(l <= level) & (c > level) & green,
             P6=red.shift(fill_value=False) & red.shift(2, fill_value=False) & red.shift(3, fill_value=False) & (c > h.shift()), P0=c > 0)
    s["P0"] = up
    done = c > h.rolling(10).max().shift()
    return {k: (v & up).fillna(False) for k, v in s.items()}, done

def sim(b, le, se, lx, sx, cost, atr, target=None, trail=None, size=None, fund=None, first=0):
    """engine.sim plus a profit target. A bar that touches stop and target counts as the stop."""
    o, h, l, c = (b[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    f = lambda s: np.zeros(len(b), bool) if s is None else np.asarray(s, bool)
    le, se, lx, sx, a = f(le), f(se), f(lx), f(sx), atr.to_numpy(float)
    w = np.ones(len(b)) if size is None else np.nan_to_num(size.to_numpy(float))
    fd = np.zeros(len(b)) if fund is None else fund
    n, ret, out = len(b), np.zeros(len(b)), []
    side, q, st, tg, best, since, acc = 0, 0.0, 0.0, None, 0.0, 0, 0.0
    for i in range(max(first, 1), n):
        s, r = i - 1, 0.0
        if side and ((lx[s] or se[s]) if side > 0 else (sx[s] or le[s])):
            x = side * q * (o[i] / c[s] - 1) - q * cost
            r += x; out.append((since, i, side, acc + x, q)); side = 0
        new = False
        if not side and le[s] != se[s] and w[s] > 0 and a[s] > 0:
            side, q, since, best = (1 if le[s] else -1), w[s], i, o[i]
            st, tg, new = o[i] - side * 2 * a[s], o[i] + side * target * a[s] if target else None, True
            r -= q * cost; acc = -q * cost
        if side:
            ref, px = o[i] if new else c[s], None
            if (l[i] <= st) if side > 0 else (h[i] >= st):
                px = min(st, o[i]) if side > 0 else max(st, o[i])
            elif tg is not None and ((h[i] >= tg) if side > 0 else (l[i] <= tg)):
                px = max(tg, o[i]) if side > 0 else min(tg, o[i])
            x = side * q * ((c[i] if px is None else px) / ref - 1) - (q * cost if px is not None else side * q * fd[i])
            r += x; acc += x
            if px is not None:
                out.append((since, i, side, acc, q)); side = 0
            elif trail:
                best = max(best, h[i]) if side > 0 else min(best, l[i])
                if a[i] > 0:
                    t = best - side * trail * a[i]
                    st = max(st, t) if side > 0 else min(st, t)
        ret[i] = r
    if side:
        out.append((since, n - 1, side, acc, q))
    return ret, out

def cells(b, both, cost, names=CELLS, **kw):
    """name -> (bar returns, trades)"""
    L, done = longs(b)
    S, sdone = longs(mirror(b)) if both else ({k: None for k in P}, None)
    atr, res = E.rma(E.tr(b), 14), {}
    for k in names:
        p, x = k[:2], k[2:]
        ex = dict(target=4) if x == "X1" else dict(trail=3) if x == "X2" else dict(lx=done, sx=sdone)
        res[k] = sim(b, L[p], S[p], ex.pop("lx", None), ex.pop("sx", None), cost, atr, **ex, **kw)
    return res

def daily(s, names=CELLS, perp=False):
    b, etf = D.load(s), s not in D.FX
    fund = np.r_[0, np.diff(b.index.values).astype("timedelta64[D]").astype(int)] * 0.0003 if perp else None
    hold = b.close.pct_change().fillna(0).iloc[226:]
    return {k: (pd.Series(r, b.index).iloc[226:], hold, [(b.index[a], b.index[z], sd, p) for a, z, sd, p, _ in t])
            for k, (r, t) in cells(b, not etf, 0.0007 if perp else 0.0002 if etf else 0.0001, names, fund=fund, first=226).items()}

def coin(c):
    out = {}
    for hours in (1, 4, 24):
        b, fund = C.bars(c, hours)
        n = 24 // hours
        size = (0.3 / (b.close.pct_change().rolling(30 * n).std() * (365 * n) ** 0.5)).clip(upper=1)
        day, first = b.index.normalize(), int(np.searchsorted(b.index, C.START))
        hold = (size.shift() * (b.close.pct_change() - fund)).groupby(day).sum()
        for k, (r, t) in cells(b, True, 0.0007, size=size, fund=fund, first=first).items():
            out[k, hours] = (pd.Series(r, b.index).iloc[first:].groupby(day[first:]).sum(), hold, [(b.index[a], sd, p / q) for a, _, sd, p, q in t])
    return c, out

def crypto(coins):
    with cf.ProcessPoolExecutor(6) as ex:
        res = dict(ex.map(coin, coins))
    return {f"{k} coin{h}h": (pd.DataFrame({c: v[k, h][0] for c, v in res.items()}), pd.DataFrame({c: v[k, h][1] for c, v in res.items()}),
                              [(c, *x) for c, v in res.items() for x in v[k, h][2]]) for k, h in next(iter(res.values()))}

def show(k, d): return D.line(f"{k:14}", d | dict(hold=d.get("hold", 0)))
def ok1(d): return bool(d.get("t", 0) >= 1.65 and d["alpha"] > 0)

if __name__ == "__main__":
    f, old = HERE / "pullback_dev.json", pd.Timestamp("1990-01-01")
    if sys.argv[1] == "dev":
        rows = {}
        for s in D.ETF + D.FX[:4]:
            for k, v in daily(s).items():
                mid = v[0].index[0] + (D.SPLIT - v[0].index[0]) / 2
                d = D.score(v, old, D.SPLIT); d["h1"], d["h2"] = D.score(v, old, mid).get("ret", 0), D.score(v, mid, D.SPLIT).get("ret", 0)
                rows[f"{k} {s}"] = d
        for k, v in crypto(C.OLD).items():
            d = C.score(v, C.START, C.Y26); d["h1"], d["h2"] = C.score(v, C.START, C.MID).get("ret", 0), C.score(v, C.MID, C.Y26).get("ret", 0)
            rows[k] = d
        for d in rows.values():
            d["pass"] = bool(d.get("t", 0) >= 2 and d["h1"] > 0 and d["h2"] > 0 and d["alpha"] > 0)
        f.write_text(json.dumps(rows, indent=1))
        for m in dict.fromkeys(k.split()[1] for k in rows):
            r = sorted((k for k in rows if k.split()[1] == m and "t" in rows[k]), key=lambda k: -rows[k]["t"])
            print("\n" + m, "| pass", sum(rows[k]["pass"] for k in r if k[:2] != "P0"), "of 18")
            for k in [k for k in r if k[:2] != "P0"][:4] + [k for k in r if k[:2] == "P0"]:
                print(show(k, rows[k]), f"halves {rows[k]['h1']:+.1f} {rows[k]['h2']:+.1f}", "PASS" if rows[k]["pass"] else "")
    else:
        rows, pick = json.loads(f.read_text()), []
        for m in dict.fromkeys(k.split()[1] for k in rows):
            pick += sorted((k for k in rows if k.split()[1] == m and rows[k]["pass"] and k[:2] != "P0"), key=lambda k: -rows[k]["t"])[:2]
        end, out = pd.Timestamp("2027-01-01"), {}
        new = old6 = None
        for k in pick:
            c, m = k.split()
            if m.startswith("coin"):
                if new is None:
                    new, old6 = crypto(C.NEW), crypto(C.OLD)
                a = C.score(new[k], C.START, C.Y26)
                every = tuple(new[k][i].join(old6[k][i], how="outer") for i in (0, 1)) + (new[k][2] + old6[k][2],)
                z, ctrl, pp = C.score(every, C.Y26, C.END), C.score(new["P0" + k[2:]], C.START, C.Y26), None
                good = ok1(a) and z.get("ret", 0) > 0
            else:
                a, ctrl = D.score(daily(m, [c])[c], D.SPLIT, end), D.score(daily(m, ["P0" + c[2:]])["P0" + c[2:]], D.SPLIT, end)
                pp = D.score(daily(m, [c], True)[c], D.SPLIT, end)
                v = [daily(s, [c])[c] for s in SECOND[m]]
                z = D.score((pd.concat([x[0] for x in v], axis=1, sort=True).fillna(0).mean(axis=1), pd.concat([x[1] for x in v], axis=1, sort=True).fillna(0).mean(axis=1), [t for x in v for t in x[2]]), D.SPLIT, end)
                good = ok1(a) and z["ret"] > 0 and (m in D.FX or z["t"] >= 1.65)
            out[k] = dict(exam1=a, exam2=z, control=ctrl, perp=pp, passed=bool(good))
            print(); print("exam 1 ", show(k, a)); print("exam 2 ", show(k, z), "PASS" if good else "fail"); print("no wait", show("P0" + k[2:], ctrl))
            if pp: print(f"perp    year{pp['ret']:+5.1f}% t{pp['t']:+5.2f}")
        (HERE / "pullback_exam.json").write_text(json.dumps(out, indent=1))
