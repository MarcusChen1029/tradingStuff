"""After the result, description only: where the costs come from, and trades with a stop wide enough to be real."""
import sys
import numpy as np, pandas as pd, backtest as B
sys.stdout.reconfigure(encoding="utf-8")
for m in B.MARKETS:
    t = pd.read_csv(B.DATA / f"trades_{m}.csv", parse_dates=["session"]); t = t[t.kind != "range"].copy()
    t["risk"] = (t.entry - t.stop).abs() / t.entry * 100
    h = pd.to_datetime(t.t, unit="ms").dt.tz_localize("UTC").dt.tz_convert("America/New_York").dt.hour
    print(f"\n{m} stop distance median {t.risk.median():.2f}% (10% {t.risk.quantile(.1):.2f}, 90% {t.risk.quantile(.9):.2f}) how", t.how.value_counts(normalize=True).round(2).to_dict())
    for nm, q in (("stop <0.3%", t.risk < 0.3), ("stop >=0.3%", t.risk >= 0.3), ("stop >=0.5%", t.risk >= 0.5), (">=0.3 with", (t.risk >= 0.3) & (t.kind == "with")), (">=0.3 pullback day", (t.risk >= 0.3) & (t.kind == "against")),
                  ("Asia 18-02 NY", (h >= 18) | (h < 3)), ("London 03-08", (h >= 3) & (h < 9)), ("New York 09-15", (h >= 9) & (h < 15))):
        print(B.line(f"{nm:20}", B.stat(t[q])))
    w = t[t.risk >= 0.3]
    need = lambda x, c: ((c.cost + 1) / (1 + c.rr)).mean() * 100
    print("   >=0.3%%: target hit %.0f%% of target+stop, needed about %.0f%% after costs, %.0f%% before" % (B.stat(w)["hit"], need(1, w), (1 / (1 + w.rr)).mean() * 100))
