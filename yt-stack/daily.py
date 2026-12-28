"""Daily part of SPEC.md: SPY, QQQ, GLD and four currency pairs. Usage: python daily.py dev | exam"""
import json, pathlib, sys, urllib.request
import numpy as np, pandas as pd
import engine as E
HERE = pathlib.Path(__file__).parent
DATA = HERE / "data" / "daily"
ETF, FX = ["SPY", "QQQ", "GLD"], ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD"]
SPLIT = pd.Timestamp("2016-01-01")

def load(s):
    p = DATA / f"{s}.parquet"
    if not p.exists():
        DATA.mkdir(parents=True, exist_ok=True)
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{s + ('=X' if s in FX else '')}?period1=0&period2=1798156800&interval=1d&events=div"
        r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60))["chart"]["result"][0]
        q = r["indicators"]["quote"][0]
        d = pd.DataFrame({k: q[k] for k in ("open", "high", "low", "close")}, index=pd.to_datetime(r["timestamp"], unit="s").normalize())
        adj = pd.Series(r["indicators"]["adjclose"][0]["adjclose"], d.index) / d.close
        d = d.mul(adj, axis=0).dropna()
        d = d[~d.index.duplicated(keep="last")]
        d.to_parquet(p)
    b = pd.read_parquet(p)
    if s in FX:  # Yahoo has single wrong days in 2008: a jump above 5% that is undone the next day
        r = b.close.pct_change()
        b = b[~((r.abs() > 0.05) & (r.shift(-1).abs() > 0.05) & (r * r.shift(-1) < 0))]
    # bad ticks: the range must contain open and close
    b["high"], b["low"] = b[["open", "high", "close"]].max(axis=1), b[["open", "low", "close"]].min(axis=1)
    return b

def rules(b):
    c, h, l = b.close, b.high, b.low
    ibs = ((c - l) / (h - l).replace(0, np.nan)).fillna(0.5)
    up, qs = c > E.sma(c, 200), c > h.shift()
    hh, ll = h.rolling(14).max(), l.rolling(14).min()
    z5 = E.zs(c, 5)
    dip = {
        "D1": (up & (E.rsi(c, 2) < 10), c > E.sma(c, 5), None),
        "D2": ((-100 * (hh - c) / (hh - ll) < -90) & up & (ibs < 0.1), qs, None),
        "D3": ((c < h.rolling(10).max() - 2.5 * (h - l).rolling(25).mean()) & (ibs < 0.3), qs, None),
        "D4": (pd.Series(b.index.dayofweek == 0, b.index) & (c < c.shift()), qs, 5),
        "D5": ((c < l.rolling(5).min().shift()) & (ibs < 0.25), qs, None),
        "D6": ((h > h.rolling(10).max().shift()) & (ibs < 0.15), qs, None),
        "D7": (z5 <= -1, z5 >= 0, None),
    }
    dip["D8"] = (sum(x[0].fillna(False).astype(int) for x in dip.values()) >= 2, qs, None)
    out = {k: dict(le=e, lx=x, bars=n) for k, (e, x, n) in dip.items()}
    for k in ("D3", "D4", "D5", "D6", "D7", "D8"):
        out[k + "+F"] = dict(out[k], le=out[k]["le"] & up)
    ma = E.sma(c, 225)
    out["T1"] = dict(le=E.cross(c, ma), lx=c < ma)
    for k, f, s in (("T2", 9, 21), ("T4", 17, 65)):
        out[k] = dict(le=E.cross(E.ema(c, f), E.ema(c, s)), se=E.cross(E.ema(c, s), E.ema(c, f)))
    d = lambda n: (h.rolling(n).max().shift(), l.rolling(n).min().shift())
    out["T3"] = dict(le=c > d(20)[0], se=c < d(20)[1], lx=c < d(10)[1], sx=c > d(10)[0])
    st = E.supertrend(b, 10, 3)
    out["T5"] = dict(le=(st > 0) & (st.shift() < 0), se=(st < 0) & (st.shift() > 0))
    return out

