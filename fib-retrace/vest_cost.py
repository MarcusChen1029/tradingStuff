"""Vest costs of the 20 markets, read only: spread from the order book, hourly funding from the ticker.
Run: python vest_cost.py MINUTES  -> vest_cost.csv"""
import asyncio
import json
import os
import sys
import time
import urllib.request

import pandas as pd
import websockets

HERE = os.path.dirname(os.path.abspath(__file__))
API, WS = "https://api-gateway.hz.vestmarkets.com/v3/", "wss://ws.hz.vestmarkets.com/ws?version=1.0"
VEST = dict(NASDAQ="NDX-USD-PERP", SP500="SPX-USD-PERP", RUSSELL="RTY-USD-PERP", DOW="YM-USD-PERP", GOLD="GC-PERP", SILVER="SI-PERP", COPPER="HG-PERP",
            PLAT="PL-PERP", CRUDE_W="CL-PERP", BRENT_W="BZ-PERP", GAS_US="NG-PERP", BITCOIN="BTC-PERP", ETHEREUM="ETH-PERP",
            **{x: f"{x}-USD-PERP" for x in ("AUD", "CAD", "CHF", "EUR", "GBP", "JPY", "NZD")})


def get(path):
    return json.load(urllib.request.urlopen(urllib.request.Request(API + path, headers={"User-Agent": "Mozilla/5.0"}), timeout=20))


async def main(minutes):
    books, fund, end, poll = [], [], time.time() + 60 * minutes, 0
    names = {v: k for k, v in VEST.items()}
    while time.time() < end:
        try:
            async with websockets.connect(WS, open_timeout=15, max_size=None) as w:
                await w.send(json.dumps(dict(method="SUBSCRIBE", params=[f"{s}@depth" for s in names], id=1)))
                ping = time.time()
                while time.time() < end:
                    if time.time() - ping > 15:
                        await w.send(json.dumps(dict(method="PING", params=[], id=2)))
                        ping = time.time()
                    if time.time() - poll > 60:
                        poll = time.time()
                        fund += [(names[t["symbol"]], float(t["oneHrFundingRate"]) * 8760 * 100) for t in (await asyncio.to_thread(get, "ticker/latest"))["tickers"] if t["symbol"] in names]
                    try:
                        m = json.loads(await asyncio.wait_for(w.recv(), 10))
                    except asyncio.TimeoutError:
                        continue
                    d = m.get("data")
                    if isinstance(d, dict) and d.get("bids") and d.get("asks"):
                        b, a = float(d["bids"][0][0]), float(d["asks"][0][0])
                        books.append((names[m["channel"].split("@")[0]], time.time(), 100 * (a - b) / (a + b)))          # half spread, % of the middle
        except Exception as e:
            print("reconnect", repr(e)[:120], flush=True)
            await asyncio.sleep(1)
    b, f = pd.DataFrame(books, columns=["market", "t", "half"]), pd.DataFrame(fund, columns=["market", "funding"])
    fee = {s["symbol"]: 100 * float(s["takerFee"]) for s in get("exchangeInfo")["symbols"]}
    r = b.groupby("market").half.agg(books="size", half_mean="mean", half_worst5pct=lambda x: x.quantile(0.95))
    r["fee"] = [fee[VEST[m]] for m in r.index]
    r = r.join(f.groupby("market").funding.agg(["mean", "min", "max"]).add_prefix("funding_year_"))
    r["utc"] = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
    r.loc[list(VEST)].round(5).to_csv(f"{HERE}/vest_cost.csv")
    print(r.loc[list(VEST)].round(5).to_string())


if __name__ == "__main__":
    asyncio.run(main(float(sys.argv[1])))
