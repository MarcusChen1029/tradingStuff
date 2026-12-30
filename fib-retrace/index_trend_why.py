"""After the exams, description only: the four-market sleeve without BTC, half the index, size of the positions and number of trades."""
import numpy as np
import pandas as pd

import index_trend as I
import trend as T

t20 = I.sleeve(T.A, T.R, False)
cut = lambda d: {k: v for k, v in d.items() if k != "crypto"}
no = I.sleeve(cut(I.FOUR), cut(I.FOUR_R), False)
for n, f in (("NASDAQ", "QQQ"), ("SP500", "SPY")):
    ix = I.us(n, f, False)
    for a in (None, "2010-01-01"):
        x = I.lines(ix, t20, no, a and pd.Timestamp(a)).rename(columns={"H4": "H4_no_BTC"})
        x["HALF"] = x.HOLD / 2
        I.table(x[["HOLD", "HALF", "H4_no_BTC"]], n)
for nm, sec in (("20 markets", T.A), ("4 markets", I.FOUR)):
    ch, days = 0, None
    for ms in sec.values():
        for m in ms:
            c, _ = T.futures(m)
            h = pd.Series(T.hold(T.signals(c)["T"].to_numpy(), c.diff().ewm(span=33, min_periods=33).std().fillna(0).to_numpy(), T.WARM), c.index)
            h = h[h.index >= "2010-01-01"]
            ch += (h.diff().fillna(0) != 0).sum() / (len(h) / T.YEAR)
    print(nm, "position changes a year, all markets together:", round(ch))

# the four-market version on the same foreign indices: not planned beforehand, so it can only warn
rows = []
t4 = I.sleeve(I.FOUR, I.FOUR_R, False)
for n in I.NEW:
    c = T.daily(f"{T.HERE}/data/fut2/{n}.csv", "price")
    real = T.daily(f"{T.HERE}/data/raw2/{n}.csv", "PRICE").reindex(c.index, method="ffill").bfill().abs()
    d = I.table(I.lines(I.index_lines(c, real, n, False), t20, t4), n)
    rows += [dict(index=n, line=k) | v.to_dict() for k, v in d.iterrows()]
r = pd.DataFrame(rows)
r.round(4).to_csv(f"{T.HERE}/index_trend_four_abroad.csv", index=False)
f = r.pivot(index="index", columns="line", values="fall")
print("\nsmaller fall than HOLD: H4", (f.H4 > f.HOLD).sum(), "H20", (f.H20 > f.HOLD).sum(), "of", len(f), "| H4 smaller than V", (f.H4 > f.V).sum())
