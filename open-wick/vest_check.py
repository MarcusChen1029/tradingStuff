"""Recount from Vest 1-minute candles (two separate positions, long and short), concentration, and results at measured spreads."""
import numpy as np, pandas as pd, fetch as F
T = pd.read_csv(F.DATA / "vest_trades.csv"); T = T[T.q == 50]; T["day"] = T.day.astype(str)
FULL = dict(NBIS=.347, CRWV=.068, IREN=.493, NVDA=.063, TSLA=.067, QQQ=.040, NDX=.006, SPX=.010)   # % spread, one reading 2026-12-29 07:20 UTC
def leg(b, p, stop, side, end):
    for o, h, l, c in b:
        if (l <= stop if side > 0 else h >= stop): return side * ((min(stop, o) if side > 0 else max(stop, o)) - p)
    return side * (end - p)
rows = []
for f in (F.DATA / "vest").glob("*.npz"):
    s = f.stem.split("-")[0]; z = np.load(f); ix = {t: i for i, t in enumerate(z["ts"])}; g = T[T.sym == s].set_index("day")
    for d in F.days():
        if str(d) not in g.index or F.ms(d, 9, 30) not in ix: continue
        i = ix[F.ms(d, 9, 30)]; b = z["x"][i:i + 15, :4]; p = z["x"][i - 1, 3]; r = g.loc[str(d)]; D = r.dist * p / 100
        two = (leg(b, p, p - D, 1, b[-1, 3]) + leg(b, p, p + D, -1, b[-1, 3])) / p * 100
        rows.append((s, str(d), r.gross, two))
R = pd.DataFrame(rows, columns="sym day one two".split()); e = (R.one - R.two).abs()
print("mornings recounted", len(R), "; largest difference", e.max().round(4), "; above 0.01%:", (e > .01).sum()); print(R[e > .01].round(3).to_string())
for s, sp in FULL.items():
    g = T[T.sym == s]; n = g.gross - 4 * (g.fee + sp / 2); c = n.cumsum(); top = g.gross.nlargest(3).sum()
    print(f"{s:5} gross {g.gross.mean():+.3f} cost {4 * (g.fee.iloc[0] + sp / 2):.3f} net {n.mean():+.3f} t {n.mean() / n.std() * len(n) ** .5:+.1f} win {np.mean(n > 0):.0%} | without best 3 mornings net {(n.sum() - top + 3 * 4 * (g.fee.iloc[0] + sp / 2)) / (len(n) - 3):+.3f} | worst morning {n.min():.2f} drawdown {(c - c.cummax()).min():.1f} | h1 {n[~g.h2].mean():+.3f} h2 {n[g.h2].mean():+.3f}")
for s in ("NBIS",): print(T[T.sym == s].nlargest(5, "gross")[["day", "gross", "dist"]].round(2).to_string(index=False))
