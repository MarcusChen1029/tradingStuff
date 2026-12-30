"""Index plus trend against holding the index, with costs measured on Vest. Rules: SPEC.md, last section.
Run: python index_trend.py seen | exam"""
import sys

import numpy as np
import pandas as pd

import trend as T

VC = pd.read_csv(f"{T.HERE}/vest_cost.csv", index_col=0)
FUND = {y: x for k in T.A for x, y in zip(T.A[k], T.R[k])}                       # fund -> futures name
FOUR = dict(index=["NASDAQ"], metal=["GOLD"], energy=["CRUDE_W"], crypto=["BITCOIN"])
FOUR_R = {k: [r for r, a in FUND.items() if a in v] for k, v in FOUR.items()}
NEW = ["FTSE100", "IBEX", "MSCISING", "TOPIX", "FTSECHINAA", "BOVESPA", "KOSPI", "SMI"]
CUT = pd.Timestamp("2024-04-01")


def costs(stress):
    """Cost per side and yearly funding paid by longs, by market name (futures or fund)."""
    def side(m):
        r = VC.loc[FUND.get(m, m)] if FUND.get(m, m) in VC.index else VC.loc["SP500"]         # foreign indices: as the S&P 500
        return (r.fee + r.half_mean * (3 if stress else 1)) / 100

    def year(m):
        return (0.1095 if FUND.get(m, m) in ("BITCOIN", "ETHEREUM") else 0.0) + (0.02 if stress else 0.0)
    return side, year


def sleeve(sec, sec_r, stress):
    """T of a group of markets: futures to 2024-03, funds and spot after that."""
    a, b = T.book(sec, T.futures, *costs(stress))[1]["T"], T.book(sec_r, T.fund, *costs(stress))[1]["T"]
    return pd.concat([a[a.index < CUT], b[b.index >= CUT]])


def index_lines(c, real, name, stress):
    """HOLD in per cent of the index, V in its own risk units."""
    side, year = costs(stress)
    days = c.index.to_series().diff().dt.days.fillna(0)
    hold = c.diff() / real.shift() - (0.02 if stress else 0.0) * days / 365
    return pd.DataFrame({"HOLD": hold.iloc[T.WARM:], "V": T.market(c, real, side(name), year(name))["L"]})


def lines(ix, t20, t4=None, first=None, last=None):
    """All lines on the days of the trend sleeve; an index that is closed that day earns 0. Scaled to the volatility of HOLD."""
    d = pd.DataFrame({"T20": t20, "T4": t4}) if t4 is not None else pd.DataFrame({"T20": t20})
    d = d[(d.index >= ix.index[0]) & (d.index <= ix.index[-1])].fillna(0)
    d = d.join(ix).fillna(0)
    out = pd.DataFrame({"HOLD": d.HOLD, "V": d.V})
    for k in d.columns.intersection(["T20", "T4"]):
        out["H" + k[1:]] = T.half_half(d[[k]].rename(columns={k: "T"}), d.V)["H"]
    r = d.V.ewm(span=126, min_periods=63).std().shift(2)
    out["V"] = d.V / r
    out = out.dropna()
    out = out[(out.index >= (first or out.index[0])) & (out.index <= (last or out.index[-1]))]
    return out * (out.HOLD.std() / out.std())


def look(r):
    w = np.r_[1.0, (1 + r).cumprod()]
    top = np.maximum.accumulate(w)
    under = np.flatnonzero(w == top)
    y = (1 + r).groupby(r.index.year).prod() - 1
    return dict(year=w[-1] ** (T.YEAR / len(r)) - 1, vol=r.std() * T.YEAR ** 0.5, sharpe=T.stat(r)[0], t=T.stat(r)[1], fall=(w / top - 1).min(),
                worst_year=y.min(), under=np.diff(np.r_[under, len(w)]).max() / T.YEAR)


def table(x, title):
    d = pd.DataFrame({k: look(x[k]) for k in x}).T
    print(f"\n{title}: {x.index[0].date()} to {x.index[-1].date()}")
    f = d.copy()
    f[["year", "vol", "fall", "worst_year"]] *= 100
    print(f.round({"year": 1, "vol": 1, "sharpe": 2, "t": 2, "fall": 1, "worst_year": 1, "under": 1}).to_string())
    return d


