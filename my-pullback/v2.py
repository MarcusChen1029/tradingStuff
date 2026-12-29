"""Version 2 (SPEC.md): 12 cells per market plus a random-price control. Usage: python v2.py"""
import itertools, json
import numpy as np, pandas as pd
import backtest as bt
if __name__ == "__main__":
    res = {}
    for m in bt.MARKETS:
        d = bt.load(m); print(f"\n{m}")
        for man, st, rr in itertools.product((True, False), ("h1", "m15", "leg"), (2.0, 3.0)):
            t = bt.run(d, stop_at=st, min_rr=rr, manage=man); t = t[t.kind != "range"] if len(t) else t
            k = f"{m} {st:3} RR{rr:g} {'his hours' if man else 'all hours'}"
            res[k] = bt.stat(t); print(bt.line(k, res[k]), t.how.value_counts().to_dict() if len(t) else "")
            if man and st == "h1" and rr == 2: t.to_csv(bt.DATA / f"v2_{m}.csv", index=False)
        z = [bt.run(d, entry="random", seed=s, stop_at="h1", min_rr=2.0, manage=True) for s in range(10)]
        z = [bt.stat(x[x.kind != "range"]) for x in z if len(x)]
        res[f"{m} random"] = {q: float(np.mean([y[q] for y in z if q in y])) for q in ("n", "win", "gross", "cost", "net")}
        print("random price", {q: round(v, 3) for q, v in res[f"{m} random"].items()})
    (bt.HERE / "v2.json").write_text(json.dumps(res, indent=1, default=float))
