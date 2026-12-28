"""Archive files of the 20 exam coins, tables in the format of coinglass-signals. Usage: python fetch.py"""
import concurrent.futures as cf, datetime as dt, json, pathlib, sys, time
import pandas as pd
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "coinglass-signals"))
import fetch_data as fd
fd.RAW, OUT = HERE / "data" / "raw", HERE / "data"
fd.COINS = json.loads((HERE / "universe.json").read_text())

def build(c):
    k = fd.read(fd.RAW / c / "k5", fd.KCOLS)
    k["t"] = pd.to_datetime(k.open_time, unit="ms")
    k = k[["t", "open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"]].drop_duplicates("t").sort_values("t")
    k.to_parquet(OUT / f"{c}_k5.parquet")
    m = fd.read(fd.RAW / c / "metrics")
    m["t"] = pd.to_datetime(m.create_time)
    m = m.drop(columns=["create_time", "symbol"]).apply(lambda s: s if s.name == "t" else pd.to_numeric(s, errors="coerce"))
    m = m.drop_duplicates("t").sort_values("t")
    m.to_parquet(OUT / f"{c}_metrics.parquet")
    f = fd.read(fd.RAW / c / "funding")
    if k.t.max() >= pd.Timestamp("2026-12-01"):   # the archive has whole months only
        import urllib.request
        a, z = (int(pd.Timestamp(x).timestamp() * 1000) for x in ("2026-12-01", "2026-12-26"))
        new = json.load(urllib.request.urlopen(f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={c}&startTime={a}&endTime={z - 1}&limit=1000", timeout=40))
        f = pd.concat([f, pd.DataFrame({"calc_time": [r["fundingTime"] for r in new], "last_funding_rate": [float(r["fundingRate"]) for r in new]})])
    f["t"] = pd.to_datetime(f.calc_time, unit="ms").dt.floor("min")
    f = f[["t", "last_funding_rate"]].drop_duplicates("t").sort_values("t")
    f.to_parquet(OUT / f"{c}_funding.parquet")
    gap = k.t.diff().max()
    print(f"{c:14} klines {k.t.min():%Y-%m-%d}..{k.t.max():%Y-%m-%d} biggest gap {gap} | metrics ..{m.t.max():%Y-%m-%d} rows {len(m)/len(k):.2f} | funding ..{f.t.max():%Y-%m-%d} n {len(f)}", flush=True)

if __name__ == "__main__":
    todo, t0, tally = list(fd.jobs()), time.time(), {}
    with cf.ThreadPoolExecutor(48) as ex:
        for i, r in enumerate(ex.map(lambda j: fd.get(*j), todo), 1):
            tally[r] = tally.get(r, 0) + 1
            if i % 5000 == 0:
                print(i, len(todo), tally, f"{time.time()-t0:.0f}s", flush=True)
    print("done", tally, f"{time.time()-t0:.0f}s", flush=True)
    if tally.get("failed"):
        sys.exit("some files failed: run again")
    for c in fd.COINS:
        build(c)
