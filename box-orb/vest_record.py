"""Record the public Vest order book of NDX and QQQ (read only, no login, no orders) -> data/vest/<New York date>.csv
Run: python -u box-orb/vest_record.py "2026-12-30 10:40"   (stop time, New York)
Columns: ms, symbol, bid, ask, then the average buy price above mid and sell price below mid for $10k, $50k, $100k.
A blank cost = the 20 published levels do not hold that size. 9:25-10:35 up to 5 rows a second, otherwise 1."""
import datetime as dt
import json
import os
import sys
import time
from zoneinfo import ZoneInfo

import websocket

NY = ZoneInfo("America/New_York")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "vest")
SIZES = (10_000, 50_000, 100_000)


def fill(levels, usd, mid):
    left, qty = usd, 0.0
    for p, q in levels:
        p, q = float(p), float(q)
        take = min(left, p * q)
        qty += take / p
        left -= take
        if left <= 1e-6:
            return f"{abs(usd / qty - mid):.4f}"
    return ""


def main(stop):
    os.makedirs(OUT, exist_ok=True)
    last, rows, beat = {}, 0, time.time()
    while dt.datetime.now(NY) < stop:
        try:
            ws = websocket.create_connection("wss://ws.hz.vestmarkets.com/ws", timeout=20)
            ws.send(json.dumps({"method": "SUBSCRIBE", "params": ["NDX-USD-PERP@depth", "QQQ-USD-PERP@depth"], "id": 1}))
            ping = time.time()
            while (now := dt.datetime.now(NY)) < stop:
                m = json.loads(ws.recv() or "{}")
                if time.time() - ping > 15:
                    ws.ping()
                    ping = time.time()
                if not str(m.get("channel", "")).endswith("@depth"):
                    continue
                s, b, a = m["channel"][:3], m["data"]["bids"], m["data"]["asks"]
                t = time.time()
                fast = 565 <= now.hour * 60 + now.minute < 635
                if not b or not a or t - last.get(s, 0) < (0.2 if fast else 1.0):
                    continue
                last[s] = t
                bid, ask = float(b[0][0]), float(a[0][0])
                mid = (bid + ask) / 2
                with open(os.path.join(OUT, f"{now:%Y-%m-%d}.csv"), "a") as f:
                    f.write(",".join([str(int(t * 1000)), s, b[0][0], a[0][0]] + [fill(x, u, mid) for u in SIZES for x in (a, b)]) + "\n")
                rows += 1
                if t - beat > 1800:
                    beat = t
                    print(f"{now:%m-%d %H:%M} NY rows {rows} {s} {bid} {ask}", flush=True)
        except Exception as e:  # network drop or sleep: connect again until the stop time
            print(f"{dt.datetime.now(NY):%m-%d %H:%M:%S} NY reconnect: {e!r}", flush=True)
            time.sleep(5)
    print("finished, rows", rows)


if __name__ == "__main__":
    main(dt.datetime.strptime(sys.argv[1], "%Y-%m-%d %H:%M").replace(tzinfo=NY))
