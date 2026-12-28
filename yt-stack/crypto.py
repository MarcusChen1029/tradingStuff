"""Crypto part of SPEC.md: 12 strategies x 5 (alone and with four CoinGlass-type filters). Usage: python crypto.py dev | exam"""
import concurrent.futures as cf, json, pathlib, sys
import numpy as np, pandas as pd
import engine as E
HERE = pathlib.Path(__file__).parent
OLD_DIR = HERE.parent / "coinglass-signals"
sys.path.insert(0, str(OLD_DIR))
import backtest as B
OLD, NEW = B.COINS, json.loads((HERE / "universe.json").read_text())
HOURS = dict(S1=1, S2=1, S3=1, S4=4, S5=8, S6=4, S7=4, S8=1, S9=24, S10=24, S11=1, S12=4)
START, MID, Y26, END = (pd.Timestamp(x) for x in ("2022-03-01", "2024-02-01", "2026-01-01", "2026-12-26"))
FILTERS = ["", "+O1", "+O2", "+O3", "+O4"]

def rules(b, name):
    c, h, l, o = b.close, b.high, b.low, b.open
    atr = E.rma(E.tr(b), 14)
    ch = lambda n: (h.rolling(n).max().shift(), l.rolling(n).min().shift())
    if name in ("S1", "S2"):
        hi, lo = ch(72)
        up, dn = c > hi, c < lo
        if name == "S1":
            return dict(le=up, se=dn)
        x, side, ref, ok = c.to_numpy(), 0, 0.0, np.zeros(len(b), bool)
        u, d = up.to_numpy(), dn.to_numpy()
        flip = np.zeros(len(b), int)
        for i in range(len(b)):          # virtual S1 trades; a flip is taken only when the trade it ends lost
            s = 1 if u[i] else -1 if d[i] else 0
            if s and s != side:
                ok[i] = side != 0 and side * (x[i] / ref - 1) < 0
                flip[i], side, ref = s, s, x[i]
        f = pd.Series(flip, b.index)
        return dict(le=(f > 0) & ok, se=(f < 0) & ok, lx=f < 0, sx=f > 0)
    if name == "S3":
        (hi, lo), m = ch(20), E.sma(c, 200)
        return dict(le=(c > hi) & (c > m), se=(c < lo) & (c < m), lx=c < lo, sx=c > hi, stop=2, atr=atr)
    if name == "S4":
        a, s = E.sma(c, 50), E.sma(c, 200)
        return dict(le=E.cross(a, s), lx=a < s, pct=0.08)
    if name == "S5":
        e, g = E.ema(c, 200), c > o
        rv = E.swma(c - o).rolling(10).sum() / E.swma(h - l).rolling(10).sum()
        return dict(le=g & g.shift(fill_value=False) & g.shift(2, fill_value=False) & (c > e) & (e > e.shift()), lx=rv < 0)
    if name == "S6":
        a, s = E.hma(c, 16), E.hma(c, 65)
        day = c.groupby(c.index.normalize()).last()
        lr = E.linreg(day, 100).where(np.arange(len(day)) >= 99)
        lr.index = lr.index + pd.Timedelta(days=1)          # known only when that day has ended
        lr = lr.reindex(c.index + pd.Timedelta(hours=4), method="ffill").to_numpy()
        return dict(le=E.cross(a, s) & (E.rsi(c, 14) > 52) & (c > lr), lx=a < s)
    if name == "S7":
        d = E.supertrend(b, 10, 3)
        return dict(le=(d > 0) & (d.shift() < 0), se=(d < 0) & (d.shift() > 0))
    if name == "S8":
        (hi, lo), e = ch(20), E.ema(c, 50)
        go = (E.adx(b, 14) > 20) & (E.chop(b, 14) < 40)
        return dict(le=(c > hi) & go & (c > e), se=(c < lo) & go & (c < e), trail=3, atr=atr)
    if name == "S9":
        g = b.oi.pct_change(fill_method=None)
        return dict(se=(g > g.rolling(30).quantile(0.95).shift()) & (c > c.shift()), bars=3)
    if name == "S10":
        x = b.lsr
        return dict(le=x < x.rolling(30).min().shift(), se=x > x.rolling(30).max().shift(), bars=3)
    if name == "S11":
        w = ((c < c.shift(5)) & (b.oi < b.oi.shift(5))).astype(int)
        run = w.groupby((w == 0).cumsum()).cumsum()
        n, le, armed = run.to_numpy(), np.zeros(len(b), bool), False
        green = (c > o).to_numpy()
        for i in range(1, len(b)):
            if n[i]:
                armed = False
            elif n[i - 1] >= 5:
                armed = True
            if armed and green[i]:
                le[i], armed = True, False
        return dict(le=pd.Series(le, b.index), bars=24)
    if name == "S12":
        (hi, lo), z = ch(48), B.z(b.oi.pct_change(12, fill_method=None))
        d = (b.buy - b.sell).rolling(12).sum()
        return dict(le=(c > hi) & (z >= 1) & (d > 0), se=(c < lo) & (z >= 1) & (d < 0), stop=2, trail=3, atr=atr, bars=120)

def filters(b):
    d, x, f = (b.buy - b.sell).rolling(12).sum(), B.z(b.lsr), B.z(b.fund)
    new = b.oi.pct_change(12, fill_method=None) > 0
    return {"": None, "+O1": (new, new), "+O2": (x <= 0, x >= 0), "+O3": (d > 0, d < 0), "+O4": (f <= 1, f >= -1)}

