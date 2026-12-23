import json, sys
import numpy as np, pandas as pd
from lib import *
from analyze import boot, PER, read
who = sys.argv[1]; d = read("ladder"); d = d[PER[who](d.t) & d.full]; out = {}
for (w, s), g in [((w, s), g) for w, z in d.groupby("what") for s, g in (z.groupby("lvl") if w == "rung" else [("all", z)] + [(n, z[(z.lvl >= a) & (z.lvl < b)]) for a, b, n in ((0, 10, "<10%"), (10, 20, "10-20%"), (20, 40, "20-40%"), (40, 1e9, ">40%"))])]:
    if len(g) < 30: continue
    y, z = g[g.t55 != 0], g[g.t1010 != 0]; dd = g.t // DAY
    out[f"{w}_{s}"] = r = {"n": len(g), "p55": [round(float((y.t55 == 1).mean()), 4), *map(float, boot((y.t55 == 1).astype(float), y.t // DAY))], "p1010": [round(float((z.t1010 == 1).mean()), 4), *map(float, boot((z.t1010 == 1).astype(float), z.t // DAY))],
        "up60": round(float(np.nanmean(up(g.ret60))), 4), "up1440": [round(float(np.nanmean(up(g.ret1440))), 4), *map(float, boot(up(g.ret1440), dd))], "mean1440": [round(float(g.ret1440.mean()), 5), *map(float, boot(g.ret1440, dd))], "med1440": round(float(g.ret1440.median()), 4), "mfe": round(float(g.mfe.median()), 4), "mae": round(float(g.mae.median()), 4)}
    print(f"{who} {w} {s}: n {r['n']}  +5/-5 {r['p55']}  +10/-10 {r['p1010']}  up60 {r['up60']} up24h {r['up1440']} mean24h {r['mean1440']} med {r['med1440']} mfe {r['mfe']} mae {r['mae']}")
json.dump(out, open(DATA / f"ladder_{who}.json", "w"), indent=1)