def run(perp=False):
    res = {}
    for s in ETF + FX:
        b = load(s)
        hold = b.close.pct_change().fillna(0)
        for k, g in rules(b).items():
            if k[0] == "D" and s in FX:
                continue
            cost = 0.0007 if perp else 0.0002 if s in ETF else 0.0001
            fund = np.r_[0, np.diff(b.index.values).astype("timedelta64[D]").astype(int)] * 0.0003 if perp else None
            r, x, tr = E.sim(b, g.get("le"), g.get("se"), g.get("lx"), g.get("sx"), cost, bars=g.get("bars"), fund=fund, first=226)
            if perp:  # shorts receive nothing
                r = np.where(x < 0, r + x * fund, r)
            res[f"{k} {s}"] = (pd.Series(r, b.index).iloc[226:], hold.iloc[226:], [(b.index[a], b.index[z], sd, p) for a, z, sd, p, _ in tr])
    return res

def score(v, a, z):
    r, m, tr = v
    r = r[(r.index >= a) & (r.index < z)]
    d = E.stats(r, m, 252 if len(r) and (len(r) / max(1, (r.index[-1] - r.index[0]).days)) < 0.75 else 260)
    t = np.array([p for e, _, _, p in tr if a <= e < z])
    return d | dict(n=len(t), avg=float(t.mean() * 100) if len(t) else 0, win=float((t > 0).mean() * 100) if len(t) else 0,
                    hold=E.stats(m[(m.index >= a) & (m.index < z)], None, 252).get("ret"))

def line(k, d):
    return (f"{k:12} n{d['n']:4d} avg{d['avg']:+6.2f}% win{d['win']:3.0f} | year{d['ret']:+6.1f}% hold{d['hold']:+6.1f}% sharpe{d['sharpe']:+5.2f} "
            f"t{d['t']:+5.2f} dd{d['dd']:6.1f}% | alpha{d['alpha']:+5.1f}% t{d['alpha_t']:+5.2f}")

if __name__ == "__main__":
    res, old = run(), pd.Timestamp("1990-01-01")
    rows = {}
    for k, v in res.items():
        mid = v[0].index[0] + (SPLIT - v[0].index[0]) / 2
        d = score(v, old, SPLIT)
        d["h1"], d["h2"] = score(v, old, mid)["ret"], score(v, mid, SPLIT)["ret"]
        d["pass"] = bool(d["t"] >= 2 and d["h1"] > 0 and d["h2"] > 0 and d["alpha"] > 0)
        rows[k] = d
    order = sorted(rows, key=lambda k: -rows[k]["t"])
    if sys.argv[1] == "dev":
        for k in order:
            print(line(k, rows[k]), "PASS" if rows[k]["pass"] else "")
        print(sum(d["pass"] for d in rows.values()), "of", len(rows), "pass")
        (HERE / "daily_dev.json").write_text(json.dumps({k: rows[k] for k in order}, indent=1))
    else:
        pick = [k for k in order if rows[k]["pass"]][:10]
        perp, end, out = run(True), pd.Timestamp("2027-01-01"), {}
        for k in pick:
            a, p = score(res[k], SPLIT, end), score(perp[k], SPLIT, end)
            out[k] = dict(exam=a, perp=p, passed=bool(a["t"] >= 1.65 and a["alpha"] > 0))
            print(line(k, a), "PASS" if out[k]["passed"] else "fail", f"| perp year{p['ret']:+5.1f}% t{p['t']:+5.2f}")
        for nm, src in (("stack", res), ("stack perp", perp)):
            r = pd.concat([src[k][0] for k in pick], axis=1).fillna(0).mean(axis=1)
            m = pd.concat([src[k][1] for k in pick], axis=1).fillna(0).mean(axis=1)
            d = E.stats(r[r.index >= SPLIT], m, 252)
            out[nm] = d
            print(nm, {x: round(y, 2) for x, y in d.items()})
        (HERE / "daily_exam.json").write_text(json.dumps(out, indent=1))
