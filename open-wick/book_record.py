"""Record Vest order books, read only, no orders. python book_record.py now 3 | python book_record.py 2026-12-30T22:25 25   (Taiwan time, minutes)"""
import asyncio, datetime as dt, gzip, json, pathlib, sys, time
import websockets
SYMS = ["CRWV", "NBIS", "IREN", "NVDA", "TSLA", "QQQ", "NDX", "SPX"]
TW = dt.timezone(dt.timedelta(hours=8)); OUT = pathlib.Path(__file__).parent / "data" / "book"
async def main(t0, t1, path):
    while time.time() < t0: await asyncio.sleep(min(20, max(.1, t0 - time.time())))      # wall clock, so a sleep of the laptop is caught up
    if time.time() > t1: print("missed: woke up after the window", flush=True); return 1
    n, last = {}, 0
    with gzip.open(path, "wt") as f:
        while time.time() < t1:
            try:
                async with websockets.connect("wss://ws.hz.vestmarkets.com/ws?version=1.0", open_timeout=15, max_size=None) as w:
                    await w.send(json.dumps(dict(method="SUBSCRIBE", params=[f"{s}-USD-PERP@depth" for s in SYMS], id=1))); ping = time.time()
                    while time.time() < t1:
                        if time.time() - ping > 15: await w.send(json.dumps(dict(method="PING", params=[], id=2))); ping = time.time()
                        try: m = json.loads(await asyncio.wait_for(w.recv(), 10))
                        except asyncio.TimeoutError: continue
                        d = m.get("data")
                        if not isinstance(d, dict) or not d.get("bids") or not d.get("asks"): continue
                        s = m["channel"].split("-")[0]; n[s] = n.get(s, 0) + 1
                        f.write(json.dumps([time.time(), s, d["bids"][:20], d["asks"][:20], {k: v for k, v in m.items() if k not in ("data", "channel")}]) + "\n")
                        if time.time() - last > 60: f.flush(); last = time.time(); print(dt.datetime.now(TW).strftime("%H:%M:%S"), n, flush=True)
            except Exception as e: print(dt.datetime.now(TW).strftime("%H:%M:%S"), "reconnect", repr(e)[:150], flush=True); await asyncio.sleep(1)
    print("done", path.name, n, flush=True); return 0
if __name__ == "__main__":
    t0 = time.time() if sys.argv[1] == "now" else dt.datetime.fromisoformat(sys.argv[1]).replace(tzinfo=TW).timestamp()
    OUT.mkdir(parents=True, exist_ok=True); path = OUT / (dt.datetime.fromtimestamp(t0, TW).strftime("%Y%m%d-%H%M") + ".jsonl.gz")
    print("window", dt.datetime.fromtimestamp(t0, TW), "for", sys.argv[2], "min", flush=True)
    sys.exit(asyncio.run(main(t0, t0 + 60 * float(sys.argv[2]), path)))
