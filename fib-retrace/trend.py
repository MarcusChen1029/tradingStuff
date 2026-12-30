"""Trend across many markets, Fibonacci only as entry timing. Rules: SPEC.md, last section.
Run: python trend.py dev | exam | recent | chance"""
import json
import os
import sys
import urllib.request

import numpy as np
import pandas as pd
from numba import njit

from fib import HERE, atr, scan

A = dict(index=["NASDAQ", "SP500", "RUSSELL", "DOW"], metal=["GOLD", "SILVER", "COPPER", "PLAT"], energy=["CRUDE_W", "BRENT_W", "GAS_US"],
         fx=["AUD", "CAD", "CHF", "EUR", "GBP", "JPY", "NZD"], crypto=["BITCOIN", "ETHEREUM"])
B = dict(bond=["US5", "US10", "US20", "BUND", "BOBL", "OAT", "BTP", "GILT", "CAD10"],
         grain=["CORN", "SOYBEAN", "WHEAT", "SOYMEAL", "SOYOIL", "RICE"], soft=["COFFEE", "COTTON2", "SUGAR11", "COCOA", "OJ"],
         meat=["LIVECOW", "LEANHOG", "FEEDCOW"], index=["AEX", "CAC", "DAX", "EUROSTX", "NIKKEI", "HANG"], fx=["MXP", "SEK", "NOK"])
R = dict(index=["QQQ", "SPY", "IWM", "DIA"], metal=["GLD", "SLV", "CPER", "PPLT"], energy=["USO", "BNO", "UNG"],
         fx=["FXA", "FXC", "FXF", "FXE", "FXB", "FXY", "NZDUSD=X"], crypto=["BTC-USD", "ETH-USD"])
SPEEDS = (3.0, 6.0, 12.0)
EDGES = np.array([0.236, 0.382, 0.618, 1.0])        # shallow placebo, the Fibonacci zone, deep placebo
SPLIT, WARM, YEAR = pd.Timestamp("2010-01-01"), 300, 261


def daily(path, col):
    d = pd.read_csv(path)
    s = pd.Series(pd.to_numeric(d[col], errors="coerce").to_numpy(), pd.to_datetime(d.iloc[:, 0])).dropna().sort_index()
    s = s.groupby(s.index.normalize()).last()
    return s[s.index.dayofweek < 5]


def futures(m):
    """Back-adjusted close, real contract price."""
    a = daily(f"{HERE}/data/fut/{m}.csv", "price")
    return a, daily(f"{HERE}/data/raw/{m}.csv", "PRICE").reindex(a.index, method="ffill").bfill().abs()


def yahoo(s):
    p = f"{HERE}/data/yahoo/{s}.csv"
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?period1=0&period2=1798675200&interval=1d&events=div"
        r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60))["chart"]["result"][0]
        a = r["indicators"].get("adjclose", r["indicators"]["quote"])[0]
        t = pd.to_datetime(np.array(r["timestamp"]) + r["meta"]["gmtoffset"], unit="s").normalize()
        pd.DataFrame({"price": a.get("adjclose", a.get("close"))}, t).dropna().to_csv(p)
    return daily(p, "price")


def fund(s):
    """Excess-return price of a fund (minus T-bill); spot currencies and coins as they are."""
    c = yahoo(s)
    if "=" not in s and "-" not in s:
        rf = (yahoo("^IRX") / 100).reindex(c.index, method="ffill").fillna(0)
        c = (1 + c.pct_change().fillna(0) - rf.shift().fillna(0) / 252).cumprod() * c.iloc[0]
    return c, c


@njit(cache=True)
def touched(state, bars, n):
    """True from a zone event to the end of the trend it happened in."""
    hit = np.zeros(n, np.bool_)
    hit[bars] = True
    on = False
    for i in range(n):
        on = state[i] and (on or hit[i])
        hit[i] = on
    return hit


def signals(c):
    """Books of one market, value after each close, between -1 and 1."""
    x, n = c.to_numpy(float), len(c)
    out = {k: np.zeros(n) for k in ("S", "F1", "F2", "F1shallow", "F2shallow", "F1deep", "F2deep")}
    at = atr(x, x, x)
    for k in SPEEDS:
        for w in (1, -1):
            st, ev, _ = scan(w * x, w * x, w * x, at, EDGES, k)
            out["S"] += w * st / len(SPEEDS)
            for z, nm in ((1, ""), (0, "shallow"), (2, "deep")):
                t = touched(st, ev[ev[:, 1] == z, 0].astype(np.int64), n)
                out["F1" + nm] += w * t / len(SPEEDS)
                out["F2" + nm] += w * (0.5 * st + 0.5 * t) / len(SPEEDS)
    out["C"] = np.nan_to_num(np.mean([np.sign(c.diff(k)) for k in (63, 126, 252)], axis=0))
    out["F3"] = (out["F2"] + out["C"]) / 2
    out["T"], out["L"] = (out["S"] + out["C"]) / 2, np.ones(n)
    out["F4"] = np.where(np.sign(out["F1"]) == np.sign(out["C"]), out["F1"], 0.0)
    return pd.DataFrame(out, c.index)


