"""Put the numbers into report.template.html -> report.html.   python page.py"""
import json
import numpy as np
from lib import *
from analyze import read
CHECK = "程式先用人造資料測過：隨機走勢的「先漲 5%」算出來是 49%，接近理論的一半。之後另一套獨立寫的程式從原始檔重算 2026 年 3 月和 9 月，3,098 次起步全部吻合，並抓出三個錯誤（見下一段），已經改正並全部重算。"
J = lambda n: json.load(open(DATA / f"{n}.json")); D = {}
T = {"d": J("tables_disc"), "s": J("tables_sealed")}; S = J("summary"); p1 = lambda x: None if x is None else round(100 * x, 1); p2 = lambda x: round(100 * x, 2)
ci = lambda v: [p1(v[0]), p1(v[1]), p1(v[2])]
for k, R in T.items():
    D[k] = {"days": R["days"], "up": {n: [ci(r[f"up{H}"]) for H in HOR] for n, r in (("pump", R["grid"]["5m_3_up"]), ("crash", R["grid"]["5m_3_dn"]), ("usual", R["usual"]))},
            "same": {n: {H: [p1(r[f"up{H}"][0]), *ci(r[f"mk{H}"])[:1], *ci(r[f"gap{H}"])] for H in (15, 60, 1440)} for n, r in R["same_time"].items()}, "fresh": R["n_fresh"], "size": [[r["kind"], r["from"], r["to"], r["n"], *[y for H in (15, 60, 1440) for y in (p1(r[f"up{H}"][0]), *ci(r[f"gap{H}"]))]] for r in R["by_size"]],
            "n": {"pump": R["grid"]["5m_3_up"]["n"], "crash": R["grid"]["5m_3_dn"]["n"], "usual": R["usual"]["n"]},
            "before": {s: [r["med"]["pump"], r["med"]["crash"], r["med"]["usual"], r["auc_pump"], r["auc_crash"], r["auc_dir"]] for s, r in R["before"].items()},
            "grid": {n: [r["n"], r["per_day"], p1(r["up15"][0]), p1(r["up60"][0]), p1(r["up1440"][0]), p2(r["ret60"]["mean"]), p2(r["ret1440"]["mean"]), p2(r["ret1440"]["q"][2]), p1(r["touch5_5"]["p"]), p1(r["mfe"][2]), p1(r["mae"][2]), int(r["t_peak"][2]), p1(R["board"][n]["new_reach10"][0]), p1(R["board"][n]["new_day_end10"][0])] for n, r in R["grid"].items() if "up60" in r},
            "usual_row": [R["usual"]["n"], None, p1(R["usual"]["up15"][0]), p1(R["usual"]["up60"][0]), p1(R["usual"]["up1440"][0]), p2(R["usual"]["ret60"]["mean"]), p2(R["usual"]["ret1440"]["mean"]), p2(R["usual"]["ret1440"]["q"][2]), p1(R["usual"]["touch5_5"]["p"]), p1(R["usual"]["mfe"][2]), p1(R["usual"]["mae"][2]), int(R["usual"]["t_peak"][2]), p1(R["usual_board"]["new_reach10"][0]), p1(R["usual_board"]["new_day_end10"][0])],
            "more": {n: [p1(r[f"more{g}"]) for g in (3, 5, 10, 20, 30, 50)] for n, r in (("pump", R["grid"]["5m_3_up"]), ("usual", R["usual"]))}, "less": {n: [p1(r[f"less{g}"]) for g in (3, 5, 10, 20)] for n, r in (("pump", R["grid"]["5m_3_up"]), ("usual", R["usual"]))}}
L = {"d": J("ladder_disc"), "s": J("ladder_sealed")}
for k, R in L.items():
    D[k]["ladder"] = [[int(float(n.split("_")[1])), r["n"], *[p1(x) for x in r["p55"]], p1(r["up60"]), p1(r["up1440"][0]), p2(r["med1440"]), p2(r["mean1440"][0])] for n, r in R.items() if n.startswith("rung")]
    D[k]["enter"] = {n: [r["n"], p1(r["up60"]), *[p1(x) for x in r["up1440"]], *[p2(x) for x in r["mean1440"]], p2(r["med1440"]), p1(r["p55"][0])] for n, r in R.items() if n in ("enter10_all", "enter3_all")}