def bars(coin, hours):
    B.DATA = OLD_DIR / "data" if coin in OLD else HERE / "data"
    b, _, (tf, fr) = B.load(coin, hours)
    t = b.t.to_numpy()
    b.index = pd.to_datetime(b.t, unit="ms")
    # funding paid in (bar open, bar end]
    cs = np.r_[0, np.cumsum(fr)]
    a, z = np.searchsorted(tf, t, side="right"), np.searchsorted(tf, t + hours * 3_600_000, side="right")
    return b, cs[z] - cs[a]

def one(coin):
    """Daily net returns of every cell for one coin, plus the same-size always-long series of each timeframe."""
    out, trades, hold = {}, {}, {}
    for hours in (1, 4, 8, 24):
        b, fund = bars(coin, hours)
        per_day = 24 // hours
        vol = b.close.pct_change().rolling(30 * per_day).std() * (365 * per_day) ** 0.5
        size = (0.3 / vol).clip(upper=1)
        day = b.index.normalize()
        long = size.shift() * (b.close.pct_change() - fund)
        hold[hours] = long.groupby(day).sum()
        first, fl = int(np.searchsorted(b.index, START)), filters(b)
        for name in (k for k, v in HOURS.items() if v == hours):
            g = rules(b, name)
            no = pd.Series(False, b.index)
            le, se = g.get("le", no), g.get("se", no)
            lx, sx = g.get("lx", no) | se, g.get("sx", no) | le
            rest = {k: g[k] for k in ("stop", "trail", "pct", "bars", "atr") if k in g}
            for f, ok in fl.items():
                r, _, tr = E.sim(b, le & ok[0] if ok else le, se & ok[1] if ok else se, lx, sx, 0.0007, size=size, fund=fund, first=first, **rest)
                out[name + f] = pd.Series(r, b.index).iloc[first:].groupby(day[first:]).sum()
                trades[name + f] = [(b.index[a], sd, p / q) for a, _, sd, p, q in tr]
    return coin, out, trades, hold

def run(coins):
    with cf.ProcessPoolExecutor(6) as ex:
        res = {c: (o, t, h) for c, o, t, h in ex.map(one, coins)}
    cells = {}
    for k in next(iter(res.values()))[0]:
        hours = HOURS[k.split("+")[0]]
        cells[k] = (pd.DataFrame({c: v[0][k] for c, v in res.items()}), pd.DataFrame({c: v[2][hours] for c, v in res.items()}),
                    [(c, *x) for c, v in res.items() for x in v[1][k]])
    return cells

def score(cell, a, z):
    r, m, tr = cell
    r, m = r[(r.index >= a) & (r.index < z)], m[(m.index >= a) & (m.index < z)]
    p = np.array([x[3] for x in tr if a <= x[1] < z])
    d = E.stats(r.mean(axis=1), m.mean(axis=1))
    return d | dict(n=len(p), avg=float(p.mean() * 100) if len(p) else 0, win=float((p > 0).mean() * 100) if len(p) else 0,
                    coins={c[:-4]: round(float(r[c].dropna().mean() * 36500), 1) for c in r if r[c].notna().any()})

def line(k, d):
    if "t" not in d:
        return f"{k:8} no trades"
    return (f"{k:8} n{d['n']:5d} avg{d['avg']:+6.2f}% win{d['win']:3.0f} | year{d['ret']:+6.1f}% sharpe{d['sharpe']:+5.2f} t{d['t']:+5.2f} dd{d['dd']:6.1f}% "
            f"| alpha{d['alpha']:+6.1f}% t{d['alpha_t']:+5.2f} | coins+ {sum(v > 0 for v in d['coins'].values())}/{len(d['coins'])}")

if __name__ == "__main__":
    f = HERE / "crypto_dev.json"
    if sys.argv[1] == "dev":
        cells, rows = run(OLD), {}
        for k, v in cells.items():
            d = score(v, START, Y26)
            d["h1"], d["h2"] = (score(v, x, y).get("ret", 0) for x, y in ((START, MID), (MID, Y26)))
            d["pass"] = bool(d.get("t", 0) >= 2 and d["h1"] > 0 and d["h2"] > 0 and d["alpha"] > 0)
            rows[k] = d
        order = sorted(rows, key=lambda k: -rows[k].get("t", -9))
        for k in order:
            print(line(k, rows[k]), f"| halves {rows[k]['h1']:+.0f} {rows[k]['h2']:+.0f}", "PASS" if rows[k]["pass"] else "")
        f.write_text(json.dumps({k: rows[k] for k in order}, indent=1))
        print(sum(d["pass"] for d in rows.values()), "of", len(rows), "pass")
    else:
        rows, pick, seen = json.loads(f.read_text()), [], set()
        good = [k for k in rows if rows[k]["pass"]]
        for k in good or rows:
            if k.split("+")[0] not in seen and len(pick) < (5 if good else 3):
                pick.append(k); seen.add(k.split("+")[0])
        new, old, out = run(NEW), run(OLD), {}
        every = {k: (new[k][0].join(old[k][0], how="outer"), new[k][1].join(old[k][1], how="outer"), new[k][2] + old[k][2]) for k in pick}
        mean = lambda src: (sum(src[k][0].mean(axis=1).fillna(0) for k in pick).to_frame("allUSDT") / len(pick),
                            sum(src[k][1].mean(axis=1).fillna(0) for k in pick).to_frame("allUSDT") / len(pick), [x for k in pick for x in src[k][2]])
        for k in pick + ["stack"]:
            a = score(new[k] if k != "stack" else mean(new), START, Y26)
            z = score(every[k] if k != "stack" else mean(every), Y26, END)
            ok = bool(a.get("t", 0) >= 1.65 and a["alpha"] > 0 and z.get("ret", 0) > 0)
            out[k] = dict(new_coins=a, y2026=z, passed=ok)
            print("new coins ", line(k, a)); print("2026      ", line(k, z), "PASS" if ok else "fail")
        (HERE / "crypto_exam.json").write_text(json.dumps(out, indent=1))
