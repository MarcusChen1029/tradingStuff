"""1-hour open interest, taker volume and long/short account ratio for every live crypto swap (OKX keeps about 60 days)."""
import json, os, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd
from fetch import DATA, get
B = "https://www.okx.com/api/v5/rubik/stat/"
KIND = {"oi": ("contracts/open-interest-history", ["ts", "oi", "oi_ccy", "oi_usd"]),
        "taker": ("taker-volume-contract", ["ts", "sell", "buy"]),
        "ls": ("contracts/long-short-account-ratio-contract", ["ts", "ls"])}
LOCK, NEXT = {k: threading.Lock() for k in KIND}, dict.fromkeys(KIND, 0.0)


def page(kind, inst, end):
    path, _ = KIND[kind]
    with LOCK[kind]:                                  # each endpoint has its own limit, 5 calls a second
        w = NEXT[kind] - time.time()
        if w > 0: time.sleep(w)
        NEXT[kind] = time.time() + 0.21
    for a in range(6):
        r = json.loads(get(f"{B}{path}?instId={inst}&period=1H&limit=100" + (f"&end={end}" if end else "")))
        if r["code"] == "0": return r["data"]
        time.sleep(1 + a)
    raise RuntimeError(f"{kind} {inst} {r['code']} {r['msg']}")


def one(job):
    kind, inst = job
    rows, end = [], None
    try:
        while True:
            d = page(kind, inst, end)
            if not d: break
            rows += d
            if len(d) < 100: break
            end = int(d[-1][0])
    except Exception as e:
        return kind, inst, None, str(e)[:120]
    f = pd.DataFrame(rows, columns=KIND[kind][1]).astype("f8").drop_duplicates("ts")
    f.insert(0, "inst", inst)
    return kind, inst, f, None


if __name__ == "__main__":
    import sys
    kinds = sys.argv[1:] or list(KIND)
    live = json.loads(get("https://www.okx.com/api/v5/public/instruments?instType=SWAP"))["data"]
    I = [x["instId"] for x in live if x["instCategory"] == "1" and x["instId"].endswith("-USDT-SWAP")]
    t = time.time()
    with ThreadPoolExecutor(12) as ex:
        R = list(ex.map(one, [(k, i) for k in kinds for i in I]))
    for k in kinds:
        ok = [f for kk, _, f, _ in R if kk == k and f is not None]
        d = pd.concat(ok, ignore_index=True); d.to_parquet(DATA / f"{k}.parquet")
        print(k, d.shape, "coins", d.inst.nunique(), pd.to_datetime(d.ts.min(), unit="ms"), pd.to_datetime(d.ts.max(), unit="ms"),
              "failed", [(i, e) for kk, i, f, e in R if kk == k and f is None][:5], f"{time.time()-t:.0f}s", flush=True)