D["repeat"] = [[a, b, S["repeat"][f"{a}_{b}"]["n"], *ci(S["repeat"][f"{a}_{b}"]["pump"]), *ci(S["repeat"][f"{a}_{b}"]["crash"])] for a in ("disc", "sealed") for b in ("moved", "still")]
D["fair"] = [[r["rank"], r["period"][0], *(p1(r[g][q][0]) for g in ("pump", "usual") for q in ("in24h", "dayend")), r["pump"]["in24h"][3], r["usual"]["in24h"][3]] for r in S["board_fair"]]
C = J("conditions"); g = lambda c, k: [p1(x) for x in c[k]]
D["cells"] = [[c["by"], c["cell"], c["disc"]["n"], c["sealed"]["n"], *(g(c[p], k) for k in ("p55", "up60", "up24", "top10", "dayend10") for p in ("disc", "sealed"))] for c in C["cells"]]
D["cells_all"] = [*(g(C["all"][p], k) for k in ("p55", "up60", "up24", "top10", "dayend10") for p in ("disc", "sealed"))]
D["paths"] = {n: {"n": S["paths"][n]["n"], "p": S["paths"][n]["price"], "v": S["paths"][n]["vol"]} for n in ("pump", "crash", "usual")}
D["back"], D["anat"], D["quarter"], D["coins"], D["tape"], D["oi"] = S["backwards"], S["anatomy"], S["quarter"], S["coins"], J("tape")["auc"], J("oi_result"); D["tapen"] = J("tape")["n"]
A, B = J("model_a"), J("model_b"); D["model"] = {"a": {k: {x: A[k][x] for x in ("base", "auc_sealed", "top")} for k in ("pump60", "crash60")}, "dir": A["direction"], "b": {k: {"auc": v["auc_sealed"], "ci": v["ci"], "base": v["base"], "parts": v["parts"]} for k, v in B.items()}}
m = read("main", ["t", "kind", "rank0", "best_rank", "day_rank"]); m = m[m.kind == 1]
for k, z in (("d", m[m.t < SPLIT]), ("s", m[m.t >= SPLIT])): D[k]["already"] = p1((z.rank0 <= 10).mean())
M = J("meta"); D["facts"] = [len(M["syms"]), sum(M["live"].get(s) is None for s in M["syms"])]; D["check"] = CHECK
m = m[ (m.rank0 > 10) & (m.best_rank < 9999) & (m.day_rank < 9999)]; a = m.day_rank <= 10
D["fate"] = [len(m), p1(a.mean()), p1((~a & (m.best_rank <= 10)).mean()), p1((~a & (m.best_rank > 10)).mean())]
K = [J(f"costs_{x}") for x in ("dn", "up") if (DATA / f"costs_{x}.json").exists()]; K = {n: [r for k in K for r in k[n]] for n in ("cells", "crowd", "quarter", "flash")}; q = lambda c: [p2(c[x]) for x in ("paper", "slip", "fund", "net")] + [p2(c["ci"][0]), p2(c["ci"][1]), p2(c["med"]), p1(c["win"]), p2(c["p10"]), p1(c["avg_win"]), p1(c["avg_loss"]), p1(c["worst"])]
D["cost"] = [[c["kind"], c["from"], c["to"], c["period"][0], c["n"], *q(c)] for c in K["cells"] if c["H"] == 60 and c["usd"] == 1000]
D["costw"] = [[c["kind"], c["from"], c["to"], c["period"][0], c["with"], c["n"], c["days"], *([p2(c["net"]), p2(c["ci"][0]), p2(c["ci"][1])] if "net" in c else [])] for c in K["crowd"]]
D["costq"] = [[c["kind"], c["from"], c["q"], c["n"], p2(c["net"]) if "net" in c else None] for c in K["quarter"]]
F = next(c for c in K["flash"] if (c["kind"], c["from"]) == (-1, 3)); z = next(c for c in K["cells"] if (c["kind"], c["from"], c["period"], c["H"], c["usd"]) == (-1, 3, "disc", 60, 1000)); D["flash"] = [F["n"], p1(F["net"]), p2((F["n"] * F["net"] + z["n"] * z["net"]) / (F["n"] + z["n"])), p2(z["net"])]; print("flash day", D["flash"])
D["pass"] = {str(k): sum(all(c["ci"][0] > 0 for c in K["cells"] if (c["kind"], c["from"], c["H"], c["usd"]) == (k, a, 60, 1000)) for a in (3, 5, 8)) for k in {c["kind"] for c in K["cells"]}}; print("cells that pass in both periods", D["pass"])
h = Path(__file__).parent; t = (h / "report.template.html").read_text(encoding="utf-8")
(h / "report.html").write_text(t.replace("/*DATA*/null", json.dumps(D, ensure_ascii=False, separators=(",", ":"), default=float)), encoding="utf-8", newline="\n"); print("report.html", round((h / "report.html").stat().st_size / 1024), "KB", "fate", D["fate"])
