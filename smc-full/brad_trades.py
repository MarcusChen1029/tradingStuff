"""Checks the prices Brad Goh states in his videos against real candles. Rules: SPEC-BRAD-TRADES.md. Run: python smc-full/brad_trades.py
Times are UTC; he calls 15:00 Singapore (07:00 UTC) the London open all year. GBPJPY, GBPUSD and late gold: Yahoo; gold to 12 Nov 2026: the 1-minute files of scalp."""
import json
import os
import sys
import urllib.request as u
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scalp"))
import scalp

DATA = HERE / "data"
DATA.mkdir(exist_ok=True)
TOL = .0005


def yahoo(s, iv, a, b):
    f = DATA / f"{s.replace('=', '_')}_{iv}.csv"
    if not f.exists():
        parts, a, b = [], pd.Timestamp(a, tz="UTC"), pd.Timestamp(b, tz="UTC")
        while a < b:
            e = min(a + pd.Timedelta(days=50 if iv == "5m" else 180), b)
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?interval={iv}&period1={int(a.timestamp())}&period2={int(e.timestamp())}"
            r = json.loads(u.urlopen(u.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read())["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            parts.append(pd.DataFrame(dict(t=r["timestamp"], o=q["open"], h=q["high"], l=q["low"], c=q["close"])))
            a = e
        pd.concat(parts).dropna().drop_duplicates("t").sort_values("t").to_csv(f, index=False)
    d = pd.read_csv(f)
    d.index = pd.to_datetime(d.pop("t"), unit="s", utc=True)
    return d


class Day:
    """One calendar day; w(a, b) gives the candles that start between two clock times, 'hh:mm', b may lie on a later day (+24 h = '31:00')."""
    def __init__(self, d, day):
        self.d, self.day = d, day

    def w(self, a, b):
        x = [self.day + pd.Timedelta(hours=int(k.split(":")[0]), minutes=int(k.split(":")[1])) for k in (a, b)]
        i, j = self.d.index.searchsorted(x[0]), self.d.index.searchsorted(x[1])
        return self.d.h.values[i:j], self.d.l.values[i:j], self.d.o.values[i:j]


# Each check gets a Day and the shift s of all stated levels (0 = as stated) and returns True when the whole story fits.
def gj_thu(x, s):                     # U7yRfS4lWX8: Thursday; short from 216.57 at the open, 216.29 reached, 215.85 not by 13:00, then up through the stop
    a, b, c = x.w("06:00", "08:00"), x.w("07:00", "13:00"), x.w("13:00", "18:00")
    k = (216.57 + s) * TOL
    return x.day.dayofweek == 3 and abs(a[0].max() - 216.57 - s) <= k and b[1].min() <= 216.29 + s + k and b[1].min() > 215.85 + s and c[0].max() > max(a[0].max(), b[0].max()) and c[1][:1].min() > 215.85 + s


def gj_mon(x, s):                     # iRsLlSHwkdE: Monday short, half closed at 216.34, 215.85 not reached; Tuesday morning back to 216.6, later stopped above it
    a, b, c = x.w("06:00", "22:00"), x.w("24:00", "31:00"), x.w("31:00", "46:00")
    k = (216.6 + s) * TOL
    return x.day.dayofweek == 0 and len(b[0]) > 0 and len(c[0]) > 0 and a[1].min() <= 216.34 + s and min(a[1].min(), b[1].min()) > 215.85 + s and abs(b[0].max() - 216.6 - s) <= k and c[0].max() > b[0].max() and a[0][:3].max() > 216.34 + s


def gj_dec(x, s):                     # mFyE9aQmQWU + KeXsNF-H-ug: December; long 208.65 about 06:20-06:45, sold at a higher high before 07:00; short at 06:58, first lower, stopped by 07:45
    a, b, c, e = x.w("06:20", "06:45"), x.w("06:30", "07:00"), x.w("07:05", "07:30"), x.w("07:30", "07:45")
    p = 208.65 + s
    return x.day.month == 12 and a[1].min() <= p <= a[0].max() and b[0].max() >= p + .05 and b[1].min() > p - .10 and c[1].min() < x.w("06:55", "07:00")[2][0] and e[0].max() > c[0].max()


def gj_nov(x, s):                     # jfrv8JTlXzo + 35wr17mF6QU: earlier low 211.2, short before the open stopped after it, later long fails just under 212.7
    a, b = x.w("-7:00", "06:20"), x.w("07:00", "09:10")
    k = (212.7 + s) * TOL
    return x.day.month == 11 and abs(a[1].min() - 211.2 - s) <= k and 212.66 + s - k <= b[0].max() < 212.7 + s + .02 and b[0].max() > x.w("06:20", "07:00")[0].max()


def gj_nov2(x, s):                    # the same after the first run: he calls 211.2 the low of the one-hour swing, so it may be up to 4 days old, not only from that night
    a, b = x.w("-96:00", "06:20"), x.w("07:00", "09:10")
    k = (212.7 + s) * TOL
    return x.day.month == 11 and len(a[1]) > 0 and abs(a[1].min() - 211.2 - s) <= k and 212.66 + s - k <= b[0].max() < 212.7 + s + .02 and b[0].max() > x.w("06:20", "07:00")[0].max()


def gu_oct(x, s):                     # FZhO5wLN1BI: falling market, long just before the open, 1.33287 reached, then lower again
    a, b, c = x.w("06:00", "08:00"), x.w("08:00", "12:00"), x.w("-18:00", "06:00")
    k = 1.33287 * TOL
    return abs(a[0].max() - 1.33287 - s) <= k and b[1].min() < a[1].min() and c[2][0] > a[2][0] and c[1].min() >= a[1].min() - k


def xau_mon(x, s):                    # Pa2GOkhq060: Monday long about 06:45, low 4180 swept before it, 4191 not reached, stopped below the low
    a, b = x.w("00:00", "06:45"), x.w("06:45", "13:00")
    if not len(a[1]) or not len(b[1]):
        return False
    low, k = a[1][-165:].min(), 4180 * TOL
    hit = np.flatnonzero(b[1] < low - 1)
    return x.day.dayofweek == 0 and abs(low - 4180 - s) <= k and len(hit) > 0 and b[0][:hit[0] + 1].max() < 4191 + s


def xau_4070(x, s):                   # D-71GbA4tGI: long 06:50 above 4070, a low that held at least on two earlier days, stopped the same day
    y = [x.w(f"{-24 * n}:00", f"{24 - 24 * n}:00")[1] for n in range(1, 6)]
    k, a, b = 4070 * TOL, x.w("06:00", "06:50"), x.w("06:50", "15:00")
    return sum(len(v) > 0 and abs(v.min() - 4070 - s) <= k for v in y) >= 2 and len(a[1]) > 0 and a[1].min() >= 4070 + s - k and a[1].min() < (4070 + s) * 1.01 and b[1].min() < a[1].min()


def xau_4300(x, s):                   # krYCf4FSsDk: long just after the open with 4300 as the last higher low below, never touched, higher within hours
    a, b = x.w("07:00", "07:10"), x.w("07:00", "13:00")
    y = x.w("00:00", "07:00")[1]
    return len(y) > 0 and len(a[1]) > 0 and abs(y.min() - 4300 - s) <= 4300 * TOL * 2 and b[1].min() > 4300 + s and b[0][-180:].max() > a[2][0] * 1.003


def xau_3614(x, s):                   # Qt-T7_sA1eM: late November gold at the stated order block
    a = x.w("06:00", "08:00")
    return x.day.month == 11 and len(a[1]) > 0 and a[1].min() <= (3614.23 + s) * (1 + TOL) and a[0].max() >= (3614.23 + s) * (1 - TOL)


if __name__ == "__main__":
    J1, J5 = yahoo("GBPJPY=X", "1h", "2026-01-02", "2027-01-01"), yahoo("GBPJPY=X", "5m", "2026-11-03", "2027-01-01")
    U1, G5 = yahoo("GBPUSD=X", "1h", "2026-01-02", "2027-01-01"), yahoo("GC=F", "5m", "2026-11-03", "2027-01-01")
    X = scalp.load("XAU", scalp.P["XAU"][3])
    X.index = pd.to_datetime(X.t, unit="s", utc=True)
    T = [("U7yRfS4lWX8", "GBPJPY", "2026-09-16", J1, 216.57, gj_thu), ("iRsLlSHwkdE", "GBPJPY", "2026-09-23", J1, 216.6, gj_mon),
         ("krYCf4FSsDk", "gold", "2026-09-30", X, 4300, xau_4300), ("Pa2GOkhq060", "gold", "2026-10-23", X, 4180, xau_mon),
         ("D-71GbA4tGI", "gold", "2026-10-27", X, 4070, xau_4070), ("FZhO5wLN1BI", "GBPUSD", "2026-11-04", U1, 1.33287, gu_oct),
         ("jfrv8JTlXzo + 35wr17mF6QU", "GBPJPY", "2026-11-20", J5, 211.2, gj_nov),
         ("the same, corrected", "GBPJPY", "2026-11-20", J5, 211.2, gj_nov2), ("Qt-T7_sA1eM", "gold", "2026-12-16", G5, 3614.23, xau_3614),
         ("mFyE9aQmQWU + KeXsNF-H-ug", "GBPJPY", "2026-12-23", J5, 208.65, gj_dec)]
    rng = np.random.default_rng(7)
    print("video | market | published | days that fit | lag in days | share of made-up levels that also fit some day")
    for v, m, pub, d, lev, f in T:
        end = pd.Timestamp(pub, tz="UTC")
        days = [t for t in pd.date_range(end - pd.Timedelta(days=45), end - pd.Timedelta(days=1)) if t.dayofweek < 5 and len(Day(d, t).w("06:00", "08:00")[0]) and t - pd.Timedelta(hours=24) > d.index[0]]
        fit = [t for t in days if f(Day(d, t), 0.)]
        w = d[days[0]:end]
        w = w[(w.index.hour >= 6) & (w.index.hour < 8)]
        mid = ((w.h + w.l) / 2).values
        s = rng.choice(mid, 1000) * (1 + rng.uniform(-TOL, TOL, 1000)) - lev      # a made-up first level is a price that really traded in a London morning of these 45 days
        s = s[abs(s) > lev * .0015]
        luck = np.mean([any(f(Day(d, t), z) for t in days) for z in s[:400]])
        print(f"{v} | {m} | {pub} | {', '.join(t.strftime('%a %Y-%m-%d') for t in fit) or 'none'} | {', '.join(str((end - t).days) for t in fit)} | {100 * luck:.0f}%  ({len(days)} days, prices {w.l.min():.5g}-{w.h.max():.5g})")
