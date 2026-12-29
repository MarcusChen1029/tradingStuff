"""Fixed multipliers for wick_range.pine: wick depth / mean range of the previous 10 first candles
(5000 bars of a free TradingView plan hold only about 12 openings of a 24-hour perpetual on 5 minutes).
Chosen on the first half of the days (median over symbols), checked on the second half."""
import sys
import numpy as np, pandas as pd
import fetch as F, opening as O
Q = (80, 90, 95)
WINDOW = int(sys.argv[1]) if len(sys.argv) > 1 else 10
for tf in (5, 15):
    H = {}
    for s in F.universe().id:
        D = O.load(s); days = sorted(D)
        if len(days) < 100: continue
        f = O.feats(np.array([O.agg(D[d], tf)[0] for d in days]))
        rel = f["A"] / pd.Series(f["R"]).rolling(WINDOW).mean().shift(1).to_numpy(); h = len(days) // 2
        H[s] = rel[WINDOW:h], rel[h:], np.array(days[h:])
    m = [round(float(np.median([np.percentile(a, q) for a, _, _ in H.values()])), 2) for q in Q]
    c = pd.DataFrame({s: [np.mean(b <= x) for x in m] for s, (_, b, _) in H.items()}, index=Q).T
    allb = np.concatenate([b for _, b, _ in H.values()])
    print(f"{WINDOW} days, {tf} min: multipliers {m}; second half, all {len(allb)} mornings of {len(H)} symbols: {[round(float(np.mean(allb <= x)), 3) for x in m]}")
    print("  per symbol min / median / max:", {q: [round(float(v), 2) for v in (c[q].min(), c[q].median(), c[q].max())] for q in Q})
    print(c.loc[["SPY", "QQQ", "NVDA", "TSLA", "AAPL", "CRCL", "NBIS"]].round(2).T.to_string())
