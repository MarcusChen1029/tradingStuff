"""How good is the combination compared with the same rules at random times? Every rule keeps its market, holding time and cost, only the time moves;
the same filter (t >= 1 up to 2023) and the same weights follow. Run: python flow-edges/chance.py"""
import numpy as np
import pandas as pd

import edges
from edges import ABROAD, COST, DAILY, combine, scalp, trend, tstat
from combo import late
from why import MK, alpha

rng = np.random.default_rng(1)


def shifted_day(m):
    """B1 and B2 moved by k trading days: {k: series}."""
    if m in ABROAD:
        c = trend.daily(f"{trend.HERE}/data/fut2/{m}.csv", "price")
        p = trend.daily(f"{trend.HERE}/data/raw2/{m}.csv", "PRICE").reindex(c.index, method="ffill").bfill().abs()
        r = (c.diff() / p.shift() * 100).fillna(0)
    else:
        c = pd.read_parquet(DAILY / f"{m}.parquet").close
        r = c.pct_change().fillna(0) * 100
    c, r = c["2005-12-28":], r["2005-12-28":]
    b1 = {k: edges.turn(c, r.shift(-k).fillna(0))[0]["2006":] for k in range(21)}         # days k later than the turn of the month
    b2 = {}
    if m not in ABROAD:
        gap = pd.Series(c.index[1:], c.index[:-1])
        pre = [a for a, b in gap.items() if np.busday_count(a.date(), b.date()) > 1]
        b2 = {k: r.shift(-k).reindex(pre).dropna()["2006":] - .04 for k in range(-10, 11)}
    return b1, b2


def windows(m, hours, days):
    o = pd.Series((d := scalp.load(m, scalp.P[m][3])).o.values, pd.to_datetime(d.t.values, unit="s"))
    if m not in scalp.CRYPTO:
        o.index = o.index.tz_localize("UTC").tz_convert("America/New_York").tz_localize(None)
        o = o[~o.index.duplicated()]
    dd = pd.date_range(o.index[0].normalize(), o.index[-1].normalize())
    dd, out = dd[dd.weekday < days], {}
    for h in range(24):
        a = o.reindex(dd + pd.Timedelta(hours=h)).values
        x = np.full(len(dd), np.nan)
        for plus in (0, 1, 2, 3):                                                          # over the weekend: the first day with a price, as in A7
            b = o.reindex(dd + pd.Timedelta(hours=h + hours + 24 * plus)).values
            x = np.where(np.isnan(x), (b / a - 1) * 100 - COST[m], x)
        out[h] = pd.Series(x, dd).dropna()
    return out


def main():
    _, S = edges.build()
    real = {k: v for k, v in S.items() if k[0] in ("A7", "A9", "B1", "B2")}
    real["A7", "NQ"] = edges.legs(scalp.load("NQ", scalp.P["NQ"][3]), "A7") - COST["NQ"]   # futures only, like the random timings
    D = {m: shifted_day(m) for m in ["SPY", "QQQ", "IWM", "DIA"] + ABROAD}
    for m in ("SPY", "FTSE100"):
        assert abs(D[m][0][0].mean() - S["B1", m].mean()) < 1e-9
    assert abs(D["SPY"][1][0].mean() - S["B2", "SPY"].mean()) < 1e-9
    W = {m: windows(m, 2, 7) for m in ("BTC", "ETH")} | {m: windows(m, 17.5, 5) for m in ("SPX", "NQ")}
    assert abs(W["BTC"][21].mean() - S["A9", "BTC"].mean()) < .01

    def score(s):
        pick, P, _ = combine(s)
        if not pick:
            return 0., 0., 0
        y = late(P)
        m = MK["2024":].resample("W").sum().reindex(y.index).fillna(0)
        return tstat(y), alpha(y.values, m.values)[1][0], len(pick)

    t0, e0, n0 = score(real)
    res = []
    for _ in range(1000):
        h, g, k1, k2 = rng.integers(24), rng.integers(24), rng.integers(21), rng.integers(-10, 11)
        s = {("A9", m): W[m][h] for m in ("BTC", "ETH")} | {("A7", m): W[m][g] for m in ("SPX", "NQ")}
        s |= {("B1", m): D[m][0][k1] for m in D} | {("B2", m): D[m][1][k2] for m in ("SPY", "QQQ", "IWM", "DIA")}
        res.append(score(s))
    r = np.nan_to_num(np.array(res, float))
    print(f"real rules: t {t0:.2f}, after removing market exposure {e0:.2f}, {n0} rules in")
    print(f"1000 random timings: t middle {np.median(r[:, 0]):.2f}, best 5% from {np.percentile(r[:, 0], 95):.2f}; share as good as the real one {np.mean(r[:, 0] >= t0) * 100:.1f}%")
    print(f"after removing exposure: middle {np.median(r[:, 1]):.2f}, best 5% from {np.percentile(r[:, 1], 95):.2f}; share as good {np.mean(r[:, 1] >= e0) * 100:.1f}%")
    print(f"random timings that reach t >= 1.65 (the pass mark): {np.mean(r[:, 0] >= 1.65) * 100:.1f}%")


if __name__ == "__main__":
    main()
