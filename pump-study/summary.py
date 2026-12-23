"""The remaining pieces of the report: fair yardsticks for the board, the board looked at backwards, by quarter, by coin, average paths, the tape."""
import json
import numpy as np, pandas as pd
from lib import *
from analyze import boot, read, auc
m = read("main"); m["sealed"] = m.t >= SPLIT; p, u, c = m[m.kind == 1], m[m.kind == 2], m[m.kind == -1]; out = {}
r4 = lambda x: round(float(x), 4)
def s(x, d): return [r4(np.nanmean(x)), *map(float, boot(x, d)), int(len(x))]
# 1. board: the same place on the list, with and without a pump just now
E = [(1, 11, "1-10"), (11, 21, "11-20"), (21, 51, "21-50"), (51, 101, "51-100"), (101, 9999, ">100")]; out["board_fair"] = []
for a, b, n in E:
    for z, per in ((False, "disc"), (True, "sealed")):
        r = {"rank": n, "period": per}
        for k, g in (("pump", p), ("usual", u)):
            q = g[(g.rank0 >= a) & (g.rank0 < b) & (g.best_rank < 9999) & (g.sealed == z)]; e = q[q.day_rank < 9999]
            r[k] = {"in24h": s((q.best_rank <= 10).astype(float), q.t // DAY), "dayend": s((e.day_rank <= 10).astype(float), e.t // DAY)}
        out["board_fair"].append(r); print(n, per, "pump", r["pump"]["in24h"], r["pump"]["dayend"][0], "usual", r["usual"]["in24h"], r["usual"]["dayend"][0])
# 2. backwards: the ten biggest gainers at the close of each UTC+8 day
dr, dc = np.load(DATA / "dayrank.npy"), np.load(DATA / "daychg.npy"); g = pd.read_parquet(DATA / "grid.parquet", columns=["sym", "t", "W", "X", "kind"]); g = g[(g.W == 5) & (g.kind == 1)]
rows = []
C = {i: row("c", i)[DAY - 1::DAY] for i in ALT}; V = {i: np.nansum(row("v", i).reshape(-1, DAY), axis=1) for i in ALT}
trig = {X: set(zip(z.sym, z.t // DAY)) for X, z in g.groupby("X")}; first = g[g.X == 3].groupby(["sym", g.t // DAY]).t.min().to_dict()
for i in ALT:
    for d in np.flatnonzero((dr[i] <= 10)):
        if d < 4 or V[i][d] < 1e6 or d == 292: continue
        t = first.get((i, d))
        rows.append((i, d, int(dr[i, d]), float(dc[i, d]), (i, d) in trig[2], (i, d) in trig[3], (i, d) in trig[5], t))
b = pd.DataFrame(rows, columns=["sym", "day", "rank", "chg", "t2", "t3", "t5", "t"]); have = b.dropna(subset=["t"]).copy(); at = []
for i, z in have.groupby("sym"):
    cc = row("c", i); at += list(zip(z.index, cc[z.t.astype(int)] / C[i][z.day - 1] - 1))
have["gain_at"] = pd.Series(dict(at)); out["backwards"] = {"n": len(b), "days": int(b.day.nunique()), "had2": r4(b.t2.mean()), "had3": r4(b.t3.mean()), "had5": r4(b.t5.mean()), "top3_had3": r4(b[b["rank"] <= 3].t3.mean()), "med_gain": r4(b.chg.median()),
    "gain_rank10": r4(b[b["rank"] == 10].chg.median()), "gain_rank3": r4(b[b["rank"] == 3].chg.median()), "gain_rank1": r4(b[b["rank"] == 1].chg.median()), "gain_at_first_trigger": [r4(x) for x in have.gain_at.quantile([.25, .5, .75])], "final_gain_those": r4(have.chg.median()), "share_left": r4(((1 + have.chg) / (1 + have.gain_at) - 1).median()), "hour_first": [r4(x) for x in ((have.t % DAY) / 60).quantile([.25, .5, .75])]}
print(json.dumps(out["backwards"]))
# any coin-day: how many had a trigger at all
alld = sum(((~np.isnan(dc[i])) & (V[i] >= 1e6)).sum() for i in ALT); out["backwards"]["coin_days"] = int(alld); out["backwards"]["base_had3"] = r4(len(trig[3]) / alld); print("coin-days", alld, "with a 3% trigger", out["backwards"]["base_had3"])
# 3. by quarter
q = lambda f: pd.to_datetime(T0 + f.t * 60000 + 8 * 3600000, unit="ms").dt.to_period("Q").astype(str); out["quarter"] = []
for n in sorted(q(p).unique()):
    a, b_, d_ = p[(q(p) == n) & p.full], u[(q(u) == n) & u.full], c[(q(c) == n) & c.full]
    if len(a) < 300: continue
    y = a[a.touch5_5 != 0]; z = a[(a.rank0 > 10) & (a.day_rank < 9999)]; out["quarter"].append({"q": n, "n": len(a), "up15": r4(np.nanmean(up(a.ret15))), "up60": r4(np.nanmean(up(a.ret60))), "up24": r4(np.nanmean(up(a.ret1440))), "p55": r4((y.touch5_5 == 1).mean()), "dayend10": r4((z.day_rank <= 10).mean()), "usual60": r4(np.nanmean(up(b_.ret60))), "usual24": r4(np.nanmean(up(b_.ret1440))), "crash15": r4(np.nanmean(up(d_.ret15))), "crash60": r4(np.nanmean(up(d_.ret60)))}); print(out["quarter"][-1])
# 4. by coin
f = p[p.full].copy(); f["w"] = np.where(f.touch5_5 == 0, np.nan, f.touch5_5 == 1); f["nb"] = np.where((f.rank0 > 10) & (f.best_rank < 9999), f.best_rank <= 10, np.nan); f["ne"] = np.where((f.rank0 > 10) & (f.day_rank < 9999), f.day_rank <= 10, np.nan)
k = f.groupby("sym").agg(n=("t", "size"), up15=("ret15", lambda x: np.nanmean(up(x))), up60=("ret60", lambda x: np.nanmean(up(x))), up24=("ret1440", lambda x: np.nanmean(up(x))), p55=("w", "mean"), n55=("w", "count"), med24=("ret1440", "median"), mfe=("mfe", "median"), mae=("mae", "median"), top10=("nb", "mean"), dayend=("ne", "mean"), nboard=("nb", "count"), tv=("tv24", "median")).reset_index()
out["coins"] = [[NAME[int(r.sym)], M["live"][SYM[int(r.sym)]] is None, int(r.n), *(None if x != x else r4(x) for x in (r.up15, r.up60, r.up24, r.p55, r.med24, r.mfe, r.mae, r.top10, r.dayend)), round(r.tv / 1e6, 1)] for r in k.itertuples()]
z = k[k.n >= 50]; sd = np.sqrt(.25 / z.n55); print("coins", len(k), "with >=50 events", len(z), "p55 beyond 2 sd above/below the pooled value", int((z.p55 > .485 + 2 * sd).sum()), int((z.p55 < .485 - 2 * sd).sum()), "expected each", round(len(z) * .023, 1))
A, B = f[f.t < SPLIT].groupby("sym").w.agg(["mean", "count"]), f[f.t >= SPLIT].groupby("sym").w.agg(["mean", "count"]); j = A.join(B, lsuffix="a", rsuffix="b").query("counta>=40 and countb>=15"); out["coin_persist"] = [r4(j["meana"].corr(j["meanb"], method="spearman")), len(j)]; print("does a coin that went on keep going on? rank correlation", out["coin_persist"])
# 5. how much of the move is over when the trigger fires; speed
g = p[p.full]; out["anatomy"] = {"done": [r4(x) for x in g.done.quantile([.1, .25, .5, .75, .9])], "t_peak": [int(x) for x in g.t_peak.quantile([.1, .25, .5, .75, .9])], "peak_within": {str(k): r4((g.t_peak <= k).mean()) for k in (1, 5, 15, 60, 240)}, "more": {str(k): r4((g.mfe >= k / 100).mean()) for k in (1, 2, 3, 5, 10, 20, 30, 50)}, "less": {str(k): r4((g.mae <= -k / 100).mean()) for k in (1, 2, 3, 5, 10, 20, 30, 50)},
    "more_usual": {str(k): r4((u[u.full].mfe >= k / 100).mean()) for k in (1, 2, 3, 5, 10, 20, 30, 50)}, "less_usual": {str(k): r4((u[u.full].mae <= -k / 100).mean()) for k in (1, 2, 3, 5, 10, 20, 30, 50)}, "already10": r4((g.rank0 <= 10).mean()), "per_day_median": float(p.groupby(p.t // DAY).size().median())}; print(json.dumps(out["anatomy"]))
# 6. average paths
z = np.load(DATA / "paths.npz"); K = z["kind"]; ex = z["t"] // DAY != 292; out["paths"] = {}
w = m[m.kind == 1].set_index(["sym", "t"]); board = np.array([bool(w.day_rank.get((a, b), 9999) <= 10) if kk == 1 else False for a, b, kk in zip(z["sym"], z["t"], K)])
for n, sel in (("pump", K == 1), ("crash", K == -1), ("usual", K == 2 if (K == 2).any() else K == 0), ("pump_board", (K == 1) & board), ("pump_fail", (K == 1) & ~board)):
    a, b = z["price"][sel & ex], z["vol"][sel & ex]; out["paths"][n] = {"n": int(len(a)), "price": [round(float(x) * 100, 3) for x in np.nanmedian(a, axis=0)], "vol": [round(float(x), 3) for x in np.nanmedian(b, axis=0)], "volmean": [round(float(x), 3) for x in np.nanmean(np.minimum(b, 200), axis=0)]}; print(n, len(a), "price -60,-5,0,5,15,60,240:", [out["paths"][n]["price"][120 + k] for k in (-60, -5, 0, 5, 15, 60, 240)], "vol", [out["paths"][n]["vol"][120 + k] for k in (-120, -60, -30, -10, -5, -2, 0, 1, 3, 5, 15, 60, 240)])
# 7. does a coin that has just moved move again? share of ordinary minutes with a 3% move starting within the next hour
z = read("sample", ["t", "fresh", "pump60", "crash60"]); z["fresh"] = z.fresh.astype(bool); out["repeat"] = {}
for n, per in (("disc", z.t < SPLIT), ("sealed", z.t >= SPLIT)):
    for k, g in (("moved", z[per & ~z.fresh]), ("still", z[per & z.fresh])): out["repeat"][f"{n}_{k}"] = {"n": len(g), "pump": s(g.pump60.astype(float), g.t // DAY), "crash": s(g.crash60.astype(float), g.t // DAY)}; print("next hour", n, k, out["repeat"][f"{n}_{k}"])
json.dump(out, open(DATA / "summary.json", "w"), indent=0)