@njit(cache=True)
def hold(sig, sd, warm, band=0.25):
    """Position in contracts for one unit of daily risk; changed only when off by more than the band, or when the signal is zero."""
    p = np.zeros(len(sig))
    cur = 0.0
    for i in range(warm, len(sig)):
        if sd[i] > 0:
            if sig[i] == 0:
                cur = 0.0
            elif abs(sig[i] / sd[i] - cur) * sd[i] > band or cur * sig[i] < 0:
                cur = sig[i] / sd[i]
        p[i] = cur
    return p


def market(c, real, cost, funding=0.0):
    """Daily result of every book in units of the market's own daily risk, after cost. Signal at close t, trade at close t+1."""
    sg, d = signals(c), c.diff()
    sd = d.ewm(span=33, min_periods=33).std()
    out = {}
    days = c.index.to_series().diff().dt.days.fillna(0)
    for k in sg:
        h = pd.Series(hold(sg[k].to_numpy(), sd.fillna(0).to_numpy(), WARM), c.index).shift().fillna(0)       # held after this close
        out[k] = h.shift().fillna(0) * d.fillna(0) - h.diff().abs().fillna(0) * real * cost - h.shift().fillna(0).clip(lower=0) * real * funding * days / 365
    out = pd.DataFrame(out)
    out["HOLD"] = (1 / sd).shift(2) * d
    return out.iloc[WARM:]


def book(sectors, get, cost=0.0003, funding=0.0):
    """Per-market results, and the portfolio: sectors equal, markets equal inside a sector. cost and funding: a number or one per market."""
    of = lambda x, m: x(m) if callable(x) else x
    per = {m: market(*get(m), of(cost, m), of(funding, m)) for ms in sectors.values() for m in ms}
    days = sorted(set().union(*(p.index for p in per.values())))
    secs = []
    for ms in sectors.values():
        live = sum((pd.Series(1.0, per[m].index).reindex(days).where(lambda s: (s.index >= per[m].index[0]) & (s.index <= per[m].index[-1])).ffill().fillna(0)) for m in ms)
        tot = sum(per[m].reindex(days).fillna(0) for m in ms)
        secs.append((tot.div(live.where(live > 0), axis=0), live > 0))
    n = sum(s[1].astype(float) for s in secs)
    return per, sum(s[0].fillna(0) for s in secs).div(n, axis=0)


def stat(x):
    """Sharpe a year, t, years."""
    y = len(x) / YEAR
    s = x.mean() / x.std() * np.sqrt(YEAR)
    return s, s * np.sqrt(y), y


def real_life(x, vol=0.10):
    """Scaled to a yearly volatility with past data only: yearly return and deepest fall, simple sum of daily results on compounded capital."""
    sd = x.ewm(span=126, min_periods=63).std().shift(2) * np.sqrt(YEAR)
    r = (x * (vol / sd)).dropna()
    w = (1 + r).cumprod()
    return w.iloc[-1] ** (YEAR / len(r)) - 1, (w / w.cummax() - 1).min(), r


def half_half(p, longs):
    """H: T of all markets and always long the indices, equal risk, past volatility only."""
    a = pd.DataFrame({"T": p["T"], "L": longs.reindex(p.index)}).dropna()
    a = (a / a.ewm(span=126, min_periods=63).std().shift(2)).dropna()
    return a.assign(H=a.mean(axis=1))


def combo(sec, get, cost=0.0003, funding=0.0):
    q, p = book(sec, get, cost, funding)
    return half_half(p, book({"index": sec["index"]}, get, cost, funding)[1]["L"])


FS, BOOKS = ["F1", "F2", "F3", "F4"], ["S", "C", "F1", "F2", "F3", "F4", "HOLD"]


