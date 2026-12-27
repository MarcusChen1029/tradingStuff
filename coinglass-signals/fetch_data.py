"""Download Binance's public USDT-perp archive (the raw data behind CoinGlass charts).

metrics (daily files, 5-minute rows: open interest, long/short ratios), 5-minute klines
(with taker buy volume) and funding rates. Finished files are skipped, so it can be re-run.
Usage: python fetch_data.py
"""
import concurrent.futures as cf
import datetime as dt
import io
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request
import zipfile

import pandas as pd

ROOT = "https://data.binance.vision/data/futures/um"
HERE = pathlib.Path(__file__).parent
RAW = HERE / "data" / "raw"
OUT = HERE / "data"
COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
START, END = dt.date(2021, 12, 1), dt.date(2026, 12, 25)
KCOLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume",
         "count", "taker_buy_volume", "taker_buy_quote", "ignore"]


def get(url, dest):
    if dest.exists():
        return "have"
    for i in range(6):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                body = r.read()
            zipfile.ZipFile(io.BytesIO(body)).testzip()
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(body)
            tmp.replace(dest)
            return "new"
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return "missing"
        except Exception:
            pass
        time.sleep(1.5 * (i + 1))
    return "failed"


def jobs():
    days = [START + dt.timedelta(d) for d in range((END - START).days + 1)]
    months = sorted({(d.year, d.month) for d in days})
    last = (END.year, END.month)
    for c in COINS:
        for d in days:
            yield f"{ROOT}/daily/metrics/{c}/{c}-metrics-{d}.zip", RAW / c / "metrics" / f"{d}.zip"
        for y, m in months:
            if (y, m) != last:
                yield (f"{ROOT}/monthly/klines/{c}/5m/{c}-5m-{y}-{m:02}.zip", RAW / c / "k5" / f"{y}-{m:02}.zip")
                yield (f"{ROOT}/monthly/fundingRate/{c}/{c}-fundingRate-{y}-{m:02}.zip", RAW / c / "funding" / f"{y}-{m:02}.zip")
        for d in days:
            if (d.year, d.month) == last:
                yield f"{ROOT}/daily/klines/{c}/5m/{c}-5m-{d}.zip", RAW / c / "k5" / f"{d}.zip"


def read(folder, names=None):
    out = []
    for f in sorted(folder.glob("*.zip")):
        z = zipfile.ZipFile(f)
        with z.open(z.namelist()[0]) as h:
            text = h.read().decode()
        header = 0 if text[:1].isalpha() else None
        out.append(pd.read_csv(io.StringIO(text), header=header, names=names if header is None else None))
    return pd.concat(out, ignore_index=True)


def build(c):
    k = read(RAW / c / "k5", KCOLS)
    k["t"] = pd.to_datetime(k.open_time, unit="ms")
    k = k[["t", "open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"]]
    k.drop_duplicates("t").sort_values("t").to_parquet(OUT / f"{c}_k5.parquet")
    m = read(RAW / c / "metrics")
    m["t"] = pd.to_datetime(m.create_time)
    m = m.drop(columns=["create_time", "symbol"]).apply(lambda s: s if s.name == "t" else pd.to_numeric(s, errors="coerce"))
    m.drop_duplicates("t").sort_values("t").to_parquet(OUT / f"{c}_metrics.parquet")
    f = read(RAW / c / "funding")
    # the archive has funding by whole months only: the running month comes from the public API
    first = int(pd.Timestamp(END.year, END.month, 1).timestamp() * 1000)
    last = int(pd.Timestamp(END).timestamp() * 1000) + 86_400_000 - 1
    url = f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={c}&startTime={first}&endTime={last}&limit=1000"
    with urllib.request.urlopen(url, timeout=40) as r:
        new = pd.DataFrame(json.load(r))
    assert len(new) >= 3 * END.day - 3, (c, "funding rows from the API", len(new))
    new = pd.DataFrame({"calc_time": new.fundingTime, "last_funding_rate": new.fundingRate.astype(float)})
    f = pd.concat([f, new], ignore_index=True)
    f["t"] = pd.to_datetime(f.calc_time, unit="ms").dt.floor("min")
    f[["t", "last_funding_rate"]].drop_duplicates("t").sort_values("t").to_parquet(OUT / f"{c}_funding.parquet")
    print(c, "k5", len(k), k.t.min(), k.t.max(), "| metrics", len(m), m.t.min(), m.t.max(), "| funding", len(f), flush=True)


if __name__ == "__main__":
    todo, t0, tally = list(jobs()), time.time(), {}
    miss = []
    with cf.ThreadPoolExecutor(48) as ex:
        futs = {ex.submit(get, u, d): u for u, d in todo}
        for i, f in enumerate(cf.as_completed(futs), 1):
            r = f.result()
            tally[r] = tally.get(r, 0) + 1
            if r in ("missing", "failed"):
                miss.append(f"{r} {futs[f]}")
            if i % 1500 == 0:
                print(i, len(todo), tally, f"{time.time() - t0:.0f}s", flush=True)
    (OUT / "missing.txt").write_text("\n".join(sorted(miss)), encoding="utf-8")
    print("done", tally, f"{time.time() - t0:.0f}s", flush=True)
    if tally.get("failed"):
        sys.exit("some files failed: run again")
    for c in COINS:
        build(c)