def redraw(x, n=2000, block=63, seed=1):
    """Share of re-drawn histories (blocks of 3 months, the lines kept together) in which the fall is smaller than HOLD's."""
    rng, v, k = np.random.default_rng(seed), x.to_numpy(), list(x)
    win = np.zeros(len(k))
    for _ in range(n):
        i = (rng.integers(0, len(v) - block, len(v) // block + 1)[:, None] + np.arange(block)).ravel()[:len(v)]
        w = np.cumprod(1 + v[i], axis=0)
        f = (w / np.maximum.accumulate(w, axis=0) - 1).min(axis=0)
        win += f > f[0]
    return {a: round(b / n, 2) for a, b in zip(k[1:], win[1:])}


def us(name, fund, stress):
    a, b = index_lines(*T.futures(name), name, stress), index_lines(*T.fund(fund), fund, stress)
    return pd.concat([a[a.index < CUT], b[b.index >= CUT]])


def old_sp():
    c = T.yahoo("^GSPC")
    c = c[(c.index >= "1970-01-01") & (c.index < "1984-01-01")]
    rf = (T.yahoo("^IRX") / 100).reindex(c.index, method="ffill")
    return ((1 + c.pct_change().fillna(0) + (0.04 - rf.shift().bfill()) / 252).cumprod() * c.iloc[0],) * 2


if __name__ == "__main__":
    rows = []
    for stress in (False, True):
        t20 = sleeve(T.A, T.R, stress)
        tag = "stress" if stress else "Vest costs"
        if sys.argv[1] == "seen":
            t4 = sleeve(FOUR, FOUR_R, stress)
            for n, f in (("NASDAQ", "QQQ"), ("SP500", "SPY")):
                ix = us(n, f, stress)
                for a, b in ((None, None), ("2010-01-01", None), ("2024-04-01", None)):
                    x = lines(ix, t20, t4, a and pd.Timestamp(a), b)
                    d = table(x, f"{n}, {tag}")
                    rows += [dict(index=n, cost=tag, start=x.index[0].date(), line=k) | v.to_dict() for k, v in d.iterrows()]
                    if a is None:
                        print("smaller fall than HOLD in re-drawn histories:", redraw(x))
        else:
            x = lines(index_lines(*old_sp(), "SP500", stress), t20, first=pd.Timestamp("1972-01-01"))
            d = table(x, f"exam 1, S&P 500, {tag}")
            print("PASS" if d.fall.H20 > max(d.fall.HOLD, d.fall.V) else "FAIL")
            rows += [dict(index="SP500_OLD", cost=tag, start=x.index[0].date(), line=k) | v.to_dict() for k, v in d.iterrows()]
            res = []
            for n in NEW:
                c = T.daily(f"{T.HERE}/data/fut2/{n}.csv", "price")
                real = T.daily(f"{T.HERE}/data/raw2/{n}.csv", "PRICE").reindex(c.index, method="ffill").bfill().abs()
                x = lines(index_lines(c, real, n, stress), t20)
                d = table(x, f"exam 2, {n}, {tag}")
                rows += [dict(index=n, cost=tag, start=x.index[0].date(), line=k) | v.to_dict() for k, v in d.iterrows()]
                res.append((d.fall.H20 > d.fall.HOLD, d.fall.H20 > d.fall.V, d.sharpe.H20 - d.sharpe.HOLD))
            a, b, s = zip(*res)
            print(f"\nexam 2, {tag}: smaller fall than HOLD {sum(a)} of {len(a)}, than V {sum(b)} of {len(b)}, median Sharpe gain {np.median(s):.2f}",
                  "PASS" if sum(a) >= 0.8 * len(a) and sum(b) > len(b) / 2 and np.median(s) > 0 else "FAIL")
    pd.DataFrame(rows).round(4).to_csv(f"{T.HERE}/index_trend_{sys.argv[1]}.csv", index=False)
