"""Doc tables as JSON, from cells.csv (no number typed by hand). Run: python doc_rows.py OUTDIR"""
import json, sys
import pandas as pd
d = pd.read_csv("cells.csv"); b = d[d.direction == "both"]
Z = list(dict.fromkeys(d.zone)); M = list(dict.fromkeys(d.market))
N = {"SPX": "SPX", "GOLD": "黃金"}
def cell(x, mark=True):
    if x.n < 100: tail = f"（{x.n:,}，少）"
    else: tail = f"（{x.n:,}）"
    return f"{100*x.cont:.0f}／{100*x.brk:.0f}／{100*x.rng:.0f}{tail}"
def grid(scale, ctx):
    q = b[(b.scale == scale) & (b.context == ctx)].set_index(["market", "zone"])
    rows = [["市場"] + [z.replace("-", "–") + "%" for z in Z]]
    for m in M: rows.append([N.get(m, m)] + [cell(q.loc[(m, z)]) for z in Z])
    f = ["隨機平均"]
    for z in Z:
        t = q.xs(z, level=1); f.append("／".join(f"{100*t[c+'_fake'].mean():.0f}" for c in ("cont", "brk", "rng")))
    return rows + [f]
def final(scale, ctx):
    q = b[(b.scale == scale) & (b.context == ctx)].set_index(["market", "zone"])
    rows = [["市場"] + [z.replace("-", "–") + "%" for z in Z]]
    for m in M: rows.append([N.get(m, m)] + [f"{100*q.loc[(m,z)].final_cont:.0f}%" + ("（少）" if q.loc[(m,z)].n < 100 else "") for z in Z])
    return rows + [["隨機平均"] + [f"{100*q.xs(z,level=1).final_cont_fake.mean():.0f}%" for z in Z]]
out = {}
for s in ("big 1D", "big 4H", "big 1H"): out[s] = grid(s, "-")
for s in ("small 1H in 1D", "small 15m in 4H", "small 5m in 1H"):
    for c in ("with", "against"): out[f"{s}|{c}"] = grid(s, c)
out["final big 4H"] = final("big 4H", "-"); out["final small 15m in 4H|with"] = final("small 15m in 4H", "with"); 
json.dump(out, open(sys.argv[1] + "/rows.json", "w", encoding="utf-8"), ensure_ascii=False)
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for k, v in out.items():
        print("##", k)
        for r in v: print(" | ".join(r))
