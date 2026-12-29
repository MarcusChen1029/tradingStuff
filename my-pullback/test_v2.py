"""Version 2: no look-ahead, his hours and limits kept, reward at least 2x risk; then gross results and the effect of costs."""
import sys
import numpy as np, pandas as pd, backtest as B
sys.stdout.reconfigure(encoding="utf-8")
KW = dict(stop_at="h1", min_rr=2.0, manage=True)
for m in B.MARKETS:
    d = B.load(m); full = B.run(d, **KW); n = bad = 0
    for x in range(len(d) // 5, len(d), 3511):
        part, last = B.run(d.iloc[:x], **KW), d.ts.iloc[x - 1]
        p, w = (t[t.t_out < last] for t in (part, full))
        n += len(w); bad += len(p) != len(w) or not np.allclose(p[["entry", "stop0", "target", "net"]], w[["entry", "stop0", "target", "net"]])
    tw = pd.to_datetime(full.t, unit="ms").dt.hour, pd.to_datetime(full.t_out, unit="ms").dt.hour
    ny = pd.to_datetime(full.t, unit="ms").dt.tz_localize("UTC").dt.tz_convert("America/New_York").dt.strftime("%H:%M")
    ok = (full.rr >= 2 - 1e-9).all() and (tw[0] < 16).all() and (tw[1] <= 16).all() and full.groupby("session").size().max() <= 2 and not ny.between("09:15", "09:44").any()
    print(m, "look-ahead trades compared", n, "cuts that differ", bad, "| limits kept", ok); assert ok and not bad
    t = full[full.kind != "range"].copy(); pct = (t.entry - t.stop0).abs() / t.entry * 100
    for nm, q in (("all", pct > 0), ("stop>=0.3%", pct >= 0.3), ("with trend", t.kind == "with"), ("pullback day", t.kind == "against")):
        g = t[q]
        if len(g) < 5: print(f"   {nm:12} n{len(g):4d}"); continue
        print(f"   {nm:12} n{len(g):4d} RR{g.rr.median():.2f} hit{B.stat(g).get('hit', float('nan')):3.0f}% gross{g.gross.mean():+.2f}+-{g.gross.std()/len(g)**.5:.2f} net{g.net.mean():+.2f}+-{g.net.std()/len(g)**.5:.2f} stop median {pct[q].median():.2f}%")