def show(p, names):
    for k in names:
        s, t, y = stat(p[k])
        h = [stat(q)[0] for q in (p[k].iloc[:len(p) // 2], p[k].iloc[len(p) // 2:])]
        g, dd, _ = real_life(p[k])
        print(f"{k:10s} Sharpe {s:5.2f}  t {t:5.2f}  halves {h[0]:5.2f} {h[1]:5.2f}  at 10% vol: {100 * g:5.1f}% a year, worst fall {100 * dd:5.1f}%")


def versus(p, a, b):
    """a minus b at equal volatility."""
    return stat(p[a] / p[a].std() - p[b] / p[b].std())[1]


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "dev":
        _, p = book(A, futures)
        p = p[p.index < SPLIT]
        print("universe A,", p.index[0].date(), "to", p.index[-1].date())
        show(p, BOOKS)
        best = max(FS, key=lambda k: stat(p[k])[0])
        json.dump(best, open(f"{HERE}/trend_choice.json", "w"))
        print("chosen:", best)
    if what == "chance":
        rng = np.random.default_rng(1)
        cache = {m: futures(m) for ms in A.values() for m in ms}

        def coin(m):
            c, real = cache[m]
            d = c.diff().fillna(0).to_numpy() * rng.choice([-1, 1], len(c))
            return pd.Series(c.iloc[0] + d.cumsum(), c.index), real
        rows = [[stat(p[p.index >= SPLIT][k])[0] for k in BOOKS[:6]] for p in (book(A, coin)[1] for _ in range(int(sys.argv[2])))]
        r = pd.DataFrame(rows, columns=BOOKS[:6])
        r.round(4).to_csv(f"{HERE}/trend_chance.csv", index=False)
        print(r.describe().loc[["count", "mean", "std", "max"]].round(3))
    if what == "combo":
        for cost, fu in ((0.0003, 0.0), (0.001, 0.0), (0.0003, 0.05)):
            f, r = combo(A, futures, cost, fu), combo(R, fund, cost, fu)
            for nm, x in (("before 2010", f[f.index < SPLIT]), ("2010 to 2024-03", f[f.index >= SPLIT]), ("2024-04 on, funds", r[r.index >= "2024-04-01"])):
                print(f"\n{nm}, cost {100 * cost:.2f}%, funding {100 * fu:.0f}%: {x.index[0].date()} to {x.index[-1].date()}, correlation T and L {x['T'].corr(x['L']):.2f}")
                show(x, ["T", "L", "H"])
                if cost == 0.0003 and fu == 0:
                    print("Sharpe by year of H", {y: round(float(stat(v)[0]), 2) for y, v in x["H"].groupby(x.index.year)})
    if what in ("exam", "recent"):
        best = json.load(open(f"{HERE}/trend_choice.json"))
        first = SPLIT if what == "exam" else pd.Timestamp("2024-04-01")
        tabs, per = {}, {}
        for nm, sec, get in ((("A", A, futures), ("B", B, futures)) if what == "exam" else (("R", R, fund),)):
            for cost, fu in ((0.0003, 0.0), (0.001, 0.0), (0.0003, 0.05)):
                q, p = book(sec, get, cost, fu)
                tabs[nm, cost, fu] = p = p[p.index >= first]
                print(f"\nuniverse {nm}, cost {100 * cost:.2f}%, funding {100 * fu:.0f}%, {p.index[0].date()} to {p.index[-1].date()}")
                show(p, BOOKS + (["F1shallow", "F1deep", "F2shallow", "F2deep"] if cost == 0.0003 and fu == 0 else []))
                if cost == 0.0003 and fu == 0:
                    per |= {(nm, m): x[x.index >= first] for m, x in q.items()}
                    print("against S at equal volatility, t:", {k: round(versus(p, k, "S"), 2) for k in ("F1", "F2", "F1shallow", "F2shallow", "F1deep", "F2deep")},
                          "| F3 against C:", round(versus(p, "F3", "C"), 2))
                    print("Sharpe by year of", best, {y: round(float(stat(v[best])[0]), 2) for y, v in p.groupby(p.index.year)})
        rows = [dict(universe=u, market=m, start=x.index[0].date(), end=x.index[-1].date()) | {f"{k}_{a}": round(float(v), 3) for k in BOOKS
                for a, v in zip(("sharpe", "t"), stat(x[k]))} for (u, m), x in per.items()]
        d = pd.DataFrame(rows)
        d.to_csv(f"{HERE}/trend_{what}.csv", index=False)
        print("\n", d[["universe", "market", "start"] + [f"{k}_sharpe" for k in ("S", "C", "F1", best, "HOLD")] + [best + "_t"]].to_string(index=False))
        pd.concat({nm: tabs[nm, 0.0003, 0.0][BOOKS] for nm in {k[0] for k in tabs}}).round(6).to_csv(f"{HERE}/data/trend_{what}_daily.csv")
