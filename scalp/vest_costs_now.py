"""Round trip cost on Vest right now for several markets (public order book, read only).
Run: python scalp/vest_costs_now.py 120   (seconds)"""
import datetime as dt
import json
import sys
import time
import urllib.request
from collections import defaultdict

import numpy as np
import websocket

WANT = ["NDX-USD-PERP", "SPX-USD-PERP", "GC-PERP", "BTC-PERP", "ETH-PERP", "SOL-PERP", "EUR-USD-PERP", "CL-PERP", "RTY-USD-PERP"]
info = json.load(urllib.request.urlopen(urllib.request.Request("https://api-gateway.hz.vestmarkets.com/v3/exchangeInfo", headers={"User-Agent": "Mozilla/5.0"}), timeout=30))
syms = info.get("symbols", info)
names = [s["symbol"] for s in syms]
print(len(names), " ".join(names))
fee = {s["symbol"]: s for s in syms}
use = [w for w in WANT if w in names]
ws = websocket.create_connection("wss://ws.hz.vestmarkets.com/ws", timeout=20)
ws.send(json.dumps({"method": "SUBSCRIBE", "params": [f"{w}@depth" for w in use], "id": 1}))
got, end = defaultdict(list), time.time() + float(sys.argv[1])


def fill(levels, usd, mid):
    left, qty = usd, 0.0
    for p, q in levels:
        p, q = float(p), float(q)
        take = min(left, p * q)
        qty += take / p
        left -= take
        if left <= 1e-6:
            return abs(usd / qty / mid - 1) * 100
    return np.nan


while time.time() < end:
    m = json.loads(ws.recv() or "{}")
    if not str(m.get("channel", "")).endswith("@depth"):
        continue
    b, a = m["data"]["bids"], m["data"]["asks"]
    if b and a:
        mid = (float(b[0][0]) + float(a[0][0])) / 2
        got[m["channel"][:-6]].append([100 * (float(a[0][0]) - float(b[0][0])) / mid] + [fill(a, z, mid) + fill(b, z, mid) for z in (10_000, 100_000)])
print(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    x = np.array(got[w])
    if len(x):
        f = 2 * 100 * float(fee[w]["takerFee"])
        print(f"{w:14s} n={len(x):5d} spread {np.median(x[:,0]):.4f}%  fee both sides {f:.4f}%  round trip $10k {np.nanmedian(x[:,1])+f:.4f}%  $100k {np.nanmedian(x[:,2])+f:.4f}%")
    else:
        print(w, "no data")
