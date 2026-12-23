"""Which circumstances at the trigger go with 'it keeps going' or 'it makes the board'? Every cell on discovery and on the sealed half year, side by side.
The cuts were fixed on 2026-12-23 after looking at discovery only.   python conditions.py"""
import json
import numpy as np, pandas as pd
from lib import *
from analyze import boot, read
f = read("main"); f = f[(f.kind == 1) & f.full].copy(); disc = f.t < SPLIT; h = f.hour + (f.t % 60) / 60; v = np.nanquantile(f.rv_trig[disc], [1 / 3, 2 / 3]); inf = np.inf
def cut(x, e, n): return pd.Series(pd.cut(np.asarray(x, "f8"), e, labels=n, right=False), index=f.index)
C = {"move": cut(f.move * 100, [3, 4, 6, inf], ["3-4%", "4-6%", ">=6%"]),
     "crowd": cut(f.others15, [0, 1, 5, 20, inf], ["alone", "1-4 others", "5-19 others", ">=20 others"]),
     "btc_w": cut(f.btc_w * 100, [-inf, -.1, .1, .3, inf], ["BTC down", "BTC flat", "BTC +0.1-0.3%", "BTC >+0.3%"]),
     "rank0": cut(f.rank0, [1, 11, 51, 151, 9999], ["1-10", "11-50", "51-150", ">150"]),
     "r1440": cut(f.r1440 * 100, [-inf, -10, 0, 10, 30, inf], ["<-10%", "-10-0%", "0-10%", "10-30%", ">30%"]),
     "r240": cut(f.r240 * 100, [-inf, -5, 0, 5, inf], ["<-5%", "-5-0%", "0-5%", ">5%"]),
     "volume": cut(f.rv_trig, [0, v[0], v[1], inf], [f"<{v[0]:.0f}x", f"{v[0]:.0f}-{v[1]:.0f}x", f">{v[1]:.0f}x"]),
     "shape": cut(f.last_min, [-inf, .25, .7, inf], ["steady", "mixed", "one minute"]),
     "turnover": cut(f.tv24, [1e6, 5e6, 2e7, 1e8, inf], ["1-5M", "5-20M", "20-100M", ">100M"]),
     "session": cut(np.where(h < 5, h + 24, h), [5, 8, 16, 21.5, 29], ["05-08", "08-16", "16-21:30", "21:30-05"]),
     "since": cut(f.h_since_pump, [0, 24, 72, 720.1], ["<1 day", "1-3 days", ">3 days"]),
     "place7d": cut(f.pos7d, [-inf, .1, .5, .9, inf], ["bottom 10%", "lower half", "upper half", "top 10%"]),
     "funding": cut(f.fund8h * 100, [-inf, -.02, .0, .0101, inf], ["<-0.02%", "-0.02-0%", "0-0.01%", ">0.01%"]),
     "prior": cut(np.where(f.fresh.astype(bool), 1, 0), [0, 1, 2], ["crash within 4h", "nothing for 4h"]),                  # added after the sealed period was opened
     "age": cut(f.age_d, [0, 30, 180, inf], ["<30 days", "30-180 days", ">180 days"])}
def cell(z):
    d = z.t // DAY; y = z[z.touch5_5 != 0]; n = z[(z.rank0 > 10) & (z.best_rank < 9999)]; m = n[n.day_rank < 9999]; s = lambda x, dd: [round(float(np.nanmean(x)), 4), *map(float, boot(x, dd))] if len(x) >= 30 else [None] * 3
    return {"n": len(z), "p55": s((y.touch5_5 == 1).astype(float), y.t // DAY), "up60": s(up(z.ret60), d), "ret60": s(z.ret60, d), "up24": s(up(z.ret1440), d), "ret24": s(z.ret1440, d), "med24": round(float(z.ret1440.median()), 4), "top10": s((n.best_rank <= 10).astype(float), n.t // DAY), "dayend10": s((m.day_rank <= 10).astype(float), m.t // DAY), "run10": round(float((z.mfe >= .10).mean()), 4)}
out = {"all": {"disc": cell(f[disc]), "sealed": cell(f[~disc])}, "cells": []}
for k, c in C.items():
    for n in c.cat.categories:
        a, b = f[disc & (c == n)], f[~disc & (c == n)]
        if len(a) >= 100 and len(b) >= 50: out["cells"].append({"by": k, "cell": n, "disc": cell(a), "sealed": cell(b)})
json.dump(out, open(DATA / "conditions.json", "w"), indent=1)
F = lambda r, k: "   -             " if r[k][0] is None else f"{r[k][0]:.3f}[{r[k][1]:.3f},{r[k][2]:.3f}]"
print("ALL disc", {k: F(out["all"]["disc"], k) for k in ("p55", "up60", "up24", "ret24", "top10", "dayend10")}); print("ALL seal", {k: F(out["all"]["sealed"], k) for k in ("p55", "up60", "up24", "ret24", "top10", "dayend10")})
for r in out["cells"]: print(f"{r['by']:<9}{r['cell']:<14}{r['disc']['n']:>6}{r['sealed']['n']:>6} | 5/5 " + " ".join(F(r[p], "p55") for p in ("disc", "sealed")) + " | up60 " + " ".join(f"{r[p]['up60'][0]:.3f}" for p in ("disc", "sealed")) + " | 24h% " + " ".join(f"{100*r[p]['ret24'][0]:+.2f}" for p in ("disc", "sealed")) + " | top10 " + " ".join(F(r[p], "top10") for p in ("disc", "sealed")) + " | end10 " + " ".join(F(r[p], "dayend10")[:5] for p in ("disc", "sealed")))
for k, ref in (("p55", .5), ("up60", None), ("up24", None), ("top10", None), ("dayend10", None)):
    tot = good = 0; names = []
    for r in out["cells"]:
        a, b = r["disc"][k], r["sealed"][k]
        if None in a or None in b: continue
        tot += 1; ra, rb = (ref, ref) if ref else (out["all"]["disc"][k][0], out["all"]["sealed"][k][0]); up = a[0] > ra
        if (a[1] > ra and b[1] > rb) or (a[2] < ra and b[2] < rb): good += 1; names.append(f"{r['by']}:{r['cell']} {'+' if up else '-'}")
    print(f"{k}: {good} of {tot} cells hold in both periods (chance alone: about {tot*.05*.025:.2f})", names)
