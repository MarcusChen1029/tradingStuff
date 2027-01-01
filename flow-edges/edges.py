"""Groups A and B of SPEC.md, and the combination. Run: python flow-edges/edges.py"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "scalp"), str(HERE.parent / "fib-retrace")]
import scalp
import trend

trend.HERE = str(HERE.parent / ".claude/worktrees/fib-retrace/fib-retrace")
DAILY = HERE.parent / ".claude/worktrees/coinglass-signals/yt-stack/data/daily"
NY, UK = "America/New_York", "Europe/London"
COST = dict(NQ=.0096, SPX=.0135, XAU=.0173, EURUSD=.0118, BTC=.0304, ETH=.0341)           # % round trip, Vest 2026-12-30
ABROAD = "BOVESPA FTSE100 FTSECHINAA FTSEINDO FTSETAIWAN IBEX KOSPI MIB MSCISING OMX SMI SPI200 TOPIX".split()
# rule: markets, zone and time in, zone and time out, side, hours held, long-only rule (must beat holding), weekdays of entry (Monday = 0)
A = {"A1": (["XAU"], NY, "18:05", NY, "03:00", 1, 8.9, True, (0, 1, 2, 3, 6)), "A2": (["XAU"], NY, "10:00", NY, "05:30", 1, 19.5, True, (0, 1, 2, 3)),
     "A3": (["EURUSD"], UK, "07:00", UK, "13:15", -1, 6.25, False, range(5)), "A4": (["EURUSD"], UK, "16:00", NY, "16:55", 1, 5.9, False, range(5)),
     "A7": (["SPX", "NQ"], NY, "16:00", NY, "09:30", 1, 17.5, True, range(5)), "A8": (["SPX", "NQ"], NY, "02:00", NY, "03:00", 1, 1, True, range(5)),
     "A9": (["BTC", "ETH"], "UTC", "21:00", "UTC", "23:00", 1, 2, True, range(7))}
TICKER = {"Gold": "XAU", "Silver": "XAG", "S&P 500": "SPX", "Nasdaq 100": "NQ"}


def legs(d, rule):
    """Net return in % per entry day from 1-minute candles: in and out at the open of the minute (at most 5 minutes later)."""
    _, z1, h1, z2, h2, side, _, _, days = A[rule]
    t, o = d.t.values, d.o.values
    dd = pd.date_range(pd.Timestamp(t[0], unit="s").date(), pd.Timestamp(t[-1], unit="s").date())
    dd = dd[dd.weekday.isin(list(days))]

    def at(day, z, h):
        return (day + pd.Timedelta(hours=int(h[:2]), minutes=int(h[3:]))).tz_localize(z).tz_convert("UTC").tz_localize(None).as_unit("s").asi8
    tin = at(dd, z1, h1)
    over = z1 == z2 and h2 < h1
    out = np.full(len(dd), np.nan)
    i = np.searchsorted(t, tin)
    good = (i < len(t)) & (t[np.minimum(i, len(t) - 1)] - tin <= 300)
    for plus in ((1, 2, 3, 4) if rule == "A7" else (1,) if over else (0,)):                # over weekends and holidays: the first morning with prices
        tout = at(dd + pd.Timedelta(days=plus), z2, h2)
        j = np.searchsorted(t, tout)
        ok = good & np.isnan(out) & (j < len(t)) & (t[np.minimum(j, len(t) - 1)] - tout <= 300)
        out[ok] = side * (o[j[ok]] / o[i[ok]] - 1) * 100
    return pd.Series(out, dd).dropna()


def quotes():
    """{(rule, market): net % per entry day} from the StrategyTune runs, checked against the average each run reported."""
    got = {}
    for r in json.loads((HERE / "quotes.json").read_text()):
        for k in [k for k in r["stats"] if "_" not in k]:
            s = "".join(r["stats"][f"{k}_{i}"] for i in range(sum(x.startswith(k + "_") for x in r["stats"])))
            day, v, i = pd.Timestamp(r["start"], unit="ms").normalize(), {}, 0
            while i < len(s):
                if s[i] != ".":
                    v[day] = (int(s[i:i + 2], 36) - 648) / 100
                    i += 1
                i, day = i + 1, day + pd.Timedelta(days=1)
            n, net, mid = (float(x) for x in r["stats"][k].split("|"))
            cut = [d for d, x in v.items() if x in (-6.48, 6.47)]                          # beyond the format's range: the rest of the reported sum belongs to them
            for d in cut:
                v[d] += (n * net / 100 - sum(v.values())) / len(cut) if len(cut) == 1 else np.nan
                print("clipped day restored:", r["ticker"], k, d.date(), round(v[d], 2), "%")
            assert len(v) == n and abs(np.mean(list(v.values())) * 100 - net) < .15, (r["ticker"], k, r["start"], len(v), n, np.mean(list(v.values())) * 100, net)
            got.setdefault((k, TICKER.get(r["ticker"], r["ticker"])), []).append(pd.Series(v))
    return {k: pd.concat(v).sort_index() for k, v in got.items()}


def tstat(x):
    return x.mean() / x.std() * len(x) ** .5 if len(x) > 2 else np.nan


def turn(c, r, cost=.04):
    """Turn of the month: buy at the close of the last-but-one trading day, sell at the close of the third of the new month."""
    m = c.index.to_period("M")
    left, nth = r.groupby(m).cumcount(ascending=False), r.groupby(m).cumcount()
    w = (left == 0) | (nth < 3)
    key = m.where(nth.values < 3, m + 1)
    g = r[w.values].groupby(key[w.values])
    return ((g.apply(lambda x: (1 + x / 100).prod() - 1) * 100 - cost)[g.size() == 4]).rename(lambda p: p.to_timestamp()), w


def row(rule, m, source, x, hours, hold=np.nan):
    h = x.index[0] + (x.index[-1] - x.index[0]) / 2
    a, b = x[x.index < h], x[x.index >= h]
    return dict(rule=rule, market=m, source=source, start=x.index[0].date(), end=x.index[-1].date(), n=len(x), avg_bp=x.mean() * 100, t=tstat(x), win=(x > 0).mean() * 100,
                half1=a.mean() * 100, half2=b.mean() * 100, t_to2023=tstat(x[x.index < "2024"]), t_2024on=tstat(x[x.index >= "2024"]), per_hour=x.mean() * 100 / hours, hold_per_hour=hold)


def build():
    rows, series = [], {}
    bars = {m: scalp.load(m, scalp.P[m][3]) for m in COST}
    for k, (ms, *_, hours, longonly, _) in A.items():
        for m in ms:
            d = bars[m]
            x = legs(d, k) - COST[m]
            weeks = (d.t.values[-1] - d.t.values[0]) / 604800
            hold = np.log(d.c.values[-1] / d.o.values[0]) * 1e4 / (weeks * (168 if m in scalp.CRYPTO else 115)) if longonly else np.nan
            rows.append(row(k, m, "bars", x, hours, hold))
            series[k, m] = x
    q = quotes()
    for (k, m), x in q.items():
        hours, hold = dict(A1=8.9, A2=19.5, A3=6.25, A4=5.9, A5=7, A6=6.5, A7=17.5, A8=1)[k], np.nan
        if m in ("XAU", "NQ"):
            g = pd.read_parquet(DAILY / ("GLD.parquet" if m == "XAU" else "QQQ.parquet")).close[x.index[0]:x.index[-1]]
            hold = np.log(g.iloc[-1] / g.iloc[0]) * 1e4 / ((g.index[-1] - g.index[0]).days / 7 * 115)
        rows.append(row(k, m, "quotes", x, hours, hold))
        if m == "NQ":                                                                      # the futures end in July 2025: real quotes go on from there
            old = series[k, m]
            both = pd.concat([old, x], axis=1, join="inner")
            print(f"{k} NQ, {len(both)} days in both sources: futures {both[0].mean() * 100:.2f} bp, quotes {both[1].mean() * 100:.2f} bp, correlation {both.corr().iloc[0, 1]:.3f}")
            x = pd.concat([old, x[x.index > old.index[-1]]])
        series[k, m] = x                                                                  # elsewhere real quotes replace the candles in the combination
    for m in ["SPY", "QQQ", "IWM", "DIA"] + ABROAD:
        if m in ABROAD:
            c = trend.daily(f"{trend.HERE}/data/fut2/{m}.csv", "price")                    # back-adjusted close and real contract price, as in trend.futures
            p = trend.daily(f"{trend.HERE}/data/raw2/{m}.csv", "PRICE").reindex(c.index, method="ffill").bfill().abs()
            r = (c.diff() / p.shift() * 100).fillna(0)
        else:
            c = pd.read_parquet(DAILY / f"{m}.parquet").close
            r = c.pct_change().fillna(0) * 100
        c, r = c["2005-12-28":], r["2005-12-28":]
        x, w = turn(c, r)
        x = x["2006":]
        rows.append(row("B1", m, "daily", x, 4, r.mean() * 100))                           # per day, not per hour
        series["B1", m] = x
        if m not in ABROAD:
            gap = pd.Series(c.index[1:], c.index[:-1])                                     # a weekday between two trading days without trading = holiday
            pre = [a for a, b in gap.items() if np.busday_count(a.date(), b.date()) > 1]
            x = r.reindex(pre).dropna()["2006":] - .04
            rows.append(row("B2", m, "daily", x, 1, r.mean() * 100))
            series["B2", m] = x
    return rows, series


def combine(series):
    """The one pre-registered combination: every rule with t >= 1 up to 2023, equal risk. Returns the rules and the daily result."""
    early = {k: tstat(x[x.index < "2024"]) for k, x in series.items()}
    pick = {k for k in series if early[k] >= 1}
    for same in ([("A1", "XAU"), ("A2", "XAU")], [("B1", m) for m in ("SPY", "QQQ", "IWM", "DIA")], [("B2", m) for m in ("SPY", "QQQ", "IWM", "DIA")]):
        have = sorted((k for k in same if k in pick), key=lambda k: -early[k])
        pick -= set(have[1:])
    pick = sorted(k for k in pick if (series[k].index >= "2024").sum() > 2)
    days = pd.date_range("2006-01-01", "2026-12-31")
    M = pd.DataFrame({k: series[k].reindex(days).fillna(0) for k in pick})
    sd = {k: series[k][series[k].index < "2024"].pipe(lambda x: (x ** 2).sum() / ((x.index[-1] - x.index[0]).days / 365)) ** .5 for k in pick}   # % a year, up to 2023
    P = sum(M[k] / sd[k] for k in pick) / len(pick)
    return pick, P, early


def main():
    rows, series = build()
    t = pd.DataFrame(rows)
    t["pass"] = (t.avg_bp > 0) & (t.t >= 2.5) & (t.half1 > 0) & (t.half2 > 0) & ~(t.per_hour <= t.hold_per_hour)
    t.round(3).to_csv(HERE / "edges.csv", index=False)
    print(t.round(2).to_string(index=False))

    pick, P, early = combine(series)
    y = P["2024":].resample("W").sum()
    print("\nCombination: rules with t >= 1 up to 2023, equal risk, from 2024 on")
    print("in:", ", ".join(f"{k[0]} {k[1]} (t {early[k]:.1f}, later {tstat(series[k][series[k].index >= '2024']):.1f})" for k in pick))
    print(f"2024-2026: weeks {len(y)}, t {tstat(y):.2f}, Sharpe {y.mean() / y.std() * 52 ** .5:.2f}, per year {P['2024':].groupby(P['2024':].index.year).sum().round(3).to_dict()} (1 = one year's risk of a single rule)")


if __name__ == "__main__":
    main()
