"""Vest 15-minute quote candles, last 120 days -> data/vest15/<symbol>.npz"""
import numpy as np, time
import fetch as F, vest_fetch as V
OUT = F.DATA / "vest15"; OUT.mkdir(exist_ok=True)
for x in V.get("/v3/exchangeInfo")["symbols"]:
    s = x["symbol"]; f = OUT / f"{s}.npz"
    if x["asset"] in ("crypto", "forex") or f.exists(): continue
    got, end = {}, int(time.time() * 1e3)
    while True:
        j = V.get("/v2/klines/history", symbol=s, interval="15m", endTime=end); k = j if isinstance(j, list) else j["data"]
        k = [r for r in k if r[0] not in got]
        if not k: break
        for r in k: got[r[0]] = [float(v) for v in r[1:5]]
        end = min(got) - 1
    t = np.array(sorted(got)); np.savez_compressed(f, ts=t, x=np.array([got[i] for i in t]), fee=float(x["takerFee"]) * 100)
    print(s, len(t), flush=True)
